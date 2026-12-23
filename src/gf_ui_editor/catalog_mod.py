"""Serviço de revisão do modo moderador do catálogo (sem Qt, sem numpy).

Extrai o pacote em revisão para uma pasta temporária isolada (validando pelo mesmo
`catalog_package.validate_package` que o usuário usa ao instalar), compara cada
`.dds` com a cópia oficial (`.official-ui` ou `UI/` do jogo quando o CRC bate) e
cruza os pixels alterados com os retângulos UV usados nos XMLs (oficiais + pacote)
para destacar áreas alteradas que nenhum XML referencia.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
import concurrent.futures
from dataclasses import dataclass, field
import io
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import threading

from PIL import Image, ImageChops, ImageDraw

from . import catalog_package as cp, game_extras, gamedata, game_updates, project as project_module

DIFF_THRESHOLD = 6
UNUSED_MIN_PIXELS = 16
UV_MARGIN = 2
MAX_TEXT_ROWS = 2000
MAX_RENDER_SIDE = 2048

_COLOR_TAG = re.compile(r"\$\d+\$")
_TOKEN_RE = re.compile(
    r"<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|"
    r"</?(?:BaseWndProperty|BackGroundMap|NorUV|FocusUV|DownUV|DisableUV|ThumbUV|SOffset-0)\b[^>]*>"
)
_ATTR_RE = re.compile(r'''([A-Za-z_][\w.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')''')
_UV_TAGS = ("NorUV", "FocusUV", "DownUV", "DisableUV", "ThumbUV")
_uv_cache_lock = threading.Lock()
_official_uv_cache: dict[tuple[str, int, int], dict[str, dict[str, list[tuple[int, int, int, int]]]]] = {}


@dataclass
class DdsSummary:
    name: str
    is_new: bool
    width: int
    height: int
    official_width: int | None
    official_height: int | None
    changed_pixels: int
    unused_changed_pixels: int
    uv_known: bool
    has_unused_changes: bool

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "is_new": self.is_new,
            "width": self.width,
            "height": self.height,
            "official_width": self.official_width,
            "official_height": self.official_height,
            "changed_pixels": self.changed_pixels,
            "unused_changed_pixels": self.unused_changed_pixels,
            "uv_known": self.uv_known,
            "has_unused_changes": self.has_unused_changes,
        }


@dataclass
class ReviewSession:
    version_id: str
    folder: Path
    contents: cp.PackageContents
    dds: dict[str, DdsSummary] = field(default_factory=dict)
    official_dds: dict[str, Path | None] = field(default_factory=dict)
    used_uvs: dict[str, list[tuple[int, int, int, int]]] = field(default_factory=dict)
    xml_files: list[str] = field(default_factory=list)
    icon_files: list[str] = field(default_factory=list)
    text_rows: list[dict] = field(default_factory=list)

    def cleanup(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def sorted_dds(self) -> list[DdsSummary]:
        return sorted(
            self.dds.values(),
            key=lambda item: (not item.is_new, not item.has_unused_changes, item.name.lower()),
        )


def _attrs(token: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for match in _ATTR_RE.finditer(token):
        out[match.group(1)] = match.group(2) if match.group(2) is not None else match.group(3)
    return out


def _as_int(attrs: dict[str, str], key: str) -> int | None:
    raw = attrs.get(key)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def extract_xml_uvs(raw: bytes) -> dict[str, list[tuple[int, int, int, int]]]:
    """Extrai retângulos UV por textura (`BGmap` em minúsculas) de um XML sem falhar com Big5."""
    text = raw.decode("latin-1", errors="ignore")
    result: dict[str, list[tuple[int, int, int, int]]] = {}
    stack: list[dict] = []

    for match in _TOKEN_RE.finditer(text):
        token = match.group(0)
        if token.startswith("<!"):
            continue
        closing = token.startswith("</")
        head = token.lstrip("</").split(None, 1)[0].rstrip("/>")
        self_closing = token.rstrip().endswith("/>")

        if head == "BaseWndProperty":
            if closing:
                if stack:
                    _flush_frame(stack.pop(), result)
            else:
                frame = {"bg": None, "nor": None, "rects": [], "offsets": []}
                if not self_closing:
                    stack.append(frame)
            continue

        if closing or not stack:
            continue
        frame = stack[-1]
        attrs = _attrs(token)
        if head == "BackGroundMap":
            bg = attrs.get("BGmap")
            if bg:
                frame["bg"] = bg.replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
        elif head in _UV_TAGS:
            left = _as_int(attrs, head + "Left")
            top = _as_int(attrs, head + "Top")
            width = _as_int(attrs, head + "Width")
            height = _as_int(attrs, head + "Height")
            if left is not None and top is not None and width is not None and height is not None and width > 0 and height > 0:
                rect = (left, top, width, height)
                frame["rects"].append(rect)
                if head == "NorUV" and frame["nor"] is None:
                    frame["nor"] = rect
        elif head == "SOffset-0":
            ox = _as_int(attrs, "x")
            oy = _as_int(attrs, "y")
            if ox is not None and oy is not None and (ox != 0 or oy != 0):
                frame["offsets"].append((ox, oy))

    while stack:
        _flush_frame(stack.pop(), result)
    return result


def _flush_frame(frame: dict, result: dict[str, list[tuple[int, int, int, int]]]) -> None:
    bg = frame["bg"]
    if not bg:
        return
    rects = list(frame["rects"])
    nor = frame["nor"]
    if nor is not None:
        nl, nt, nw, nh = nor
        for ox, oy in frame["offsets"]:
            rects.append((nl + ox, nt + oy, nw, nh))
    if rects:
        result.setdefault(bg, []).extend(rects)


def _official_file(
    game_dir: Path | None,
    official: dict[str, tuple[int, str]],
    name: str,
    projects_root: Path | None,
) -> Path | None:
    if game_dir is None or "/" in name or "\\" in name or name in ("", ".", ".."):
        return None
    key = name.lower()
    entry = official.get(key)
    if entry is None:
        return None
    # Prefer cached official copy first (filename is already its verified CRC32), then live UI folder.
    cache = (projects_root or project_module.PROJECTS_ROOT) / game_updates.CACHE_FOLDER
    for ext in ("bin", "xml"):
        candidate = cache / f"{entry[1]}.{ext}"
        try:
            if candidate.stat().st_size == entry[0]:
                return candidate
        except OSError:
            continue
    live = game_dir / "UI" / name
    if gamedata.is_official(live, key, official):
        return live
    # Case-insensitive scan fallback for live UI folder.
    try:
        for child in (game_dir / "UI").iterdir():
            if child.is_file() and child.name.lower() == key and gamedata.is_official(child, key, official):
                return child
    except OSError:
        pass
    return None


def _official_xml_uv_map(
    game_dir: Path,
    official: dict[str, tuple[int, str]],
    projects_root: Path | None,
) -> dict[str, dict[str, list[tuple[int, int, int, int]]]]:
    """Cache em memória dos UVs por XML oficial (evita reler ~365 arquivos a cada revisão)."""
    list_path = game_dir / gamedata.FILE_LIST
    try:
        st = list_path.stat()
        cache_key = (os.path.normcase(os.path.abspath(game_dir)), st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    with _uv_cache_lock:
        cached = _official_uv_cache.get(cache_key)
        if cached is not None:
            return cached
        by_xml: dict[str, dict[str, list[tuple[int, int, int, int]]]] = {}
        for key in official:
            if "/" in key or not key.endswith(".xml"):
                continue
            path = _official_file(game_dir, official, key, projects_root)
            if path is None:
                continue
            try:
                found = extract_xml_uvs(path.read_bytes())
            except OSError:
                continue
            if found:
                by_xml[key] = found
        _official_uv_cache[cache_key] = by_xml
        return by_xml


def _collect_used_uvs(
    folder: Path,
    xml_files: list[str],
    game_dir: Path | None,
    official: dict[str, tuple[int, str]],
    projects_root: Path | None,
    target_dds_keys: set[str],
) -> dict[str, list[tuple[int, int, int, int]]]:
    uvs: dict[str, list[tuple[int, int, int, int]]] = {}
    if not target_dds_keys:
        return uvs

    for rel in xml_files:
        try:
            found = extract_xml_uvs((folder / "ui" / rel).read_bytes())
        except OSError:
            continue
        for key, rects in found.items():
            if key in target_dds_keys:
                uvs.setdefault(key, []).extend(rects)

    if game_dir is not None and official:
        pkg_xml_lower = {name.lower() for name in xml_files}
        for xml_key, found in _official_xml_uv_map(game_dir, official, projects_root).items():
            if xml_key in pkg_xml_lower:
                continue
            for key, rects in found.items():
                if key in target_dds_keys:
                    uvs.setdefault(key, []).extend(rects)
    return uvs


_UNCOMPRESSED_DDS_MODES = {
    (32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000): ("RGBA", "BGRA", 4),
    (32, 0x000000FF, 0x0000FF00, 0x00FF0000, 0xFF000000): ("RGBA", "RGBA", 4),
    (32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0x00000000): ("RGB", "BGRX", 4),
    (32, 0x000000FF, 0x0000FF00, 0x00FF0000, 0x00000000): ("RGB", "RGBX", 4),
    (24, 0x00FF0000, 0x0000FF00, 0x000000FF, 0x00000000): ("RGB", "BGR", 3),
    (24, 0x000000FF, 0x0000FF00, 0x00FF0000, 0x00000000): ("RGB", "RGB", 3),
}


def _load_rgba(path: Path | None) -> Image.Image | None:
    if path is None or not path.is_file():
        return None
    try:
        raw = path.read_bytes()
        if len(raw) >= 128 and raw[:4] == b"DDS ":
            header_size, _flags, height, width = struct.unpack_from("<4I", raw, 4)
            pf_size, pf_flags, _fourcc, bits, rm, gm, bm, am = struct.unpack_from("<II4s5I", raw, 76)
            if header_size == 124 and pf_size == 32 and width > 0 and height > 0 and not (pf_flags & 0x4):
                alpha_mask = am if (pf_flags & 0x1) else 0
                spec = _UNCOMPRESSED_DDS_MODES.get((bits, rm, gm, bm, alpha_mask))
                if spec is not None:
                    mode, raw_mode, bpp = spec
                    need = width * height * bpp
                    if len(raw) >= 128 + need:
                        img = Image.frombytes(
                            mode, (width, height), memoryview(raw)[128:128 + need], "raw", raw_mode, 0, 1
                        )
                        return img if mode == "RGBA" else img.convert("RGBA")
        with Image.open(io.BytesIO(raw)) as img:
            return img.convert("RGBA")
    except Exception:  # noqa: BLE001
        return None


def _pad(img: Image.Image | None, size: tuple[int, int]) -> Image.Image:
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    if img is not None:
        canvas.paste(img, (0, 0))
    return canvas


def _diff_mask(a: Image.Image, b: Image.Image, threshold: int = DIFF_THRESHOLD) -> Image.Image:
    """Retorna imagem modo 'L' (255 onde algum canal RGBA difere > threshold, 0 caso contrário)."""
    diff = ImageChops.difference(a, b)
    r, g, bl, al = diff.split()
    mx = ImageChops.lighter(ImageChops.lighter(r, g), ImageChops.lighter(bl, al))
    return mx.point(lambda v: 255 if v > threshold else 0)


def _uv_mask(size: tuple[int, int], rects: list[tuple[int, int, int, int]], margin: int = UV_MARGIN) -> Image.Image:
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    w, h = size
    for left, top, rw, rh in rects:
        x0 = max(0, left - margin)
        y0 = max(0, top - margin)
        x1 = min(w - 1, left + rw - 1 + margin)
        y1 = min(h - 1, top + rh - 1 + margin)
        if x1 >= x0 and y1 >= y0:
            draw.rectangle((x0, y0, x1, y1), fill=255)
    return mask


def _count_white(mask: Image.Image) -> int:
    # hist[255] = exact count of non-zero (255) pixels; fast C loop in Pillow.
    return int(mask.histogram()[255])


def _clean_text(fields: object) -> str:
    if not isinstance(fields, list):
        return ""
    parts = []
    for value in fields:
        if isinstance(value, str) and value:
            cleaned = _COLOR_TAG.sub("", value).replace("\r\n", " ").replace("\n", " ").strip()
            if cleaned:
                parts.append(cleaned)
    return " · ".join(parts)


def _extract_text_rows(texts: dict | None) -> list[dict]:
    if not isinstance(texts, dict):
        return []
    files = texts.get("files")
    if not isinstance(files, dict):
        return []
    rows: list[dict] = []
    for file_name, records in sorted(files.items()):
        if not isinstance(records, dict):
            continue
        for record_id, record in sorted(records.items(), key=lambda pair: (len(pair[0]), pair[0])):
            if len(rows) >= MAX_TEXT_ROWS:
                return rows
            if not isinstance(record, dict):
                continue
            rows.append({
                "file": file_name,
                "id": str(record_id),
                "before": _clean_text(record.get("original")),
                "after": _clean_text(record.get("fields")),
            })
    return rows


def _data_url(img: Image.Image | None) -> str | None:
    if img is None:
        return None
    view = img
    if max(view.width, view.height) > MAX_RENDER_SIDE:
        view = view.copy()
        view.thumbnail((MAX_RENDER_SIDE, MAX_RENDER_SIDE), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    view.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _package_file(folder: Path, name: str) -> Path:
    """`name` da revisão -> arquivo extraído: os de fora da pasta UI já vêm como `extras/…`."""
    return folder / name if name in cp.EXTRA_FILES else folder / "ui" / name


def _analyze_dds(
    name: str,
    new_path: Path,
    off_path: Path | None,
    rects: list[tuple[int, int, int, int]],
) -> tuple[str, Path | None, DdsSummary]:
    new_img = _load_rgba(new_path)
    off_img = _load_rgba(off_path)

    if new_img is None:
        summary = DdsSummary(
            name=name,
            is_new=off_path is None,
            width=0,
            height=0,
            official_width=off_img.width if off_img else None,
            official_height=off_img.height if off_img else None,
            changed_pixels=0,
            unused_changed_pixels=0,
            uv_known=False,
            has_unused_changes=False,
        )
        return name, off_path, summary

    is_new = off_img is None
    uv_known = bool(rects)

    if is_new:
        changed_pixels = new_img.width * new_img.height
        unused_changed_pixels = 0
        has_unused_changes = False
    else:
        size = (max(new_img.width, off_img.width), max(new_img.height, off_img.height))
        a = _pad(off_img, size)
        b = _pad(new_img, size)
        diff = _diff_mask(a, b)
        changed_pixels = _count_white(diff)
        if uv_known:
            used = _uv_mask(size, rects)
            unused = ImageChops.subtract(diff, used)
            unused_changed_pixels = _count_white(unused)
            has_unused_changes = unused_changed_pixels >= UNUSED_MIN_PIXELS
        else:
            unused_changed_pixels = 0
            has_unused_changes = False

    summary = DdsSummary(
        name=name,
        is_new=is_new,
        width=new_img.width,
        height=new_img.height,
        official_width=off_img.width if off_img else None,
        official_height=off_img.height if off_img else None,
        changed_pixels=changed_pixels,
        unused_changed_pixels=unused_changed_pixels,
        uv_known=uv_known,
        has_unused_changes=has_unused_changes,
    )
    return name, off_path, summary


def prepare_review(
    version_id: str,
    zip_path: Path,
    *,
    expected_sha256: str | None = None,
    game_dir: Path | None = None,
    projects_root: Path | None = None,
    progress: Callable[[int, int], None] | None = None,
    max_workers: int | None = None,
) -> ReviewSession:
    """Valida, extrai o pacote em pasta temporária isolada e analisa DDS/UVs/XMLs/textos."""
    folder = Path(tempfile.mkdtemp(prefix="stz-mod-review-"))
    try:
        contents = cp.validate_package(zip_path, folder, expected_sha256=expected_sha256)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

    xml_files = sorted(name for name in contents.ui_files if name.lower().endswith(".xml"))
    dds_files = sorted(name for name in contents.ui_files if name.lower().endswith(".dds"))
    icon_files = sorted(contents.icon_files)

    official = gamedata.official_ui_files(game_dir) if game_dir is not None else {}
    target_dds_keys = {name.lower() for name in dds_files}
    used_uvs = _collect_used_uvs(folder, xml_files, game_dir, official, projects_root, target_dds_keys)

    session = ReviewSession(
        version_id=version_id,
        folder=folder,
        contents=contents,
        used_uvs=used_uvs,
        xml_files=xml_files,
        icon_files=icon_files,
        text_rows=_extract_text_rows(contents.texts),
    )

    total_dds = len(dds_files) + len(contents.extra_files)
    if progress is not None:
        progress(0, total_dds)

    tasks = [
        (name, folder / "ui" / name, _official_file(game_dir, official, name, projects_root), used_uvs.get(name.lower()) or [])
        for name in dds_files
    ] + [
        (name, _package_file(folder, name), game_extras.original(game_dir, name.split("/", 1)[1]) if game_dir is not None else None, [])
        for name in sorted(contents.extra_files)
    ]
    if total_dds <= 1:
        for idx, (name, new_path, off_path, rects) in enumerate(tasks, 1):
            dds_name, resolved_off, summary = _analyze_dds(name, new_path, off_path, rects)
            session.official_dds[dds_name] = resolved_off
            session.dds[dds_name] = summary
            if progress is not None:
                progress(idx, total_dds)
    else:
        workers = max_workers or min(8, os.cpu_count() or 4)
        done = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers, thread_name_prefix="stz-mod-dds") as pool:
            futures = [pool.submit(_analyze_dds, *task) for task in tasks]
            for future in concurrent.futures.as_completed(futures):
                dds_name, resolved_off, summary = future.result()
                session.official_dds[dds_name] = resolved_off
                session.dds[dds_name] = summary
                done += 1
                if progress is not None:
                    progress(done, total_dds)

    return session


def render_dds_review(session: ReviewSession, name: str) -> dict:
    """Renderiza `new`, `official` e `diff` (com áreas não usadas em vermelho) em PNG data URL."""
    summary = session.dds.get(name)
    if summary is None:
        raise ValueError(f"DDS não encontrado na revisão: {name}")

    new_img = _load_rgba(_package_file(session.folder, name))
    off_img = _load_rgba(session.official_dds.get(name))

    if new_img is None:
        return {**summary.to_dict(), "new": None, "official": _data_url(off_img), "diff": None}

    if off_img is None:
        return {
            **summary.to_dict(),
            "new": _data_url(new_img),
            "official": None,
            "diff": _data_url(new_img),
        }

    size = (max(new_img.width, off_img.width), max(new_img.height, off_img.height))
    a = _pad(off_img, size)
    b = _pad(new_img, size)
    diff_mask = _diff_mask(a, b)

    # Fundo escurecido: áreas inalteradas ficam a ~22% de brilho sobre cinza escuro.
    bg = Image.new("RGBA", size, (12, 14, 18, 255))
    dimmed = Image.alpha_composite(bg, b)
    r, g, bl, _ = dimmed.split()
    dimmed = Image.merge("RGBA", (
        r.point(lambda v: int(v * 0.22)),
        g.point(lambda v: int(v * 0.22)),
        bl.point(lambda v: int(v * 0.22)),
        Image.new("L", size, 255),
    ))

    # Pixels alterados dentro dos UVs usados (ou quando UV não é conhecido): nítidos com leve realce ciano.
    changed_full = Image.alpha_composite(Image.new("RGBA", size, (18, 24, 34, 255)), b)
    cyan_tint = Image.new("RGBA", size, (56, 189, 248, 52))
    changed_used = Image.alpha_composite(changed_full, cyan_tint)
    diff_img = Image.composite(changed_used, dimmed, diff_mask)

    rects = session.used_uvs.get(name.lower()) or []
    if rects:
        used_mask = _uv_mask(size, rects)
        unused_mask = ImageChops.subtract(diff_mask, used_mask)
        if _count_white(unused_mask) > 0:
            red_alert = Image.alpha_composite(
                Image.alpha_composite(Image.new("RGBA", size, (36, 8, 8, 255)), b),
                Image.new("RGBA", size, (255, 59, 48, 175)),
            )
            diff_img = Image.composite(red_alert, diff_img, unused_mask)

    return {
        **summary.to_dict(),
        "new": _data_url(new_img),
        "official": _data_url(off_img),
        "diff": _data_url(diff_img),
    }


__all__ = [
    "DdsSummary",
    "ReviewSession",
    "extract_xml_uvs",
    "prepare_review",
    "render_dds_review",
]
