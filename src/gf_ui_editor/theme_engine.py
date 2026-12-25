"""Motor de temas do Estúdio de Temas (baseado em OKLab + semântica de UVs dos XMLs).

Sem dependência de OpenCV (apenas NumPy + Pillow). Mantém backup dos arquivos originais
em ``<projeto>/_theme_backup/`` (fora de ``ui/``) para permitir alternar e testar temas
repetidamente sem degradar as texturas, e grava um checkpoint em ``Versões`` antes de aplicar.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import time
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image

from . import disk_space, gamedata, game_updates, pattern, project as project_module, theme_recipe, versions

SKIP_DDS_DEFAULT = frozenset({
    "a10666.dds",
    "f95005.dds",
    "mission01.dds",
    "systemcursors.dds",
    "talent.dds",
    "title.dds",
    "elements64.dds",
    "main3.dds",
    "uiobj120.dds",
    "uiobj20.dds",
})

# Ordem sugerida para o seletor de preview no Estúdio de Temas.
PREVIEW_PRIORITY: tuple[tuple[str, str], ...] = (
    ("uiobj02.dds", "Janelas e botões (uiobj02)"),
    ("uiobj01.dds", "Painéis principais (uiobj01)"),
    ("uiobj-charsheet.dds", "Personagem (uiobj-charsheet)"),
    ("uiobj-settings.dds", "Configurações (uiobj-settings)"),
    ("uiobj-immo.dds", "Dungeons imortais (uiobj-immo)"),
    ("main.dds", "HUD e barras HP/MP (main)"),
    ("uiobj17.dds", "Extras e ícones (uiobj17)"),
    ("uiobj03.dds", "Abas e molduras (uiobj03)"),
    ("uiobj-gallery.dds", "Galeria (uiobj-gallery)"),
    ("auction01.dds", "Leilão (auction01)"),
)

DEFAULT_MODERN_SOURCE_PROFILE: dict = {
    "violet_hue_min_deg": 225,
    "violet_hue_max_deg": 315,
    "min_saturation": 0.34,
    "alpha_threshold": 16,
    "scrollbar_min_height": 40,
    "scrollbar_min_aspect": 4.0,
    "scrollbar_max_width": 28,
    "gradient_min_area": 80,
    "gradient_min_height": 6,
    "gradient_min_v_span": 22,
    "gradient_min_sat_median": 0.55,
    "gradient_max_row_col_std_ratio": 0.48,
    "gradient_min_col_std": 7.0,
    "gradient_min_fill_ratio": 0.65,
    "trim_max_sat": 0.46,
    "trim_min_v": 145,
    "recessed_min_sat": 0.9,
    "secondary_max_v": 118,
    "elevated_min_v": 165,
    "neutral_frame_rgb": 192,
    "neutral_frame_tol": 4,
    "neutral_frame_min_area": 200,
}

DEFAULT_OFFICIAL_SOURCE_PROFILE: dict = {
    "alpha_threshold": 16,
    "min_beige_pct": 30.0,
    "warm_hue_min": 12,
    "warm_hue_max": 72,
    "warm_sat_max": 0.36,
    "warm_sat_feather": 0.10,
    "neutral_sat_max": 0.11,
    "neutral_sat_feather": 0.05,
}

DEFAULT_NEUTRAL_PRESERVE_PROFILE: dict = {
    "alpha_threshold": 16,
    "neutral_sat_max": 0.32,
    "neutral_sat_feather": 0.10,
    "min_neutral_pct": 25.0,
}

LIGHT_FONT_COLORS_DEFAULT = frozenset({
    16777215,  # #FFFFFF
    14212588,  # #ECDDD8
    12632256,  # #C0C0C0
    65535,     # #FFFF00
    8454143,   # #FFFF80
})

TEXT_BEARING_TAGS = frozenset({
    "TextNode",
    "EditNode",
    "SingleEditNode",
    "MultiEditNode",
    "ListBoxNode",
    "ListNode",
    "ComboBoxNode",
})

OUTLINE_SKIP_DARK_TEXT: dict[str, set[str]] = {
    "fellowship_family.xml": {str(i) for i in range(5101, 5115)} | {str(i) for i in range(5701, 5715)},
    "fellowship_friends.xml": {str(i) for i in range(5101, 5113)} | {str(i) for i in range(6101, 6108)},
    "fellowship_search.xml": {str(i) for i in range(3100, 3109)},
    "fellowship_mentorship.xml": {str(i) for i in range(300, 306)},
    "fellowship_searchteam.xml": {str(i) for i in range(3100, 3106)} | {str(i) for i in range(4100, 4104)},
}

BACKUP_FOLDER = "_theme_backup"
THEME_RECIPE_FILE = "theme-recipe.json"
THEME_BASES_FOLDER = ".theme-bases"
MODERN_BASE_SUBDIR = "ui-violet"
DXT5_SIZE_THRESHOLD = 4 * 1024 * 1024  # 4 MiB: compacta atlases grandes para compatibilidade com o catálogo.
BASE_PROBE_ATLASES: tuple[str, ...] = ("uiobj02.dds", "uiobj01.dds", "uiobj03.dds")

Rect = tuple[int, int, int, int]  # (left, top, width, height)


# ---------------------------------------------------------------------------
# Matemática de cor (NumPy puro)
# ---------------------------------------------------------------------------

def hex_to_rgb(value: str) -> np.ndarray:
    h = value.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6:
        raise ValueError(f"Cor hexadecimal inválida: {value!r}")
    return np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=np.float32)


def rgb_to_hex(rgb: np.ndarray) -> str:
    r, g, b = [int(np.clip(round(float(c)), 0, 255)) for c in rgb]
    return f"#{r:02X}{g:02X}{b:02X}"


def hex_to_colorref(value: str) -> int:
    r, g, b = hex_to_rgb(value).astype(int).tolist()
    return r | (g << 8) | (b << 16)


def _normalize_hex(value: object, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    h = value.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) == 6 and re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return f"#{h.upper()}"
    return fallback


def rgb_to_hsv_np(rgb_u8: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Devolve (hue_deg [0..360), sat [0..1], val [0..255]) em float32."""
    rgb = rgb_u8.astype(np.float32) / 255.0
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    hue = np.zeros_like(cmax)
    nz = delta > 1e-6
    rm = nz & (cmax == r)
    gm = nz & (cmax == g) & ~rm
    bm = nz & ~rm & ~gm
    hue[rm] = ((g[rm] - b[rm]) / delta[rm]) % 6.0
    hue[gm] = ((b[gm] - r[gm]) / delta[gm]) + 2.0
    hue[bm] = ((r[bm] - g[bm]) / delta[bm]) + 4.0
    hue_deg = (hue * 60.0) % 360.0

    sat = np.zeros_like(cmax)
    pos = cmax > 1e-6
    sat[pos] = delta[pos] / cmax[pos]
    return hue_deg, sat, cmax * 255.0


def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, np.power((c + 0.055) / 1.055, 2.4))


def _linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def rgb_to_oklab(rgb_255: np.ndarray) -> np.ndarray:
    lin = _srgb_to_linear(rgb_255 / 255.0)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = np.cbrt(np.maximum(l, 0.0)), np.cbrt(np.maximum(m, 0.0)), np.cbrt(np.maximum(s, 0.0))
    return np.stack([
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    ], axis=-1)


def oklab_to_rgb(lab: np.ndarray) -> np.ndarray:
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ * l_ * l_, m_ * m_ * m_, s_ * s_ * s_
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    bb = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return np.clip(_linear_to_srgb(np.stack([r, g, bb], axis=-1)) * 255.0, 0.0, 255.0)


def _oklab_shift(hex_col: str, delta_l: float, chroma_scale: float = 1.0) -> str:
    lab = rgb_to_oklab(hex_to_rgb(hex_col))
    lab[0] = float(np.clip(lab[0] + delta_l, 0.02, 0.995))
    lab[1] *= chroma_scale
    lab[2] *= chroma_scale
    return rgb_to_hex(oklab_to_rgb(lab))


def _oklab_mix(hex_a: str, hex_b: str, t: float) -> str:
    lab_a = rgb_to_oklab(hex_to_rgb(hex_a))
    lab_b = rgb_to_oklab(hex_to_rgb(hex_b))
    return rgb_to_hex(oklab_to_rgb(lab_a * (1.0 - t) + lab_b * t))


def sample_gradient_oklab(stops: list, t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    pos = np.array([s[0] for s in stops], dtype=np.float32)
    cols_rgb = np.stack([hex_to_rgb(s[1]) for s in stops], axis=0)
    cols_lab = rgb_to_oklab(cols_rgb)
    out_lab = np.zeros(t.shape + (3,), dtype=np.float32)
    for c in range(3):
        out_lab[..., c] = np.interp(t, pos, cols_lab[:, c])
    return oklab_to_rgb(out_lab)


def _box_mean_2d(arr_f: np.ndarray, size: int = 9) -> np.ndarray:
    r = size // 2
    padded = np.pad(arr_f, ((r + 1, r), (r + 1, r)), mode="edge")
    cs = padded.cumsum(axis=0).cumsum(axis=1)
    h, w = arr_f.shape
    return (
        cs[size:size + h, size:size + w]
        - cs[0:h, size:size + w]
        - cs[size:size + h, 0:w]
        + cs[0:h, 0:w]
    ) / float(size * size)


def connected_components_4(mask: np.ndarray) -> tuple[int, np.ndarray, list[tuple[int, int, int, int, int]]]:
    """4-conectividade exata via scanline run-length union-find (rápido sem SciPy).

    Devolve (num_labels, labels_int32, stats) com stats=(x0, y0, w, h, area).
    """
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    stats: list[tuple[int, int, int, int, int]] = [(0, 0, 0, 0, 0)]
    if not np.any(mask):
        return 0, labels, stats

    # Encontra runs horizontais [x0, x1) em cada linha que possui ao menos 1 True.
    row_has = np.any(mask, axis=1)
    row_indices = np.flatnonzero(row_has).tolist()
    padded = np.zeros(w + 2, dtype=np.int8)

    parent: list[int] = [0]
    row_runs: dict[int, list[tuple[int, int, int]]] = {}
    prev_y = -2
    prev_runs: list[tuple[int, int, int]] = []

    def _find(x: int) -> int:
        root = x
        while parent[root] != root:
            root = parent[root]
        while parent[x] != root:
            nxt = parent[x]
            parent[x] = root
            x = nxt
        return root

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra == rb:
            return
        if ra < rb:
            parent[rb] = ra
        else:
            parent[ra] = rb

    for y in row_indices:
        padded[1:-1] = mask[y]
        diff = np.diff(padded)
        starts = np.flatnonzero(diff == 1).tolist()
        ends = np.flatnonzero(diff == -1).tolist()
        cur: list[tuple[int, int, int]] = []
        pi = 0
        pn = len(prev_runs) if y == prev_y + 1 else 0
        for s, e in zip(starts, ends):
            rid = len(parent)
            parent.append(rid)
            if pn:
                while pi < pn and prev_runs[pi][1] <= s:
                    pi += 1
                pj = pi
                while pj < pn and prev_runs[pj][0] < e:
                    _union(rid, prev_runs[pj][2])
                    pj += 1
            cur.append((s, e, rid))
        row_runs[y] = cur
        prev_y = y
        prev_runs = cur

    # Remapeia raízes para IDs contíguos 1..N e agrega bounding boxes/áreas.
    remap: dict[int, int] = {}
    x0s: list[int] = [0]
    y0s: list[int] = [0]
    x1s: list[int] = [0]
    y1s: list[int] = [0]
    areas: list[int] = [0]

    for y in row_indices:
        row_lbl = labels[y]
        for s, e, rid in row_runs[y]:
            root = _find(rid)
            cid = remap.get(root)
            if cid is None:
                cid = len(stats)
                remap[root] = cid
                stats.append((0, 0, 0, 0, 0))
                x0s.append(s)
                y0s.append(y)
                x1s.append(e)
                y1s.append(y + 1)
                areas.append(e - s)
            else:
                if s < x0s[cid]:
                    x0s[cid] = s
                if e > x1s[cid]:
                    x1s[cid] = e
                y1s[cid] = y + 1
                areas[cid] += e - s
            row_lbl[s:e] = cid

    for cid in range(1, len(stats)):
        stats[cid] = (x0s[cid], y0s[cid], x1s[cid] - x0s[cid], y1s[cid] - y0s[cid], areas[cid])
    return len(stats) - 1, labels, stats


# ---------------------------------------------------------------------------
# Leitura e gravação DDS (BGRA32 direto + DXT5 automático para atlases grandes)
# ---------------------------------------------------------------------------

def is_uncompressed_bgra32(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            raw_head = handle.read(128)
        size = os.stat(path).st_size
    except OSError:
        return False
    if len(raw_head) < 128 or raw_head[:4] != b"DDS ":
        return False
    h, w = struct.unpack("<II", raw_head[12:20])
    _, pf_fourcc, pf_bpp, r_mask, g_mask, b_mask, a_mask = struct.unpack("<I4sIIIII", raw_head[80:108])
    return (
        pf_fourcc == b"\x00\x00\x00\x00"
        and pf_bpp == 32
        and (r_mask, g_mask, b_mask, a_mask) == (0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
        and size == 128 + w * h * 4
    )


def make_bgra32_dds_header(width: int, height: int) -> bytes:
    header = (
        b"DDS "
        + struct.pack("<7I", 124, 0x100F, height, width, width * 4, 0, 1)
        + (b"\x00" * 44)
        + struct.pack(
            "<II4sIIIII",
            32, 0x41, b"\x00\x00\x00\x00", 32,
            0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000,
        )
        + struct.pack("<5I", 0x1000, 0, 0, 0, 0)
    )
    return header


def read_dds_bgra(path: Path) -> tuple[bytes, np.ndarray]:
    raw = path.read_bytes()
    header = raw[:128]
    if header[:4] != b"DDS ":
        raise ValueError(f"{path}: não é um arquivo DDS válido")
    h, w = struct.unpack("<II", header[12:20])
    payload = raw[128:]
    if len(payload) != w * h * 4:
        raise ValueError(f"{path}: tamanho de payload DDS inconsistente")
    bgra = np.frombuffer(payload, dtype=np.uint8).reshape((h, w, 4))
    rgba = bgra[:, :, [2, 1, 0, 3]].copy()
    return header, rgba


def read_dds_any(path: Path) -> tuple[bytes, np.ndarray] | None:
    if is_uncompressed_bgra32(path):
        return read_dds_bgra(path)
    try:
        with open(path, "rb") as handle:
            if handle.read(4) != b"DDS ":
                return None
        with Image.open(path) as im:
            rgba = np.asarray(im.convert("RGBA"), dtype=np.uint8).copy()
    except Exception:
        return None
    h, w = rgba.shape[:2]
    return make_bgra32_dds_header(w, h), rgba


def _bleed_transparent_blocks_for_dxt5(rgba: np.ndarray) -> np.ndarray:
    """Preenche o RGB de pixels transparentes (alpha=0) em blocos 4x4 mistos com a média opaca do bloco.

    Evita que o compressor DXT5 escolha endpoints com base em (255,255,255,a=0) e gere halos cinzas
    em cantos arredondados de janelas. O canal alpha permanece 100% intacto.
    """
    h, w = rgba.shape[:2]
    blocks = rgba.reshape(h // 4, 4, w // 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(h // 4, w // 4, 16, 4)
    op = blocks[:, :, :, 3] > 0
    cnt = op.sum(axis=-1)
    mixed = (cnt > 0) & (cnt < 16)
    if not np.any(mixed):
        return rgba
    out = blocks.copy()
    m_rgb = out[mixed, :, :3].astype(np.float32)
    m_op = op[mixed]
    mean_rgb = np.round((m_rgb * m_op[:, :, None]).sum(axis=1) / cnt[mixed, None]).astype(np.uint8)
    m_out = out[mixed]
    m_out[:, :, :3] = np.where(m_op[:, :, None], m_out[:, :, :3], mean_rgb[:, None, :])
    out[mixed] = m_out
    return out.reshape(h // 4, w // 4, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(h, w, 4)


def write_dds_bgra(path: Path, header: bytes, rgba: np.ndarray, *, compress_large: bool = True) -> None:
    h, w = rgba.shape[:2]
    path.parent.mkdir(parents=True, exist_ok=True)
    raw_size = 128 + w * h * 4
    if compress_large and raw_size >= DXT5_SIZE_THRESHOLD and w % 4 == 0 and h % 4 == 0:
        try:
            buf = io.BytesIO()
            Image.fromarray(_bleed_transparent_blocks_for_dxt5(rgba), mode="RGBA").save(buf, format="DDS", pixel_format="DXT5")
            data = buf.getvalue()
            if data[:4] == b"DDS ":
                path.write_bytes(data)
                return
        except Exception:
            pass
    bgra = rgba[:, :, [2, 1, 0, 3]].copy()
    with open(path, "wb") as handle:
        handle.write(header)
        handle.write(bgra.tobytes())


# ---------------------------------------------------------------------------
# Mapa semântico de UVs dos XMLs + sincronização de fontes
# ---------------------------------------------------------------------------

@dataclass
class DdsUvSemantics:
    nor_rects: set[Rect] = field(default_factory=set)
    progress_rects: set[Rect] = field(default_factory=set)
    focus_rects: set[Rect] = field(default_factory=set)
    down_rects: set[Rect] = field(default_factory=set)
    disable_rects: set[Rect] = field(default_factory=set)
    thumb_rects: set[Rect] = field(default_factory=set)


def _uv_rect(el: ET.Element, prefix: str) -> Rect | None:
    at = el.attrib

    def _get(suf: str) -> int:
        for key in (f"{prefix}{suf}", f"NorUV{suf}"):
            if key in at:
                return int(float(at[key]))
        for key, value in at.items():
            if key.endswith(suf):
                return int(float(value))
        return 0

    try:
        l, t, w, h = _get("Left"), _get("Top"), _get("Width"), _get("Height")
    except ValueError:
        return None
    if w > 0 and h > 0 and l >= 0 and t >= 0:
        return (l, t, w, h)
    return None


def build_xml_uv_map(ui_dir: Path) -> dict[str, DdsUvSemantics]:
    uv_map: dict[str, DdsUvSemantics] = {}
    if not ui_dir.is_dir():
        return uv_map
    for xp in sorted(ui_dir.glob("*.xml")):
        if xp.stem.lower().endswith(("_bac", "_bak", "_old", "_backup")):
            continue
        try:
            raw = xp.read_bytes()
        except OSError:
            continue
        try:
            txt = raw.decode("cp950")
        except UnicodeDecodeError:
            txt = raw.decode("utf-8", errors="replace")
        try:
            tree = ET.fromstring(txt)
        except ET.ParseError:
            continue

        for elem in tree.iter("BaseWndProperty"):
            bg = elem.find("BackGroundMap")
            if bg is None:
                continue
            bmap = bg.attrib.get("BGmap", "").strip().lower()
            if not bmap:
                continue
            sem = uv_map.setdefault(bmap, DdsUvSemantics())

            nor = bg.find("NorUV")
            if nor is not None:
                nr = _uv_rect(nor, "NorUV")
                if nr:
                    sem.nor_rects.add(nr)
                    pn = elem.find("ProgressNode")
                    if pn is not None:
                        added_offset = False
                        off_uv = pn.find("OffSetUV")
                        if off_uv is not None:
                            for child in off_uv:
                                if "x" in child.attrib and "y" in child.attrib:
                                    try:
                                        dx = int(float(child.attrib["x"]))
                                        dy = int(float(child.attrib["y"]))
                                    except ValueError:
                                        continue
                                    px, py = nr[0] + dx, nr[1] + dy
                                    if px >= 0 and py >= 0:
                                        sem.progress_rects.add((px, py, nr[2], nr[3]))
                                        added_offset = True
                        if not added_offset:
                            sem.progress_rects.add(nr)

            btn = elem.find("ButtonNode")
            if btn is not None:
                for tag, target in (
                    ("FocusUV", sem.focus_rects),
                    ("DownUV", sem.down_rects),
                    ("DisableUV", sem.disable_rects),
                ):
                    node = btn.find(tag)
                    if node is not None:
                        r = _uv_rect(node, tag)
                        if r:
                            target.add(r)

            trk = elem.find("TrackNode")
            if trk is not None:
                th = trk.find("ThumbUV")
                if th is not None:
                    r = _uv_rect(th, "ThumbUV")
                    if r and r[2] >= 3 and r[3] >= 3:
                        sem.thumb_rects.add(r)
    return uv_map


def repair_utf8_xmls_to_big5(ui_dir: Path, xml_backup_dir: Path) -> list[str]:
    repaired: list[str] = []
    for xp in sorted(ui_dir.glob("*.xml")):
        try:
            raw = xp.read_bytes()
        except OSError:
            continue
        try:
            raw.decode("cp950")
            continue
        except UnicodeDecodeError:
            pass
        try:
            big5_bytes = raw.decode("utf-8").encode("cp950")
        except (UnicodeDecodeError, UnicodeEncodeError):
            continue
        xml_backup_dir.mkdir(parents=True, exist_ok=True)
        bak = xml_backup_dir / xp.name
        if not bak.exists():
            shutil.copy2(xp, bak)
        xp.write_bytes(big5_bytes)
        repaired.append(xp.name)
    return repaired


def _white_fades(background: str) -> bool:
    """Letra branca sem contorno fica difícil de ler sobre esta cor."""
    channels = hex_to_rgb(background).astype(np.float64) / 255.0
    linear = np.where(channels <= 0.04045, channels / 12.92, ((channels + 0.055) / 1.055) ** 2.4)
    return 1.05 / (float(linear @ (0.2126, 0.7152, 0.0722)) + 0.05) < 4.0


_CTRL_TAG_RE = re.compile(r"<BaseWndProperty\b([^>]*)>|<BaseCtrlProperty\b[^>]*/>")
_FONT_RE = re.compile(r'\b(FontColor|FontStyle)="(-?\d+)"')
_WINDOW_ID_RE = re.compile(r'WindowID="([^"]*)"')


def _font_tags(text: str) -> list[tuple[tuple[str, int], re.Match[str]]]:
    """(controle, quantas vezes o ID já apareceu) e o BaseCtrlProperty dele."""
    found, times, owner = [], {}, None
    for match in _CTRL_TAG_RE.finditer(text):
        if match[1] is not None:
            window = _WINDOW_ID_RE.search(match[1])
            name = window[1] if window else ""
            times[name] = times.get(name, 0) + 1
            owner = name, times[name]
        elif owner is not None:
            found.append((owner, match))
            owner = None
    return found


def with_original_fonts(current: str, original: str) -> str:
    """O XML como está hoje, só com a cor e o contorno das letras de antes do tema."""
    before = {owner: dict(_FONT_RE.findall(match[0])) for owner, match in _font_tags(original)}
    parts, end = [], 0
    for owner, match in _font_tags(current):
        fonts = before.get(owner, {})
        parts += current[end:match.start()], _FONT_RE.sub(lambda m: f'{m[1]}="{fonts.get(m[1], m[2])}"', match[0])
        end = match.end()
    return "".join((*parts, current[end:]))


def sync_xml_font_colors(ui_dir: Path, xml_backup_dir: Path, theme: dict) -> tuple[int, int]:
    sync_cfg = theme.get("xml_font_sync", {})
    if not sync_cfg.get("enabled", False):
        return 0, 0

    strategy = sync_cfg.get("strategy", "dark_ink")
    ink_colorref = str(hex_to_colorref(sync_cfg.get("light_bg_ink_hex", "#1A1A20")))
    dark_bg_ink_colorref = str(hex_to_colorref(sync_cfg.get("dark_bg_ink_hex", "#F0E8D5")))
    max_luma = float(sync_cfg.get("max_luma", 0.35))
    target_colors = {int(c) for c in sync_cfg.get("replace_colors", LIGHT_FONT_COLORS_DEFAULT)}
    skip_top_max = int(sync_cfg.get("skip_top_max", 24))

    xml_backup_dir.mkdir(parents=True, exist_ok=True)
    files_changed = 0
    replacements_total = 0

    ctrl_re = re.compile(r"<BaseCtrlProperty\b[^>]*/>")
    fc_re = re.compile(r'(FontColor=")(-?\d+)(")')
    fs_re = re.compile(r'(FontStyle=")(\d+)(")')
    wnd_open_re = re.compile(r"<BaseWndProperty\b([^>]*)>")
    wid_attr_re = re.compile(r'WindowID="([^"]*)"')

    for xp in sorted(ui_dir.glob("*.xml")):
        bak = xml_backup_dir / xp.name
        if not bak.exists():
            shutil.copy2(xp, bak)

        raw = bak.read_bytes()
        mine = xp.read_bytes()
        if mine != raw:
            # o arquivo pode ter sido editado ou consertado depois do tema: isso fica, só as letras voltam
            try:
                kept = with_original_fonts(mine.decode("cp950"), raw.decode("cp950"))
                ET.fromstring(kept)
                if kept.encode("cp950") != raw:
                    raw = kept.encode("cp950")
                    bak.write_bytes(raw)
            except (UnicodeError, ET.ParseError):
                pass
        try:
            text = raw.decode("cp950")
        except UnicodeDecodeError:
            try:
                text = raw.decode("utf-8")
                text.encode("cp950")
            except (UnicodeDecodeError, UnicodeEncodeError):
                continue

        skip_ids: set[str] = set()
        outline_ids: set[str] = set()
        try:
            tree = ET.fromstring(text)
            for elem in tree.iter("BaseWndProperty"):
                wid = elem.attrib.get("WindowID", "")
                if strategy == "outline_white":
                    if elem.find("ButtonNode") is not None:
                        continue
                    if not any(c.tag in TEXT_BEARING_TAGS for c in elem):
                        continue
                    cp = elem.find("BaseCtrlProperty")
                    if cp is not None and cp.attrib.get("FontStyle") == "0":
                        outline_ids.add(wid)
                else:
                    top = elem.attrib.get("WindowTop")
                    if elem.find("ButtonNode") is not None:
                        skip_ids.add(wid)
                    if top is not None:
                        try:
                            if int(float(top)) <= skip_top_max:
                                skip_ids.add(wid)
                        except ValueError:
                            pass
        except ET.ParseError:
            continue

        events: list[tuple[int, int, str]] = []
        changed_here = 0

        for m in ctrl_re.finditer(text):
            tag = m.group(0)
            if strategy == "light_ink":
                fc_m = fc_re.search(tag)
                if not fc_m:
                    continue
                c_val = int(fc_m.group(2))
                if c_val < 0:
                    continue
                r = (c_val & 0xFF) / 255.0
                g = ((c_val >> 8) & 0xFF) / 255.0
                b = ((c_val >> 16) & 0xFF) / 255.0

                def _lin(ch: float) -> float:
                    return ch / 12.92 if ch <= 0.04045 else ((ch + 0.055) / 1.055) ** 2.4

                luma = 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)
                if (luma <= max_luma and max(r, g, b) <= 0.55) or luma <= 0.08:
                    new_tag = tag[:fc_m.start(2)] + dark_bg_ink_colorref + tag[fc_m.end(2):]
                    events.append((m.start(), m.end(), new_tag))
                    changed_here += 1
                continue

            fs_m = fs_re.search(tag)
            if not fs_m or fs_m.group(2) != "0":
                continue

            prefix = text[max(0, m.start() - 600):m.start()]
            opens = list(wnd_open_re.finditer(prefix))
            if not opens:
                continue
            wm = wid_attr_re.search(opens[-1].group(1))
            wid = wm.group(1) if wm else ""

            if strategy == "outline_white":
                if wid not in outline_ids:
                    continue
                if wid in OUTLINE_SKIP_DARK_TEXT.get(xp.name.lower(), set()):
                    if not sync_cfg.get("ink_names", True):  # tema escuro: o jogo pinta o nome, e o contorno preto atrapalha
                        continue
                    fc_m = fc_re.search(tag)
                    if not fc_m:
                        continue
                    new_tag = tag[:fc_m.start(2)] + ink_colorref + tag[fc_m.end(2):]
                    events.append((m.start(), m.end(), new_tag))
                    changed_here += 1
                    continue
                new_tag = tag[:fs_m.start(2)] + "1" + tag[fs_m.end(2):]
                fc_m = fc_re.search(new_tag)
                if fc_m:
                    c_val = int(fc_m.group(2))
                    if c_val < 0:
                        c_val &= 0xFFFFFF
                    if max(c_val & 0xFF, (c_val >> 8) & 0xFF, (c_val >> 16) & 0xFF) < 160:
                        new_tag = new_tag[:fc_m.start(2)] + "16777215" + new_tag[fc_m.end(2):]
                events.append((m.start(), m.end(), new_tag))
                changed_here += 1
            else:
                fc_m = fc_re.search(tag)
                if not fc_m or int(fc_m.group(2)) not in target_colors:
                    continue
                if wid and wid in skip_ids:
                    continue
                new_tag = tag[:fc_m.start(2)] + ink_colorref + tag[fc_m.end(2):]
                events.append((m.start(), m.end(), new_tag))
                changed_here += 1

        if changed_here > 0:
            parts: list[str] = []
            cur = 0
            for s, e, rep in events:
                parts.append(text[cur:s])
                parts.append(rep)
                cur = e
            parts.append(text[cur:])
            try:
                encoded = "".join(parts).encode("cp950")
                ET.fromstring(encoded.decode("cp950"))
            except (UnicodeEncodeError, ET.ParseError):
                continue
            xp.write_bytes(encoded)
            files_changed += 1
            replacements_total += changed_here
        elif xp.read_bytes() != bak.read_bytes():
            try:
                bak_raw = bak.read_bytes()
                bak_raw.decode("cp950")
                xp.write_bytes(bak_raw)
            except UnicodeDecodeError:
                pass

    return files_changed, replacements_total


# ---------------------------------------------------------------------------
# Processamento semântico das texturas
# ---------------------------------------------------------------------------

def _detect_multihue_horizontal_bars(
    opaque: np.ndarray, hue_deg: np.ndarray, sat: np.ndarray, val: np.ndarray
) -> np.ndarray:
    h, w = opaque.shape
    raw = np.zeros((h, w), dtype=bool)
    colorful = opaque & (sat >= 0.42) & (val >= 95.0)
    for y in range(h):
        row = colorful[y]
        if int(row.sum()) < 80:
            continue
        padded = np.concatenate(([False], row, [False]))
        diff = np.diff(padded.astype(np.int8))
        starts = np.where(diff == 1)[0]
        ends = np.where(diff == -1)[0]
        for s, e in zip(starts, ends):
            if (e - s) < 80:
                continue
            # matiz quase igual na linha toda (o roxo da Violet): não passaria no teste de baixo, que é caro
            if float(hue_deg[y, s:e].max() - hue_deg[y, s:e].min()) < 13.9:
                continue
            rad = np.deg2rad(hue_deg[y, s:e])
            step = np.abs(np.rad2deg(np.angle(np.exp(1j * np.diff(rad)))))
            if float(step.max()) > 40.0 or float(np.percentile(step, 95)) > 10.0:
                continue
            mean_ang = np.arctan2(np.mean(np.sin(rad)), np.mean(np.cos(rad)))
            ang_diff = np.abs(np.rad2deg(np.angle(np.exp(1j * (rad - mean_ang)))))
            hue_spread = float(np.percentile(ang_diff, 95) - np.percentile(ang_diff, 5))
            hue_iqr = float(np.percentile(ang_diff, 75) - np.percentile(ang_diff, 25))
            if hue_spread >= 14.0 and hue_iqr >= 3.0:
                raw[y, s:e] = True
    if np.any(raw):
        up = np.zeros_like(raw)
        dn = np.zeros_like(raw)
        up[1:] = raw[:-1]
        dn[:-1] = raw[1:]
        raw |= colorful & up & dn
    bar_mask = np.zeros((h, w), dtype=bool)
    if np.any(raw):
        n, labels, stats = connected_components_4(raw)
        for cid in range(1, n + 1):
            x0, y0, cw, ch, area = stats[cid]
            if cw >= 80 and 4 <= ch <= 32 and (area / max(1, cw * ch)) >= 0.70:
                bar_mask[y0:y0 + ch, x0:x0 + cw] |= labels[y0:y0 + ch, x0:x0 + cw] == cid
    return bar_mask


def _is_1d_vertical_gradient(
    sub_mask: np.ndarray, sub_val: np.ndarray, sub_sat: np.ndarray,
    area: int, cw: int, ch: int, prof: dict,
) -> bool:
    if (area / float(max(1, cw * ch))) < float(prof.get("gradient_min_fill_ratio", 0.65)):
        return False
    if float(np.median(sub_sat[sub_mask])) < float(prof.get("gradient_min_sat_median", 0.55)):
        return False
    row_stds = [float(sub_val[y][sub_mask[y]].std()) for y in range(ch) if int(sub_mask[y].sum()) >= 4]
    col_stds = [float(sub_val[:, x][sub_mask[:, x]].std()) for x in range(cw) if int(sub_mask[:, x].sum()) >= 4]
    if not row_stds or not col_stds:
        return False
    mean_col_std = float(np.mean(col_stds))
    if mean_col_std < float(prof.get("gradient_min_col_std", 7.0)):
        return False
    return (float(np.mean(row_stds)) / max(1.0, mean_col_std)) <= float(prof.get("gradient_max_row_col_std_ratio", 0.48))


def plain_name_columns(rgba: np.ndarray) -> np.ndarray:
    """A Violet pinta de amarelo a coluna "Nome" de Amigos, Pesquisa e Guilda; aqui ela vira linha comum.

    Cada linha amarela recebe a cor da célula ao lado, para o tema tratá-la como o resto da tabela.
    """
    red, green, blue = (rgba[:, :, channel].astype(np.int16) for channel in range(3))
    olive = (red > 140) & (red < 172) & (np.abs(red - green) < 9) & (blue < 30) & (rgba[:, :, 3] > 200)
    if np.count_nonzero(olive) < 400:
        return rgba
    count, labels, stats = connected_components_4(olive)
    rows = [index for index in range(1, count + 1) if 60 <= stats[index][2] <= 100 and 9 <= stats[index][3] <= 14 and stats[index][4] >= 500]
    if len(rows) < 3:  # uma lista tem várias linhas; peça solta amarela é outra coisa
        return rgba
    result = rgba.copy()
    for index in rows:
        left, top, width, height, _area = (int(value) for value in stats[index])
        beside = rgba[top + height // 2, left + width + 3:left + width + 12, :3]
        if not len(beside):
            continue
        box = slice(top, top + height), slice(left, left + width)
        result[box][labels[box] == index, :3] = np.median(beside, axis=0).astype(np.uint8)
    return result


def _detect_photo_regions(
    opaque: np.ndarray, is_outline: np.ndarray, rgb_u8: np.ndarray,
    hue_deg: np.ndarray, sat: np.ndarray, val: np.ndarray,
    hmin: float, hmax: float,
) -> np.ndarray:
    h, w = opaque.shape
    photo_mask = np.zeros((h, w), dtype=bool)
    n, lbl, stats = connected_components_4(opaque & ~is_outline)
    for cid in range(1, n + 1):
        x0, y0, cw, ch, area = stats[cid]
        if area < 1500 or area > 45000:
            continue
        sm = lbl[y0:y0 + ch, x0:x0 + cw] == cid
        sr = rgb_u8[y0:y0 + ch, x0:x0 + cw][sm]
        q = (
            ((sr[:, 0] >> 4).astype(np.uint32) << 8)
            | ((sr[:, 1] >> 4).astype(np.uint32) << 4)
            | (sr[:, 2] >> 4).astype(np.uint32)
        )
        _, counts = np.unique(q, return_counts=True)
        uniq_q = int(len(counts))
        max_bin_pct = float(counts.max()) / float(len(q))
        if uniq_q < 25 or max_bin_pct >= 0.55:
            continue
        sub_v = val[y0:y0 + ch, x0:x0 + cw]
        row_stds = [float(sub_v[y][sm[y]].std()) for y in range(0, ch, max(1, ch // 16)) if int(sm[y].sum()) >= 12]
        if not row_stds or float(np.mean(row_stds)) < 4.0:
            continue
        sub_h = hue_deg[y0:y0 + ch, x0:x0 + cw][sm]
        sub_s = sat[y0:y0 + ch, x0:x0 + cw][sm]
        nv_pct = float(((sub_s >= 0.18) & ((sub_h < hmin - 10) | (sub_h > hmax + 10))).mean())
        if nv_pct >= 0.10 or (uniq_q >= 80 and max_bin_pct < 0.45):
            photo_mask[y0:y0 + ch, x0:x0 + cw] |= sm & ~_window_ground(rgb_u8[y0:y0 + ch, x0:x0 + cw], sm, hue_deg[y0:y0 + ch, x0:x0 + cw], sat[y0:y0 + ch, x0:x0 + cw], hmin, hmax)
    return photo_mask


def _window_ground(rgb: np.ndarray, inside: np.ndarray, hue: np.ndarray, sat: np.ndarray, hmin: float, hmax: float) -> np.ndarray:
    """Fundo de janela que só encosta numa foto do atlas: áreas grandes de um violeta exatamente liso."""
    violet = inside & (hue >= hmin) & (hue <= hmax) & (sat >= 0.18)
    keys = (rgb[:, :, 0].astype(np.uint32) << 16) | (rgb[:, :, 1].astype(np.uint32) << 8) | rgb[:, :, 2]
    ground = np.zeros_like(inside)
    colors, counts = np.unique(keys[violet], return_counts=True)
    for color in colors[counts >= 2000]:
        same = violet & (keys == color)
        _count, _labels, stats = connected_components_4(same)
        if any(item[4] >= 2000 for item in stats[1:]):
            ground |= same
    return ground


# Arte da UI Violet que nenhum tema deve pintar: livro de missões, mapa da ilha e carimbo de concluído.
VIOLET_ART: dict[str, tuple[tuple[int, int, int, int], ...]] = {
    "uiobj09.dds": ((0, 24, 645, 444), (646, 0, 318, 125), (646, 150, 318, 286), (974, 31, 208, 271)),
    "uiobj11.dds": ((774, 29, 366, 224),),
}


def _manual_mask(shape: tuple[int, int], recipe: dict, atlas_key: str | None) -> np.ndarray | None:
    """O que o tema não pinta: `recipe['protected_masks'][atlas_key]` (retângulos [x, y, w, h]) e a arte da Violet."""
    if not atlas_key:
        return None
    raw_map = recipe.get("protected_masks")
    chosen = raw_map.get(atlas_key.lower()) if isinstance(raw_map, dict) else None
    fixed = () if recipe.get("base_type") in ("official_ornate", "neutral_preserve") else VIOLET_ART.get(atlas_key.lower(), ())
    rects = [*(chosen or ()), *fixed]
    if not rects:
        return None
    h, w = shape
    mask = np.zeros((h, w), dtype=bool)
    any_set = False
    for item in rects:
        if not isinstance(item, (list, tuple)) or len(item) != 4:
            continue
        try:
            rx, ry, rw, rh = int(round(item[0])), int(round(item[1])), int(round(item[2])), int(round(item[3]))
        except (TypeError, ValueError):
            continue
        if rw <= 0 or rh <= 0:
            continue
        x0, y0 = max(0, rx), max(0, ry)
        x1, y1 = min(w, rx + rw), min(h, ry + rh)
        if x1 > x0 and y1 > y0:
            mask[y0:y1, x0:x1] = True
            any_set = True
    return mask if any_set else None


def apply_theme_official_ornate(
    rgba: np.ndarray, theme: dict, *, extra_protected: np.ndarray | None = None,
) -> tuple[np.ndarray, dict[str, int]]:
    prof = theme.get("source_profile", DEFAULT_OFFICIAL_SOURCE_PROFILE)
    pal = theme["palette"]
    fx = theme.get("effects", {})

    rgb_u8 = rgba[:, :, :3]
    rgb = rgb_u8.astype(np.float32)
    alpha = rgba[:, :, 3]
    opaque = alpha >= int(prof.get("alpha_threshold", 16))

    hue_deg, sat, val = rgb_to_hsv_np(rgb_u8)
    L = rgb_to_oklab(rgb)[:, :, 0]

    w_hmin = float(prof.get("warm_hue_min", 12.0))
    w_hmax = float(prof.get("warm_hue_max", 72.0))
    in_warm = (hue_deg >= w_hmin) & (hue_deg <= w_hmax)
    s_max = np.where(in_warm, float(prof.get("warm_sat_max", 0.36)), float(prof.get("neutral_sat_max", 0.11)))
    s_fth = np.where(in_warm, float(prof.get("warm_sat_feather", 0.10)), float(prof.get("neutral_sat_feather", 0.05)))
    w_theme = np.where(opaque, np.clip((s_max + s_fth - sat) / s_fth, 0.0, 1.0), 0.0)
    w_theme[(sat <= 0.015) & (val >= 250.0)] = 0.0

    auto_bar_mask = _detect_multihue_horizontal_bars(opaque, hue_deg, sat, val)
    w_theme[auto_bar_mask] = 0.0
    if extra_protected is not None:
        w_theme[extra_protected] = 0.0

    if fx.get("protect_colorful_icons", True):
        hi_sat_thr = float(fx.get("icon_hi_sat_threshold", 0.48))
        dens_cut = float(fx.get("icon_density_cutoff", 0.22))
        icon_dens = _box_mean_2d((opaque & (sat >= hi_sat_thr)).astype(np.float32), size=9)
        w_theme *= np.clip((dens_cut - icon_dens) / max(0.05, dens_cut * 0.5), 0.0, 1.0)

    target_rgb = sample_gradient_oklab(pal["oklab_tone_curve"], L)
    out_rgb = rgb * (1.0 - w_theme[..., None]) + target_rgb * w_theme[..., None]

    out = rgba.copy()
    out[:, :, :3] = np.clip(np.round(out_rgb), 0, 255).astype(np.uint8)
    out[:, :, 3] = alpha
    return out, {
        "ornate_themed_px": int((w_theme >= 0.5).sum()),
        "feathered_px": int(((w_theme > 0.05) & (w_theme < 0.5)).sum()),
        "protected_bars": int(auto_bar_mask.sum()),
    }


def apply_theme_neutral_preserve(
    rgba: np.ndarray, theme: dict, *, extra_protected: np.ndarray | None = None,
) -> tuple[np.ndarray, dict[str, int]]:
    """Remapeia a luminância OKLab de UIs customizadas neutras/escuras preservando 100% da geometria."""
    prof = theme.get("source_profile", DEFAULT_NEUTRAL_PRESERVE_PROFILE)
    pal = theme["palette"]
    fx = theme.get("effects", {})

    rgb_u8 = rgba[:, :, :3]
    rgb = rgb_u8.astype(np.float32)
    alpha = rgba[:, :, 3]
    opaque = alpha >= int(prof.get("alpha_threshold", 16))

    hue_deg, sat, val = rgb_to_hsv_np(rgb_u8)
    L = rgb_to_oklab(rgb)[:, :, 0]

    s_max = float(prof.get("neutral_sat_max", 0.32))
    s_fth = float(prof.get("neutral_sat_feather", 0.10))
    w_theme = np.where(opaque, np.clip((s_max + s_fth - sat) / max(0.02, s_fth), 0.0, 1.0), 0.0)
    # Protege contornos pretos puros e glifos brancos puros.
    w_theme[val <= 14.0] = 0.0
    w_theme[(sat <= 0.02) & (val >= 248.0)] = 0.0

    # Protege barras multi-matiz e ícones coloridos.
    auto_bar_mask = _detect_multihue_horizontal_bars(opaque, hue_deg, sat, val)
    w_theme[auto_bar_mask] = 0.0
    if extra_protected is not None:
        w_theme[extra_protected] = 0.0
    if fx.get("protect_colorful_icons", True):
        hi_sat_thr = float(fx.get("icon_hi_sat_threshold", 0.48))
        dens_cut = float(fx.get("icon_density_cutoff", 0.20))
        icon_dens = _box_mean_2d((opaque & (sat >= hi_sat_thr)).astype(np.float32), size=9)
        w_theme *= np.clip((dens_cut - icon_dens) / max(0.05, dens_cut * 0.5), 0.0, 1.0)

    # Normaliza L com base nos pixels neutros do próprio atlas para aproveitar toda a curva
    # mesmo em UIs muito escuras (ex.: Harlem Dark onde L fica em ~0.19..0.42).
    sample_mask = opaque & (w_theme >= 0.5)
    if int(sample_mask.sum()) >= 32:
        l_vals = L[sample_mask]
        l_lo = float(np.percentile(l_vals, 2))
        l_hi = float(np.percentile(l_vals, 98))
        span = max(0.18, l_hi - l_lo)
        l_norm = np.clip((L - l_lo) / span, 0.0, 1.0)
    else:
        l_norm = np.clip(L, 0.0, 1.0)

    target_rgb = sample_gradient_oklab(pal["oklab_tone_curve"], l_norm)
    out_rgb = rgb * (1.0 - w_theme[..., None]) + target_rgb * w_theme[..., None]

    out = rgba.copy()
    out[:, :, :3] = np.clip(np.round(out_rgb), 0, 255).astype(np.uint8)
    out[:, :, 3] = alpha
    return out, {
        "neutral_themed_px": int((w_theme >= 0.5).sum()),
        "feathered_px": int(((w_theme > 0.05) & (w_theme < 0.5)).sum()),
        "protected_bars": int(auto_bar_mask.sum()),
    }


def _has_real_border(
    opaque: np.ndarray, is_outline: np.ndarray, rect: Rect, vertical: bool = False, min_cov: float = 0.45,
) -> bool:
    h, w = opaque.shape
    l, t, rw, rh = rect
    x0, y0 = max(0, l), max(0, t)
    x1, y1 = min(w, l + rw), min(h, t + rh)
    if x1 <= x0 + 2 or y1 <= y0 + 2:
        return False
    edge = is_outline | ~opaque
    if vertical:
        left_cov = float(edge[y0:y1, max(0, x0 - 1):min(w, x0 + 2)].any(axis=1).mean())
        right_cov = float(edge[y0:y1, max(0, x1 - 2):min(w, x1 + 1)].any(axis=1).mean())
        return left_cov >= min_cov and right_cov >= min_cov
    top_cov = float(edge[max(0, y0 - 1):min(h, y0 + 2), x0:x1].any(axis=0).mean())
    bot_cov = float(edge[max(0, y1 - 2):min(h, y1 + 1), x0:x1].any(axis=0).mean())
    return top_cov >= min_cov and bot_cov >= min_cov


def _is_valid_pill_button(
    opaque: np.ndarray, is_outline: np.ndarray, hue_deg: np.ndarray, sat: np.ndarray, val: np.ndarray,
    rect: Rect, hmin: float, hmax: float, require_shaded: bool = True,
) -> bool:
    h, w = opaque.shape
    l, t, rw, rh = rect
    if rw < 32 or rh < 12 or (rw / float(max(1, rh))) < 1.8:
        return False
    x0, y0, x1, y1 = max(0, l), max(0, t), min(w, l + rw), min(h, t + rh)
    if x1 <= x0 + 4 or y1 <= y0 + 4:
        return False
    sub_op = opaque[y0:y1, x0:x1]
    if float(sub_op.mean()) < 0.78 or not _has_real_border(opaque, is_outline, rect, vertical=False):
        return False
    interior = sub_op & ~is_outline[y0:y1, x0:x1]
    if int(interior.sum()) < 24:
        return False
    sub_h = hue_deg[y0:y1, x0:x1]
    sub_s = sat[y0:y1, x0:x1]
    sub_v = val[y0:y1, x0:x1]
    non_violet = interior & (sub_s >= 0.20) & ((sub_h < hmin - 15) | (sub_h > hmax + 15))
    if int(non_violet.sum()) > int(sub_op.sum() * 0.05):
        return False
    violet_check = interior & (sub_h >= hmin) & (sub_h <= hmax) & (sub_s >= 0.12)
    if int(violet_check.sum()) < max(12, int(sub_op.sum() * 0.20)):
        return False
    if require_shaded:
        if float(sub_v[interior].std()) < 3.0:
            return False
        row_stds = [float(sub_v[y][interior[y]].std()) for y in range(interior.shape[0]) if int(interior[y].sum()) >= 6]
        if not row_stds or float(np.mean(row_stds)) > 16.0:
            return False
    return True


def _apply_tactile_button_shading(
    sub_rgb: np.ndarray, sub_mask: np.ndarray, tactile_cfg: dict, state: str = "normal",
) -> None:
    ch, cw = sub_mask.shape
    if ch < 10 or cw < 4 or not np.any(sub_mask):
        return
    lip_px = 3 if ch >= 20 else 2
    max_d = lip_px + 1
    dist_top = np.full((ch, cw), max_d + 1, dtype=np.int16)
    dist_bot = np.full((ch, cw), max_d + 1, dtype=np.int16)

    prev_t = np.zeros((ch, cw), dtype=bool)
    prev_t[1:] = sub_mask[:-1]
    edge_t = sub_mask & ~prev_t
    dist_top[edge_t] = 0
    for d in range(1, max_d + 1):
        shifted = np.zeros((ch, cw), dtype=bool)
        shifted[d:] = edge_t[:-d]
        dist_top[sub_mask & shifted & (dist_top > d)] = d

    prev_b = np.zeros((ch, cw), dtype=bool)
    prev_b[:-1] = sub_mask[1:]
    edge_b = sub_mask & ~prev_b
    dist_bot[edge_b] = 0
    for d in range(1, max_d + 1):
        shifted = np.zeros((ch, cw), dtype=bool)
        shifted[:-d] = edge_b[d:]
        dist_bot[sub_mask & shifted & (dist_bot > d)] = d

    top_hi = tactile_cfg["highlight_rgb"]
    bot_lip = tactile_cfg["lip_rgb"]
    hi_s = float(tactile_cfg.get("highlight_strength", 0.45))
    lip_s = float(tactile_cfg.get("lip_strength", 0.85))

    if state == "down":
        m0 = sub_mask & (dist_top == 0)
        m1 = sub_mask & (dist_top == 1)
        sub_rgb[m0] = sub_rgb[m0] * 0.40 + bot_lip * 0.60
        sub_rgb[m1] = sub_rgb[m1] * 0.72 + bot_lip * 0.28
        return

    h_s = min(0.85, hi_s + 0.10) if state == "hover" else hi_s
    t0 = sub_mask & (dist_top == 0)
    t1 = sub_mask & (dist_top == 1)
    sub_rgb[t0] = sub_rgb[t0] * (1.0 - h_s) + top_hi * h_s
    sub_rgb[t1] = sub_rgb[t1] * (1.0 - h_s * 0.40) + top_hi * (h_s * 0.40)

    b0 = sub_mask & (dist_bot == 0)
    b_rest = sub_mask & (dist_bot >= 1) & (dist_bot < lip_px)
    sub_rgb[b0] = sub_rgb[b0] * (1.0 - lip_s) + bot_lip * lip_s
    sub_rgb[b_rest] = sub_rgb[b_rest] * (1.0 - lip_s * 0.92) + bot_lip * (lip_s * 0.92)
    if ch >= 14:
        rim = sub_mask & (dist_bot == lip_px)
        sub_rgb[rim] = sub_rgb[rim] * 0.86 + top_hi * 0.14


def _paint_button_rect(
    out_rgb: np.ndarray, opaque: np.ndarray, hue_deg: np.ndarray, sat: np.ndarray, val: np.ndarray,
    rect: Rect, stops: list, is_outline: np.ndarray, hmin: float, hmax: float,
    tactile_cfg: dict | None = None, state: str = "normal",
) -> int:
    if not _is_valid_pill_button(opaque, is_outline, hue_deg, sat, val, rect, hmin, hmax, require_shaded=True):
        return 0
    h, w = opaque.shape
    l, t, rw, rh = rect
    x0, y0, x1, y1 = max(0, l), max(0, t), min(w, l + rw), min(h, t + rh)
    sub_op = opaque[y0:y1, x0:x1]
    sub_out = is_outline[y0:y1, x0:x1]
    sub_h = hue_deg[y0:y1, x0:x1]
    sub_s = sat[y0:y1, x0:x1]
    cand = sub_op & ~sub_out & (
        ((sub_h >= hmin - 15) & (sub_h <= hmax + 15) & (sub_s >= 0.03))
        | (sub_s <= 0.16)
    )
    if int(cand.sum()) < 20:
        return 0
    ys = np.linspace(1.0, 0.0, y1 - y0, dtype=np.float32)[:, None]
    out_rgb[y0:y1, x0:x1][cand] = sample_gradient_oklab(stops, np.broadcast_to(ys, (y1 - y0, x1 - x0)))[cand]
    if tactile_cfg is not None:
        _apply_tactile_button_shading(out_rgb[y0:y1, x0:x1], cand, tactile_cfg, state=state)
    return int(cand.sum())


# Barras coloridas e fotos das últimas texturas: não dependem das cores do tema.
_KEPT_MASKS: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}


def apply_theme(
    rgba: np.ndarray,
    theme: dict,
    semantics: DdsUvSemantics | None = None,
    *,
    extra_protected: np.ndarray | None = None,
) -> tuple[np.ndarray, dict[str, int]]:
    rgba = plain_name_columns(rgba)
    prof = theme.get("source_profile", DEFAULT_MODERN_SOURCE_PROFILE)
    pal = theme["palette"]
    fx = theme.get("effects", {})
    is_light = theme.get("mode", "dark") == "light"

    h, w, _ = rgba.shape
    out = rgba.copy()
    rgb = rgba[:, :, :3].astype(np.float32)
    alpha = rgba[:, :, 3]
    hue_deg, sat, val = rgb_to_hsv_np(rgba[:, :, :3])
    opaque = alpha >= int(prof.get("alpha_threshold", 16))

    hmin = float(prof.get("violet_hue_min_deg", 225))
    hmax = float(prof.get("violet_hue_max_deg", 315))
    smin = float(prof.get("min_saturation", 0.34))

    cmax = np.max(rgb, axis=-1)
    cmin = np.min(rgb, axis=-1)
    is_outline = opaque & (cmax <= 18) & ((cmax - cmin) <= 5)

    xml_prog_mask = np.zeros((h, w), dtype=bool)
    if semantics is not None:
        for l, t, rw, rh in semantics.progress_rects:
            x0, y0, x1, y1 = max(0, l), max(0, t), min(w, l + rw), min(h, t + rh)
            if x1 <= x0 or y1 <= y0:
                continue
            sub_op = opaque[y0:y1, x0:x1]
            if not np.any(sub_op):
                continue
            sub_v = val[y0:y1, x0:x1][sub_op]
            sub_h = hue_deg[y0:y1, x0:x1][sub_op]
            sub_s = sat[y0:y1, x0:x1][sub_op]
            sub_int = sub_op & ~is_outline[y0:y1, x0:x1]
            if np.any(sub_int):
                int_h = hue_deg[y0:y1, x0:x1][sub_int]
                int_s = sat[y0:y1, x0:x1][sub_int]
                if float(((int_h >= 245.0) & (int_h <= hmax) & (int_s >= smin)).mean()) >= 0.90:
                    continue
            if float(((sub_h >= hmin) & (sub_h <= hmax) & (sub_s >= smin)).mean()) >= 0.90 and float(sub_v.std()) < 3.0:
                continue
            xml_prog_mask[y0:y1, x0:x1] = True
        for bl, bt, brw, brh in (semantics.disable_rects | semantics.focus_rects | semantics.down_rects):
            bx0, by0, bx1, by1 = max(0, bl), max(0, bt), min(w, bl + brw), min(h, bt + brh)
            if bx1 > bx0 and by1 > by0:
                xml_prog_mask[by0:by1, bx0:bx1] = False

    photos = bool(fx.get("protect_photo_regions", True))
    seen = hashlib.blake2b(np.ascontiguousarray(rgba), digest_size=16).digest(), (h, w), photos, hmin, hmax, int(prof.get("alpha_threshold", 16))
    masks = _KEPT_MASKS.get(seen)
    if masks is None:
        masks = (
            _detect_multihue_horizontal_bars(opaque, hue_deg, sat, val),
            _detect_photo_regions(opaque, is_outline, rgba[:, :, :3], hue_deg, sat, val, hmin, hmax) if photos else np.zeros((h, w), dtype=bool),
        )
        _KEPT_MASKS[seen] = masks
        for old in list(_KEPT_MASKS)[:-8]:
            _KEPT_MASKS.pop(old, None)
    auto_bar_mask, photo_mask = masks
    protected_bar_mask = xml_prog_mask | auto_bar_mask | photo_mask
    if extra_protected is not None:
        protected_bar_mask = protected_bar_mask | extra_protected
    is_violet = opaque & ~protected_bar_mask & (hue_deg >= hmin) & (hue_deg <= hmax) & (sat >= smin)

    v_up = np.zeros_like(val)
    v_dn = np.zeros_like(val)
    m_up = np.zeros_like(is_violet)
    m_dn = np.zeros_like(is_violet)
    v_up[1:] = val[:-1]
    v_dn[:-1] = val[1:]
    m_up[1:] = is_violet[:-1]
    m_dn[:-1] = is_violet[1:]
    grad_seed = is_violet & (
        (m_up & (np.abs(val - v_up) >= 1.0) & (np.abs(val - v_up) <= 24.0))
        | (m_dn & (np.abs(val - v_dn) >= 1.0) & (np.abs(val - v_dn) <= 24.0))
    )
    g_s_up = np.zeros_like(grad_seed)
    g_s_dn = np.zeros_like(grad_seed)
    g_s_up[1:] = grad_seed[:-1]
    g_s_dn[:-1] = grad_seed[1:]
    grad_seed |= is_violet & g_s_up & g_s_dn

    grad_mask = np.zeros((h, w), dtype=bool)
    n_g, labels_g, stats_g = connected_components_4(grad_seed)
    min_area = int(prof.get("gradient_min_area", 80))
    min_h = int(prof.get("gradient_min_height", 6))
    min_span = float(prof.get("gradient_min_v_span", 22))
    for cid in range(1, n_g + 1):
        x0, y0, cw, ch, area = stats_g[cid]
        if area < min_area or ch < min_h or cw < 12:
            continue
        sub_mask = labels_g[y0:y0 + ch, x0:x0 + cw] == cid
        sub_v = val[y0:y0 + ch, x0:x0 + cw]
        sub_s = sat[y0:y0 + ch, x0:x0 + cw]
        if float(sub_v[sub_mask].max() - sub_v[sub_mask].min()) < min_span:
            continue
        if _is_1d_vertical_gradient(sub_mask, sub_v, sub_s, area, cw, ch, prof):
            grad_mask[y0:y0 + ch, x0:x0 + cw] |= sub_mask

    for _ in range(2):
        g_dn = np.zeros_like(grad_mask)
        g_up = np.zeros_like(grad_mask)
        o_up = np.zeros_like(is_outline)
        o_dn = np.zeros_like(is_outline)
        g_dn[:-1] = grad_mask[1:]
        g_up[1:] = grad_mask[:-1]
        o_up[1:] = is_outline[:-1]
        o_dn[:-1] = is_outline[1:]
        cap_top = is_violet & ~grad_mask & g_dn & (o_up | g_up)
        cap_bot = is_violet & ~grad_mask & g_up & (o_dn | g_dn)
        if not (np.any(cap_top) or np.any(cap_bot)):
            break
        grad_mask |= cap_top | cap_bot

    can_bridge = is_violet & ~is_outline
    g_left_near = grad_mask.copy()
    g_right_near = grad_mask.copy()
    for _ in range(5):
        step_l = np.zeros_like(g_left_near)
        step_l[:, 1:] = g_left_near[:, :-1]
        g_left_near |= can_bridge & step_l
        step_r = np.zeros_like(g_right_near)
        step_r[:, :-1] = g_right_near[:, 1:]
        g_right_near |= can_bridge & step_r
    grad_mask |= can_bridge & ~grad_mask & g_left_near & g_right_near

    sheen_cand = opaque & ~is_outline & ~protected_bar_mask & (
        ((hue_deg >= hmin - 15) & (hue_deg <= hmax + 15) & (sat >= 0.04))
        | ((sat < 0.04) & (val >= 195))
    )
    for _ in range(12):
        g_dn = np.zeros_like(grad_mask)
        g_up = np.zeros_like(grad_mask)
        v_dn = np.zeros_like(val)
        v_up = np.zeros_like(val)
        g_dn[:-1] = grad_mask[1:]
        g_up[1:] = grad_mask[:-1]
        v_dn[:-1] = val[1:]
        v_up[1:] = val[:-1]
        take_up = sheen_cand & ~grad_mask & g_dn & (np.abs(val - v_dn) <= 30.0)
        take_dn = sheen_cand & ~grad_mask & g_up & (np.abs(val - v_up) <= 30.0)
        if not (np.any(take_up) or np.any(take_dn)):
            break
        grad_mask |= take_up | take_dn

    non_grad = is_violet & ~grad_mask
    trim_mask = non_grad & (sat <= float(prof.get("trim_max_sat", 0.46))) & (val >= float(prof.get("trim_min_v", 145)))
    rec_mask = non_grad & ~trim_mask & (sat >= float(prof.get("recessed_min_sat", 0.90)))
    sec_mask = non_grad & ~trim_mask & ~rec_mask & (val <= float(prof.get("secondary_max_v", 118)))
    elev_mask = non_grad & ~trim_mask & ~rec_mask & (val >= float(prof.get("elevated_min_v", 165)))
    main_mask = non_grad & ~trim_mask & ~rec_mask & ~sec_mask & ~elev_mask

    sb_track_mask = np.zeros((h, w), dtype=bool)
    n_rec, l_rec, s_rec = connected_components_4(rec_mask)
    for cid in range(1, n_rec + 1):
        x0, y0, cw, ch, area = s_rec[cid]
        if (
            ch >= int(prof.get("scrollbar_min_height", 40))
            and cw <= int(prof.get("scrollbar_max_width", 28))
            and (ch / max(1, cw)) >= float(prof.get("scrollbar_min_aspect", 4.0))
            and area / max(1, cw * ch) >= 0.75
        ):
            sb_track_mask[y0:y0 + ch, x0:x0 + cw] |= l_rec[y0:y0 + ch, x0:x0 + cw] == cid
    rec_mask &= ~sb_track_mask

    nf_mask = np.zeros((h, w), dtype=bool)
    if fx.get("remap_neutral_frame", True) and "neutral_frame" in pal:
        nf_val = int(prof.get("neutral_frame_rgb", 192))
        nf_tol = int(prof.get("neutral_frame_tol", 4))
        is_nf_cand = (
            opaque & ~is_violet & ~protected_bar_mask
            & (np.abs(rgb[:, :, 0] - rgb[:, :, 1]) <= 2)
            & (np.abs(rgb[:, :, 1] - rgb[:, :, 2]) <= 2)
            & (np.abs(rgb[:, :, 0] - nf_val) <= nf_tol)
        )
        n_nf, l_nf, s_nf = connected_components_4(is_nf_cand)
        for cid in range(1, n_nf + 1):
            x0, y0, cw, ch, area = s_nf[cid]
            if area >= int(prof.get("neutral_frame_min_area", 200)):
                nf_mask[y0:y0 + ch, x0:x0 + cw] |= l_nf[y0:y0 + ch, x0:x0 + cw] == cid

    out_rgb = rgb.copy()
    var_s = float(fx.get("surface_variation_strength", 0.30))

    def _fill(mask: np.ndarray, hex_col: str, scale: float) -> None:
        if np.any(mask):
            base = hex_to_rgb(hex_col)
            ref_v = float(np.median(val[mask]))
            dv = (val[mask] - ref_v) / 255.0 * scale * var_s
            out_rgb[mask] = np.clip(base[None, :] + dv[:, None], 0.0, 255.0)

    _fill(trim_mask, pal["outer_trim"], 75.0)
    _fill(elev_mask, pal.get("elevated_surface", pal["main_surface"]), 70.0)
    _fill(main_mask, pal["main_surface"], 70.0)
    _fill(sec_mask, pal["secondary_surface"], 65.0)
    if np.any(rec_mask):
        out_rgb[rec_mask] = hex_to_rgb(pal["recessed_slot"])
    if np.any(nf_mask):
        out_rgb[nf_mask] = hex_to_rgb(pal["neutral_frame"])

    if np.any(sb_track_mask):
        out_rgb[sb_track_mask] = hex_to_rgb(pal.get("scrollbar_track", pal["recessed_slot"]))
        sb_left = np.zeros_like(sb_track_mask)
        sb_left[:, 1:] = sb_track_mask[:, 1:] & ~sb_track_mask[:, :-1]
        out_rgb[sb_left] = hex_to_rgb(pal.get("scrollbar_track_edge", pal["bevel_shadow"]))

    tactile_cfg: dict | None = None
    if fx.get("tactile_3d", False):
        tactile_cfg = {
            "highlight_rgb": hex_to_rgb(pal.get("tactile_button_highlight", pal["bevel_highlight"])),
            "lip_rgb": hex_to_rgb(pal.get("tactile_button_lip", pal.get("outline_tint", "#20140C"))),
            "highlight_strength": float(fx.get("tactile_highlight_strength", 0.42)),
            "lip_strength": float(fx.get("tactile_lip_strength", 0.85)),
        }

    if np.any(grad_mask):
        g_norm = np.zeros((h, w), dtype=np.float32)
        n_gc, l_gc, s_gc = connected_components_4(grad_mask)
        for cid in range(1, n_gc + 1):
            x0, y0, cw, ch, _ = s_gc[cid]
            sub_m = l_gc[y0:y0 + ch, x0:x0 + cw] == cid
            sub_v = val[y0:y0 + ch, x0:x0 + cw][sub_m]
            lo, hi = float(np.percentile(sub_v, 2)), float(np.percentile(sub_v, 98))
            g_norm[y0:y0 + ch, x0:x0 + cw][sub_m] = np.power(np.clip((sub_v - lo) / max(25.0, hi - lo), 0.0, 1.0), 0.92)
        out_rgb[grad_mask] = sample_gradient_oklab(pal["gradient_stops"], g_norm[grad_mask])
        if tactile_cfg is not None:
            for cid in range(1, n_gc + 1):
                x0, y0, cw, ch, _ = s_gc[cid]
                sub_m = l_gc[y0:y0 + ch, x0:x0 + cw] == cid
                _apply_tactile_button_shading(out_rgb[y0:y0 + ch, x0:x0 + cw], sub_m, tactile_cfg, state="normal")

    xml_themed_mask = np.zeros((h, w), dtype=bool)
    focus_px = down_px = disable_px = thumb_px = 0
    if semantics is not None:
        hover_stops = pal.get("hover_gradient_stops", pal["gradient_stops"])
        down_stops = pal.get("down_gradient_stops", pal["gradient_stops"])
        for rect in semantics.focus_rects:
            px = _paint_button_rect(
                out_rgb, opaque, hue_deg, sat, val, rect, hover_stops, is_outline, hmin, hmax,
                tactile_cfg=tactile_cfg, state="hover",
            )
            if px:
                focus_px += px
                l, t, rw, rh = rect
                xml_themed_mask[max(0, t):min(h, t + rh), max(0, l):min(w, l + rw)] = True
        for rect in semantics.down_rects:
            px = _paint_button_rect(
                out_rgb, opaque, hue_deg, sat, val, rect, down_stops, is_outline, hmin, hmax,
                tactile_cfg=tactile_cfg, state="down",
            )
            if px:
                down_px += px
                l, t, rw, rh = rect
                xml_themed_mask[max(0, t):min(h, t + rh), max(0, l):min(w, l + rw)] = True
        if "disabled_button" in pal:
            dis_col = hex_to_rgb(pal["disabled_button"])
            for rect in semantics.disable_rects - semantics.focus_rects - semantics.down_rects - semantics.nor_rects:
                l, t, rw, rh = rect
                x0, y0, x1, y1 = max(0, l), max(0, t), min(w, l + rw), min(h, t + rh)
                if _is_valid_pill_button(opaque, is_outline, hue_deg, sat, val, rect, hmin, hmax, require_shaded=False):
                    sub_m = opaque[y0:y1, x0:x1] & ~is_outline[y0:y1, x0:x1] & (
                        (hue_deg[y0:y1, x0:x1] >= hmin) & (hue_deg[y0:y1, x0:x1] <= hmax) & (sat[y0:y1, x0:x1] >= 0.08)
                    )
                    if int(sub_m.sum()) >= 16:
                        out_rgb[y0:y1, x0:x1][sub_m] = dis_col
                        disable_px += int(sub_m.sum())
                        xml_themed_mask[y0:y1, x0:x1] |= sub_m
                elif rw >= 32 and rh >= 12 and (rw / max(1, rh)) >= 1.8:
                    interior = opaque[y0:y1, x0:x1] & ~is_outline[y0:y1, x0:x1]
                    int_n = int(interior.sum())
                    if int_n >= 24:
                        sh = hue_deg[y0:y1, x0:x1]
                        ss = sat[y0:y1, x0:x1]
                        is_red = interior & (ss >= 0.65) & ((sh <= 18.0) | (sh >= 342.0))
                        other = interior & (ss >= 0.20) & ~is_red & ~((sh >= hmin) & (sh <= hmax))
                        if (is_red.sum() / int_n) >= 0.50 and (other.sum() / int_n) <= 0.05:
                            out_rgb[y0:y1, x0:x1][is_red] = dis_col
                            disable_px += int(is_red.sum())
                            xml_themed_mask[y0:y1, x0:x1] |= is_red

        th_fill = hex_to_rgb(pal.get("scrollbar_thumb", pal.get("scrollbar_fill", pal["gradient_stops"][-2][1])))
        for rect in semantics.thumb_rects:
            l, t, rw, rh = rect
            x0, y0, x1, y1 = max(0, l), max(0, t), min(w, l + rw), min(h, t + rh)
            if x1 <= x0 or y1 <= y0:
                continue
            if not (_has_real_border(opaque, is_outline, rect, vertical=True) or _has_real_border(opaque, is_outline, rect, vertical=False)):
                continue
            sub_m = opaque[y0:y1, x0:x1] & ~is_outline[y0:y1, x0:x1] & (
                (hue_deg[y0:y1, x0:x1] >= hmin) & (hue_deg[y0:y1, x0:x1] <= hmax) & (sat[y0:y1, x0:x1] >= 0.25)
            )
            if int(sub_m.sum()) == 0 or (float(val[y0:y1, x0:x1][sub_m].std()) < 2.0 and rw > 18):
                continue
            out_rgb[y0:y1, x0:x1][sub_m] = th_fill
            thumb_px += int(sub_m.sum())

        if is_light:
            cb_ink = hex_to_rgb(pal.get("scrollbar_thumb", pal["gradient_stops"][-2][1]))
            for l, t, rw, rh in semantics.down_rects:
                if not (10 <= rw <= 16 and 10 <= rh <= 16):
                    continue
                x0, y0, x1, y1 = max(0, l), max(0, t), min(w, l + rw), min(h, t + rh)
                if x1 <= x0 or y1 <= y0:
                    continue
                sub_op = opaque[y0:y1, x0:x1]
                area = float((x1 - x0) * (y1 - y0))
                sub_h = hue_deg[y0:y1, x0:x1]
                sub_s = sat[y0:y1, x0:x1]
                sub_v = val[y0:y1, x0:x1]
                white_m = sub_op & (sub_s <= 0.08) & (sub_v >= 200.0)
                violet_m = sub_op & (sub_h >= hmin) & (sub_h <= hmax) & (sub_s >= smin)
                if (float(white_m.sum()) / area) >= 0.15 and (float(violet_m.sum()) / area) >= 0.25:
                    out_rgb[y0:y1, x0:x1][white_m] = cb_ink
                    xml_themed_mask[y0:y1, x0:x1] |= white_m

    themed_all = is_violet | nf_mask | xml_themed_mask
    if fx.get("neumorphic_bevel", True):
        b_hi = hex_to_rgb(pal["bevel_highlight"])
        b_sh = hex_to_rgb(pal["bevel_shadow"])
        hi_a = float(fx.get("bevel_highlight_strength", 0.70))
        sh_a = float(fx.get("bevel_shadow_strength", 0.80))

        surf_mask = (main_mask | sec_mask | elev_mask | trim_mask | nf_mask) & ~xml_themed_mask & ~grad_mask
        rec_bevel = rec_mask & ~xml_themed_mask & ~grad_mask
        bb = np.zeros_like(is_outline)
        br = np.zeros_like(is_outline)
        ba = np.zeros_like(is_outline)
        bl = np.zeros_like(is_outline)
        bb[1:] = is_outline[:-1]
        br[:, 1:] = is_outline[:, :-1]
        ba[:-1] = is_outline[1:]
        bl[:, :-1] = is_outline[:, 1:]

        surf_hi = surf_mask & (bb | br)
        surf_sh = surf_mask & (ba | bl) & ~surf_hi
        out_rgb[surf_hi] = out_rgb[surf_hi] * (1.0 - hi_a) + b_hi * hi_a
        out_rgb[surf_sh] = out_rgb[surf_sh] * (1.0 - sh_a * 0.6) + b_sh * (sh_a * 0.6)

        rec_sh = rec_bevel & (bb | br)
        rec_hi = rec_bevel & (ba | bl) & ~rec_sh
        out_rgb[rec_sh] = out_rgb[rec_sh] * (1.0 - sh_a) + b_sh * sh_a
        out_rgb[rec_hi] = out_rgb[rec_hi] * (1.0 - hi_a * 0.75) + b_hi * (hi_a * 0.75)

        if fx.get("tactile_3d", False):
            b2b = np.zeros_like(is_outline)
            b2r = np.zeros_like(is_outline)
            b2a = np.zeros_like(is_outline)
            b2l = np.zeros_like(is_outline)
            b2b[2:] = is_outline[:-2]
            b2r[:, 2:] = is_outline[:, :-2]
            b2a[:-2] = is_outline[2:]
            b2l[:, :-2] = is_outline[:, 2:]

            s_hi2 = surf_mask & (b2b | b2r) & ~surf_hi & ~surf_sh
            s_sh2 = surf_mask & (b2a | b2l) & ~surf_hi & ~surf_sh & ~s_hi2
            out_rgb[s_hi2] = out_rgb[s_hi2] * (1.0 - hi_a * 0.45) + b_hi * (hi_a * 0.45)
            out_rgb[s_sh2] = out_rgb[s_sh2] * (1.0 - sh_a * 0.28) + b_sh * (sh_a * 0.28)

            r_sh2 = rec_bevel & (b2b | b2r) & ~rec_sh & ~rec_hi
            r_hi2 = rec_bevel & (b2a | b2l) & ~rec_sh & ~rec_hi & ~r_sh2
            out_rgb[r_sh2] = out_rgb[r_sh2] * (1.0 - sh_a * 0.48) + b_sh * (sh_a * 0.48)
            out_rgb[r_hi2] = out_rgb[r_hi2] * (1.0 - hi_a * 0.34) + b_hi * (hi_a * 0.34)

    if pal.get("recolor_black_outline", is_light):
        o_tint = hex_to_rgb(pal.get("outline_tint", "#404048"))
        adj = np.zeros_like(themed_all)
        adj[1:] |= themed_all[:-1]
        adj[:-1] |= themed_all[1:]
        adj[:, 1:] |= themed_all[:, :-1]
        adj[:, :-1] |= themed_all[:, 1:]
        out_rgb[is_outline & adj] = o_tint

    out[:, :, :3] = np.clip(np.round(out_rgb), 0, 255).astype(np.uint8)
    out[:, :, 3] = alpha
    return out, {
        "violet_total": int(is_violet.sum()),
        "gradient_bars": int(grad_mask.sum()),
        "protected_bars": int(protected_bar_mask.sum()),
        "hover_px": focus_px,
        "down_px": down_px,
        "disable_px": disable_px,
        "thumb_px": thumb_px,
        "scrollbar_track": int(sb_track_mask.sum()),
        "neutral_frame": int(nf_mask.sum()),
    }


# ---------------------------------------------------------------------------
# Derivação automática de paleta a partir dos controles simples
# ---------------------------------------------------------------------------

def _make_bar_stops(mid_hex: str) -> list:
    return [
        [0.0, _oklab_shift(mid_hex, -0.22, 0.92)],
        [0.55, mid_hex],
        [1.0, _oklab_shift(mid_hex, +0.16, 0.88)],
    ]


if TYPE_CHECKING:
    from .theme_family import FamilyStyler

FILL_DIRECTIONS = ("diagonal", "horizontal", "vertical")


def fill_setting(raw: object) -> dict | None:
    """Degradê pedido na tela, já conferido; None para cor lisa."""
    if not isinstance(raw, dict) or not isinstance(raw.get("stops"), list) or not 2 <= len(raw["stops"]) <= 5:
        return None
    stops = [_normalize_hex(color, "") for color in raw["stops"]]
    if not all(stops):
        return None
    return {"stops": stops, "direction": raw.get("direction") if raw.get("direction") in FILL_DIRECTIONS else FILL_DIRECTIONS[0]}


def derive_theme_from_simple(simple: dict) -> dict:
    """Gera uma receita completa de tema a partir de poucos controles visuais."""
    recipe = _derive_palette(simple)
    if recipe["base_type"] == "official_ornate":
        return recipe
    if recipe["base_type"] == "neutral_preserve":  # UI da família da Violet usa a paleta moderna
        recipe["family"] = _derive_palette({**simple, "base": "modern"})
    outline = _normalize_hex(simple.get("outline"), "") if simple.get("outline") else ""
    if outline:
        for part in (recipe, recipe.get("family")):
            if part is not None and "main_surface" in part["palette"]:
                part["palette"].update(outline_tint=outline, recolor_black_outline=True)
    fill = fill_setting(simple.get("fill"))
    if fill is not None:
        recipe["fill"] = fill
    fonts = recipe["xml_font_sync"]
    backgrounds = fill["stops"] if fill is not None else [recipe["palette"].get("main_surface") or simple.get("surface") or "#000000"]
    if fonts.get("strategy") == "light_ink" and any(_white_fades(color) for color in backgrounds):
        recipe["xml_font_sync"] = {**fonts, "strategy": "outline_white", "ink_names": False}
    weave = pattern.setting(simple.get("pattern"))
    if weave is not None:
        recipe["pattern"] = weave
    return recipe


def _derive_palette(simple: dict) -> dict:
    name = str(simple.get("name") or "Tema personalizado").strip()
    raw_base = simple.get("base")
    base = raw_base if raw_base in ("official", "current") else "modern"
    mode = "light" if simple.get("mode") == "light" else "dark"
    is_light = mode == "light"
    finish = str(simple.get("finish") or "neumorphic")
    if finish not in ("flat", "neumorphic", "tactile_3d"):
        finish = "neumorphic"

    default_surface = "#F5F7FA" if is_light else "#181B22"
    default_accent = "#1487CE" if is_light else "#7C3AED"
    surface = _normalize_hex(simple.get("surface"), default_surface)
    accent = _normalize_hex(simple.get("accent"), default_accent)
    custom_trim = simple.get("trim")
    trim = _normalize_hex(custom_trim, "") if custom_trim else ""

    hp_mode = str(simple.get("hp_mode") or "default")
    if hp_mode == "custom":
        hp_mid = _normalize_hex(simple.get("hp_color"), "#D92E47")
        mp_mid = _normalize_hex(simple.get("mp_color"), "#1B68DB")
        hp_stops = _make_bar_stops(hp_mid)
        mp_stops = _make_bar_stops(mp_mid)
    elif hp_mode == "harmonize":
        hp_stops = _make_bar_stops(_oklab_mix("#D92E47", accent, 0.25))
        mp_stops = _make_bar_stops(_oklab_mix("#1B68DB", accent, 0.30))
    else:
        hp_stops = _make_bar_stops("#D92E47")
        mp_stops = _make_bar_stops("#1B68DB")

    xml_sync_enabled = bool(simple.get("xml_font_sync", True))
    bevel_hi_strength = float(simple.get("bevel_highlight_strength", 0.70 if is_light else 0.58))
    bevel_sh_strength = float(simple.get("bevel_shadow_strength", 0.56 if is_light else 0.72))
    var_strength = float(simple.get("surface_variation_strength", 0.25 if is_light else 0.30))
    tactile_hi = float(simple.get("tactile_highlight_strength", 0.42))
    tactile_lip = float(simple.get("tactile_lip_strength", 0.85))
    brightness = float(np.clip(simple.get("brightness", 0.0), -0.25, 0.25))
    raw_masks = simple.get("protected_masks")
    protected_masks = raw_masks if isinstance(raw_masks, dict) and raw_masks else None

    if base == "official":
        if is_light:
            tone_curve = [
                [0.00, _oklab_shift(_oklab_mix("#1F2329", accent, 0.14), brightness)],
                [0.24, _oklab_shift(surface, -0.22 + brightness, 1.0)],
                [0.45, _oklab_shift(surface, -0.10 + brightness, 1.0)],
                [0.64, _oklab_shift(surface, -0.02 + brightness, 1.0)],
                [0.78, _oklab_shift(trim or _oklab_mix(surface, accent, 0.32), brightness)],
                [0.90, _oklab_shift(accent, +0.10 + brightness, 0.90)],
                [1.00, _oklab_shift(surface, +0.08 + brightness, 0.5)],
            ]
            xml_cfg = {
                "enabled": xml_sync_enabled,
                "strategy": "outline_white",
                "light_bg_ink_hex": _oklab_mix("#1C1D22", accent, 0.18),
                "skip_top_max": 24,
            }
        else:
            gold_or_accent = trim or accent
            tone_curve = [
                [0.00, _oklab_shift(surface, -0.12 + brightness, 0.9)],
                [0.22, _oklab_shift(surface, -0.06 + brightness, 0.95)],
                [0.38, _oklab_shift(surface, -0.02 + brightness, 1.0)],
                [0.52, _oklab_shift(surface, brightness, 1.0)],
                [0.62, _oklab_shift(surface, +0.04 + brightness, 1.0)],
                [0.70, _oklab_shift(_oklab_mix(surface, gold_or_accent, 0.18), brightness)],
                [0.78, _oklab_shift(gold_or_accent, -0.18 + brightness, 0.9)],
                [0.86, _oklab_shift(gold_or_accent, brightness, 1.0)],
                [0.93, _oklab_shift(gold_or_accent, +0.12 + brightness, 0.85)],
                [0.985, _oklab_shift(gold_or_accent, +0.24 + brightness, 0.55)],
                [1.00, _oklab_shift(gold_or_accent, +0.30 + brightness, 0.30)],
            ]
            xml_cfg = {
                "enabled": xml_sync_enabled,
                "strategy": "light_ink",
                "dark_bg_ink_hex": _oklab_shift(gold_or_accent, +0.28, 0.25),
                "max_luma": 0.35,
            }
        result_official = {
            "name": name,
            "base_type": "official_ornate",
            "mode": mode,
            "source_profile": dict(DEFAULT_OFFICIAL_SOURCE_PROFILE),
            "palette": {
                "oklab_tone_curve": tone_curve,
                "hp_gradient_stops": hp_stops,
                "mp_gradient_stops": mp_stops,
            },
            "effects": {
                "protect_colorful_icons": True,
                "icon_hi_sat_threshold": 0.48,
                "icon_density_cutoff": 0.22,
            },
            "xml_font_sync": xml_cfg,
        }
        if protected_masks:
            result_official["protected_masks"] = protected_masks
        return result_official

    if base == "current":
        if is_light:
            border_col = trim or _oklab_mix(surface, accent, 0.28)
            tone_curve = [
                [0.00, _oklab_shift(surface, -0.20 + brightness, 1.05)],
                [0.22, _oklab_shift(surface, -0.10 + brightness, 1.02)],
                [0.48, _oklab_shift(surface, -0.02 + brightness, 1.00)],
                [0.72, _oklab_shift(surface, brightness, 1.00)],
                [0.86, _oklab_shift(border_col, brightness, 1.00)],
                [0.95, _oklab_shift(accent, +0.06 + brightness, 0.90)],
                [1.00, _oklab_shift(accent, +0.18 + brightness, 0.80)],
            ]
            xml_cfg = {
                "enabled": xml_sync_enabled,
                "strategy": "outline_white",
                "light_bg_ink_hex": _oklab_mix("#1C1D22", accent, 0.20),
                "skip_top_max": 24,
            }
        else:
            # Piso escuro levantado para manter legibilidade dos slots e linhas zebradas (ex.: Harlem Dark).
            tone_curve = [
                [0.00, _oklab_shift(surface, -0.045 + brightness, 0.95)],
                [0.25, _oklab_shift(surface, +0.00 + brightness, 1.00)],
                [0.55, _oklab_shift(surface, +0.055 + brightness, 1.02)],
                [0.76, _oklab_shift(_oklab_mix(surface, accent, 0.35), +0.03 + brightness, 1.00)],
                [0.90, _oklab_shift(trim or accent, +0.04 + brightness, 0.95)],
                [1.00, _oklab_shift(accent, +0.16 + brightness, 0.85)],
            ]
            xml_cfg = {
                "enabled": False,
                "strategy": "light_ink",
                "dark_bg_ink_hex": "#F0E8D5",
                "max_luma": 0.35,
            }
        result_current = {
            "name": name,
            "base_type": "neutral_preserve",
            "mode": mode,
            "source_profile": dict(DEFAULT_NEUTRAL_PRESERVE_PROFILE),
            "palette": {
                "oklab_tone_curve": tone_curve,
                "hp_gradient_stops": hp_stops,
                "mp_gradient_stops": mp_stops,
            },
            "effects": {
                "protect_colorful_icons": True,
                "icon_hi_sat_threshold": 0.48,
                "icon_density_cutoff": 0.20,
            },
            "xml_font_sync": xml_cfg,
        }
        if protected_masks:
            result_current["protected_masks"] = protected_masks
        return result_current

    # Base moderna (ui_violet)
    if is_light:
        outer_trim = trim or _oklab_mix(surface, accent, 0.18)
        elevated = "#FFFFFF" if rgb_to_oklab(hex_to_rgb(surface))[0] > 0.85 else _oklab_shift(surface, +0.04, 0.85)
        secondary = _oklab_shift(surface, -0.045, 1.05)
        recessed = _oklab_shift(surface, -0.095, 1.15)
        neutral = _oklab_mix(surface, accent, 0.24)
        sb_track = _oklab_shift(surface, -0.10, 1.05)
        sb_edge = _oklab_shift(surface, -0.18, 1.05)
        disabled = _oklab_mix(surface, "#9EA3AD", 0.45)
        bevel_hi = "#FFFFFF"
        bevel_sh = _oklab_shift(surface, -0.20, 1.1)
        outline_tint = _oklab_mix("#282B33", accent, 0.26)
        grad_stops = [
            [0.0, _oklab_shift(accent, -0.22, 1.0)],
            [0.36, _oklab_shift(accent, -0.09, 1.0)],
            [0.72, _oklab_shift(accent, +0.04, 1.0)],
            [1.0, _oklab_shift(accent, +0.18, 0.82)],
        ]
        hover_stops = [
            [0.0, _oklab_shift(accent, -0.14, 1.0)],
            [0.40, accent],
            [0.78, _oklab_shift(accent, +0.12, 0.92)],
            [1.0, _oklab_shift(accent, +0.25, 0.72)],
        ]
        down_stops = [
            [0.0, _oklab_shift(accent, -0.30, 0.95)],
            [0.50, _oklab_shift(accent, -0.17, 1.0)],
            [1.0, _oklab_shift(accent, -0.06, 1.0)],
        ]
        xml_cfg = {
            "enabled": xml_sync_enabled,
            "light_bg_ink_hex": _oklab_mix("#191C22", accent, 0.22),
            "skip_top_max": 24,
            "strategy": "outline_white",
        }
        recolor_outline = True
    else:
        outer_trim = trim or _oklab_shift(surface, +0.09, 1.05)
        elevated = _oklab_shift(surface, +0.05, 1.0)
        secondary = _oklab_shift(surface, -0.035, 1.0)
        recessed = _oklab_shift(surface, -0.075, 1.0)
        neutral = _oklab_shift(surface, +0.12, 1.05)
        sb_track = _oklab_shift(surface, -0.09, 1.0)
        sb_edge = _oklab_shift(surface, +0.06, 1.0)
        disabled = _oklab_mix(surface, "#4B505A", 0.35)
        bevel_hi = _oklab_shift(surface, +0.10, 1.0)
        bevel_sh = _oklab_shift(surface, -0.12, 0.9)
        outline_tint = _oklab_shift(surface, -0.14, 0.85)
        grad_stops = [
            [0.0, _oklab_shift(accent, -0.28, 0.95)],
            [0.32, _oklab_shift(accent, -0.14, 1.0)],
            [0.68, accent],
            [1.0, _oklab_shift(accent, +0.15, 0.90)],
        ]
        hover_stops = [
            [0.0, _oklab_shift(accent, -0.18, 0.95)],
            [0.38, _oklab_shift(accent, -0.03, 1.0)],
            [0.75, _oklab_shift(accent, +0.10, 0.95)],
            [1.0, _oklab_shift(accent, +0.24, 0.78)],
        ]
        down_stops = [
            [0.0, _oklab_shift(accent, -0.34, 0.90)],
            [0.50, _oklab_shift(accent, -0.20, 0.95)],
            [1.0, _oklab_shift(accent, -0.08, 1.0)],
        ]
        xml_cfg = {
            "enabled": xml_sync_enabled,
            "strategy": "light_ink",
            "dark_bg_ink_hex": _oklab_mix("#E8EDF5", accent, 0.08),
            "max_luma": 0.35,
        }
        recolor_outline = bool(trim)

    result_modern = {
        "name": name,
        "base_type": "ui_violet",
        "mode": mode,
        "source_profile": dict(DEFAULT_MODERN_SOURCE_PROFILE),
        "palette": {
            "outer_trim": outer_trim,
            "elevated_surface": elevated,
            "main_surface": surface,
            "secondary_surface": secondary,
            "recessed_slot": recessed,
            "neutral_frame": neutral,
            "scrollbar_track": sb_track,
            "scrollbar_track_edge": sb_edge,
            "scrollbar_thumb": accent,
            "disabled_button": disabled,
            "gradient_stops": grad_stops,
            "hover_gradient_stops": hover_stops,
            "down_gradient_stops": down_stops,
            "bevel_highlight": bevel_hi,
            "bevel_shadow": bevel_sh,
            "outline_tint": outline_tint,
            "tactile_button_highlight": _oklab_shift(accent, +0.34, 0.45),
            "tactile_button_lip": _oklab_shift(accent, -0.34, 0.85),
            "recolor_black_outline": recolor_outline,
            "hp_gradient_stops": hp_stops,
            "mp_gradient_stops": mp_stops,
        },
        "effects": {
            "neumorphic_bevel": finish in ("neumorphic", "tactile_3d"),
            "tactile_3d": finish == "tactile_3d",
            "bevel_highlight_strength": float(np.clip(bevel_hi_strength, 0.0, 1.0)),
            "bevel_shadow_strength": float(np.clip(bevel_sh_strength, 0.0, 1.0)),
            "tactile_highlight_strength": float(np.clip(tactile_hi, 0.0, 1.0)),
            "tactile_lip_strength": float(np.clip(tactile_lip, 0.0, 1.0)),
            "surface_variation_strength": float(np.clip(var_strength, 0.0, 1.0)),
            "remap_neutral_frame": True,
        },
        "xml_font_sync": xml_cfg,
    }
    if protected_masks:
        result_modern["protected_masks"] = protected_masks
    return result_modern


def _preset_entry(
    preset_id: str, name: str, base: str, mode: str,
    surface: str, accent: str, trim: str, finish: str,
    recipe_override: dict | None = None, extra: dict | None = None,
) -> dict:
    simple = {
        "name": name,
        "base": base,
        "mode": mode,
        "surface": surface,
        "accent": accent,
        "trim": trim,
        "finish": finish,
        "hp_mode": "default",
        "hp_color": "#D92E47",
        "mp_color": "#1B68DB",
        "xml_font_sync": True,
        **(extra or {}),
    }
    recipe = derive_theme_from_simple(simple)
    if recipe_override:
        recipe.update({k: v for k, v in recipe_override.items() if k not in ("palette", "effects", "xml_font_sync")})
        for section in ("palette", "effects", "xml_font_sync"):
            if section in recipe_override:
                recipe[section] = {**recipe.get(section, {}), **recipe_override[section]}
    return {
        "id": preset_id,
        "name": name,
        "base": base,
        "mode": mode,
        "swatches": (simple["fill"]["stops"] if simple.get("fill") else [surface, accent, trim or accent])[:3],
        "simple": simple,
        "recipe": recipe,
    }


PRESETS: list[dict] = [
    _preset_entry(
        "frost_white", "Frost White", "modern", "light", "#F5F9FC", "#1487CE", "#CFE0EE", "neumorphic",
        recipe_override={
            "palette": {
                "outer_trim": "#CFE0EE", "elevated_surface": "#FFFFFF", "main_surface": "#F5F9FC",
                "secondary_surface": "#E9F1F7", "recessed_slot": "#E0ECF5", "neutral_frame": "#BED3E4",
                "scrollbar_track": "#DFECF5", "scrollbar_track_edge": "#B9CFE2", "scrollbar_thumb": "#1DA1F2",
                "disabled_button": "#C7D5E2", "bevel_highlight": "#FFFFFF", "bevel_shadow": "#B9CFE0",
                "outline_tint": "#456077", "recolor_black_outline": True,
                "gradient_stops": [[0.0, "#0A5F96"], [0.36, "#1487CE"], [0.72, "#24ABF7"], [1.0, "#62CCFF"]],
                "hover_gradient_stops": [[0.0, "#1077B8"], [0.4, "#1FA1ED"], [0.78, "#4EC1FF"], [1.0, "#8AD8FF"]],
                "down_gradient_stops": [[0.0, "#074770"], [0.5, "#0E6CA8"], [1.0, "#188FD6"]],
            },
            "xml_font_sync": {"enabled": True, "light_bg_ink_hex": "#182C3E", "skip_top_max": 24, "strategy": "outline_white"},
        },
    ),
    _preset_entry(
        "red_velvet", "Red Velvet", "modern", "dark", "#1E1F24", "#991321", "#2C2E34", "neumorphic",
        recipe_override={
            "palette": {
                "outer_trim": "#2C2E34", "elevated_surface": "#25272E", "main_surface": "#1E1F24",
                "secondary_surface": "#17181C", "recessed_slot": "#121317", "neutral_frame": "#32353D",
                "scrollbar_track": "#0F1014", "scrollbar_track_edge": "#262830", "scrollbar_thumb": "#B81B2B",
                "disabled_button": "#222329", "bevel_highlight": "#2E3038", "bevel_shadow": "#0A0B0E",
                "outline_tint": "#0B0C0F", "recolor_black_outline": False,
                "gradient_stops": [[0.0, "#1D0407"], [0.32, "#520912"], [0.68, "#991321"], [1.0, "#D62636"]],
                "hover_gradient_stops": [[0.0, "#36070D"], [0.38, "#7D111E"], [0.75, "#C72030"], [1.0, "#F03E4F"]],
                "down_gradient_stops": [[0.0, "#140204"], [0.5, "#40070E"], [1.0, "#75101B"]],
            },
        },
    ),
    _preset_entry(
        "emerald_dark", "Emerald Dark", "modern", "dark", "#181D22", "#10A352", "#28303A", "neumorphic",
        recipe_override={
            "palette": {
                "outer_trim": "#28303A", "elevated_surface": "#20272F", "main_surface": "#181D22",
                "secondary_surface": "#13171B", "recessed_slot": "#0F1316", "neutral_frame": "#2E3742",
                "scrollbar_track": "#0C1013", "scrollbar_track_edge": "#232B33", "scrollbar_thumb": "#12B85E",
                "disabled_button": "#1D242B", "bevel_highlight": "#2B3540", "bevel_shadow": "#090B0E",
                "outline_tint": "#0A0E12", "recolor_black_outline": False,
                "gradient_stops": [[0.0, "#062916"], [0.34, "#0B5E31"], [0.7, "#10A352"], [1.0, "#1AD46E"]],
                "hover_gradient_stops": [[0.0, "#0A3F22"], [0.4, "#128546"], [0.78, "#1ED06E"], [1.0, "#4CF094"]],
                "down_gradient_stops": [[0.0, "#041C0F"], [0.5, "#084725"], [1.0, "#0D7D40"]],
            },
        },
    ),
    _preset_entry(
        "sakura", "Sakura", "modern", "light", "#FDF6F8", "#DC3D76", "#F0CCD9", "neumorphic",
        recipe_override={
            "palette": {
                "outer_trim": "#F0CCD9", "elevated_surface": "#FFFFFF", "main_surface": "#FDF6F8",
                "secondary_surface": "#F7E9EE", "recessed_slot": "#F5D7E2", "neutral_frame": "#E6BDCC",
                "scrollbar_track": "#F3D9E3", "scrollbar_track_edge": "#DEB4C4", "scrollbar_thumb": "#D6346C",
                "disabled_button": "#DFC2CD", "bevel_highlight": "#FFFFFF", "bevel_shadow": "#D9AFC0",
                "outline_tint": "#733C51", "recolor_black_outline": True,
                "gradient_stops": [[0.0, "#7D123D"], [0.36, "#B32258"], [0.72, "#DC3D76"], [1.0, "#F26699"]],
                "hover_gradient_stops": [[0.0, "#9E1B50"], [0.4, "#D12E6B"], [0.78, "#EE588E"], [1.0, "#FA88B2"]],
                "down_gradient_stops": [[0.0, "#5C0C2C"], [0.5, "#8C1745"], [1.0, "#B82A5E"]],
            },
            "xml_font_sync": {"enabled": True, "light_bg_ink_hex": "#3B1826", "skip_top_max": 24, "strategy": "outline_white"},
        },
    ),
    _preset_entry(
        "lavender", "Lavender", "modern", "light", "#F5F3FC", "#7552F5", "#DDD8F0", "neumorphic",
        recipe_override={
            "palette": {
                "outer_trim": "#DDD8F0", "elevated_surface": "#FFFFFF", "main_surface": "#F5F3FC",
                "secondary_surface": "#ECE8F7", "recessed_slot": "#E6E1F5", "neutral_frame": "#CFC8E8",
                "scrollbar_track": "#E4DFF3", "scrollbar_track_edge": "#C9BFE6", "scrollbar_thumb": "#7452F0",
                "disabled_button": "#CEC8E3", "bevel_highlight": "#FFFFFF", "bevel_shadow": "#C6BDE0",
                "outline_tint": "#4D4273", "recolor_black_outline": True,
                "gradient_stops": [[0.0, "#31188F"], [0.36, "#5430D4"], [0.72, "#7552F5"], [1.0, "#9A7CFF"]],
                "hover_gradient_stops": [[0.0, "#4628B8"], [0.4, "#6E4BE8"], [0.78, "#9374FF"], [1.0, "#B7A2FF"]],
                "down_gradient_stops": [[0.0, "#24106B"], [0.5, "#4121B0"], [1.0, "#5F3BD9"]],
            },
            "xml_font_sync": {"enabled": True, "light_bg_ink_hex": "#211B38", "skip_top_max": 24, "strategy": "outline_white"},
        },
    ),
    _preset_entry(
        "cappuccino", "Cappuccino", "modern", "light", "#F7EFE2", "#985A36", "#C9A785", "tactile_3d",
        recipe_override={
            "palette": {
                "outer_trim": "#C9A785", "elevated_surface": "#FFFBF4", "main_surface": "#F7EFE2",
                "secondary_surface": "#EDE0CE", "recessed_slot": "#DECBB4", "neutral_frame": "#BC9A78",
                "scrollbar_track": "#DFCEBA", "scrollbar_track_edge": "#BFA68A", "scrollbar_thumb": "#8B5230",
                "disabled_button": "#CFC0AF", "bevel_highlight": "#FFFDF8", "bevel_shadow": "#B8997A",
                "outline_tint": "#3D2415", "tactile_button_highlight": "#FFE8CC", "tactile_button_lip": "#261308",
                "recolor_black_outline": True,
                "gradient_stops": [[0.0, "#4E2B17"], [0.36, "#764326"], [0.72, "#985A36"], [1.0, "#B26E45"]],
                "hover_gradient_stops": [[0.0, "#63371E"], [0.4, "#8F5330"], [0.78, "#B56E44"], [1.0, "#CC8457"]],
                "down_gradient_stops": [[0.0, "#351C0E"], [0.5, "#522E19"], [1.0, "#6B3D22"]],
                "hp_gradient_stops": [[0.0, "#731E1A"], [0.55, "#B83A34"], [1.0, "#DE6159"]],
                "mp_gradient_stops": [[0.0, "#1C4B5C"], [0.55, "#327D96"], [1.0, "#5BA8C2"]],
            },
            "effects": {
                "neumorphic_bevel": True, "tactile_3d": True,
                "bevel_highlight_strength": 0.72, "bevel_shadow_strength": 0.62,
                "tactile_highlight_strength": 0.42, "tactile_lip_strength": 0.85,
                "surface_variation_strength": 0.25, "remap_neutral_frame": True,
            },
            "xml_font_sync": {"enabled": True, "light_bg_ink_hex": "#2B1B12", "skip_top_max": 24, "strategy": "outline_white"},
        },
    ),
    # Cores da STZ Labs (Forja e Blueprint): um preset não deve lembrar a UI de alguém da comunidade.
    _preset_entry("ember", "Ember", "modern", "dark", "#1C1D21", "#D9601A", "", "flat", extra={"fill": {"stops": ["#17181C", "#2E2220", "#6B3015"], "direction": "vertical"}}),
    _preset_entry("aurora", "Aurora", "modern", "dark", "#16323A", "#2FBF9B", "", "flat", extra={"fill": {"stops": ["#0F5C57", "#1C3F6B", "#3B2464"], "direction": "diagonal"}}),
    _preset_entry("blueprint", "Blueprint", "modern", "dark", "#0E2036", "#2C86BF", "#0E2036", "flat", extra={"outline": "#6CC6F5"}),
    _preset_entry(
        "classic_obsidian", "Classic Obsidian", "official", "dark", "#1A1D28", "#A68652", "#D2B378", "flat",
        recipe_override={
            "base_type": "official_ornate",
            "palette": {
                "oklab_tone_curve": [
                    [0.00, "#06070A"], [0.22, "#0E1016"], [0.38, "#151822"], [0.52, "#1A1D28"],
                    [0.62, "#202431"], [0.70, "#2C2B30"], [0.78, "#6E5838"], [0.86, "#A68652"],
                    [0.93, "#D2B378"], [0.985, "#F2DFB4"], [1.00, "#FAF0D4"],
                ],
            },
            "xml_font_sync": {"enabled": True, "strategy": "light_ink", "dark_bg_ink_hex": "#F0E8D5", "max_luma": 0.35},
        },
    ),
]


# ---------------------------------------------------------------------------
# Preview em memória e aplicação segura no projeto
# ---------------------------------------------------------------------------

def backup_root_for(project: project_module.Project) -> Path:
    return project.root / BACKUP_FOLDER


def has_theme_backup(project: project_module.Project) -> bool:
    dds_bak = backup_root_for(project) / "dds_originals"
    xml_bak = backup_root_for(project) / "xml_originals"
    return (dds_bak.is_dir() and any(dds_bak.glob("*.dds"))) or (xml_bak.is_dir() and any(xml_bak.glob("*.xml")))


def modern_base_dir() -> Path:
    return project_module.PROJECTS_ROOT / THEME_BASES_FOLDER / MODERN_BASE_SUBDIR


def modern_base_ready() -> bool:
    """A base guardada existe e é mesmo a UI Violet (versões até a 0.9.1-beta.3 podiam gravar outra por cima)."""
    return is_violet_art(modern_base_dir())


def _dds_color_stats(path: Path) -> tuple[float, float] | None:
    """Devolve (pct_violet, pct_beige) em um DDS (amostrado se grande para ser instantâneo)."""
    decoded = read_dds_any(path)
    if decoded is None:
        return None
    _header, rgba = decoded
    h, w = rgba.shape[:2]
    step = max(1, max(h, w) // 512)
    sample = rgba[::step, ::step]
    op = sample[:, :, 3] >= 16
    op_n = int(op.sum())
    if op_n == 0:
        return 0.0, 0.0
    hd, sat, _ = rgb_to_hsv_np(sample[:, :, :3])
    v_pct = float((op & (hd >= 225.0) & (hd <= 315.0) & (sat >= 0.34)).sum()) * 100.0 / op_n
    b_pct = float((op & (hd >= 12.0) & (hd <= 72.0) & (sat >= 0.08) & (sat <= 0.45)).sum()) * 100.0 / op_n
    return v_pct, b_pct


_dds_kind_cache: dict[str, tuple[int, int, str]] = {}


def detect_dds_kind(path: Path) -> str:
    """Classifica um DDS como 'modern' (UI Violet), 'official' (UI Padrão bege) ou 'other'."""
    try:
        st = os.stat(path)
        key = str(path)
        cached = _dds_kind_cache.get(key)
        if cached is not None and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            return cached[2]
    except OSError:
        return "other"
    stats = _dds_color_stats(path)
    if stats is None:
        return "other"
    v_pct, b_pct = stats
    if v_pct >= 25.0 or (v_pct >= 18.0 and v_pct > b_pct):
        kind = "modern"
    elif b_pct >= 30.0:
        kind = "official"
    else:
        kind = "other"
    _dds_kind_cache[key] = (st.st_mtime_ns, st.st_size, kind)
    return kind


_VIOLET_GROUND = (0x53, 0x24, 0x86)
_violet_art_cache: dict[str, tuple[int, int, bool]] = {}


def is_violet_art(folder: Path) -> bool:
    """As texturas são mesmo as da UI Violet, e não as de outra UI com um pouco de roxo (Fade, por exemplo).

    Na Violet um roxo só cobre mais da metade da textura principal; cor parecida não basta para virar base.
    """
    path = next((folder / name for name in ("uiobj02.dds", "uiobj01.dds") if (folder / name).is_file()), None)
    if path is None:
        return False
    stat = path.stat()
    known = _violet_art_cache.get(str(path))
    if known is None or known[:2] != (stat.st_mtime_ns, stat.st_size):
        decoded = read_dds_any(path)
        share = 0.0
        if decoded is not None:
            colors = decoded[1][decoded[1][..., 3] > 250][:, :3].astype(np.int16)
            share = float((np.abs(colors - _VIOLET_GROUND).max(1) <= 8).mean()) if len(colors) else 0.0
        known = _violet_art_cache[str(path)] = (stat.st_mtime_ns, stat.st_size, share >= 0.3)
    return known[2]


def _detect_dir_kind(source_dir: Path) -> str:
    if not source_dir.is_dir():
        return "other"
    by_low = {p.name.lower(): p for p in source_dir.glob("*.dds")}
    for name in BASE_PROBE_ATLASES:
        candidate = by_low.get(name)
        if candidate is not None:
            return detect_dds_kind(candidate)
    for name in sorted(by_low):
        if name in SKIP_DDS_DEFAULT or name.startswith("mapworld"):
            continue
        kind = detect_dds_kind(by_low[name])
        if kind != "other":
            return kind
    return "other"


def _dir_has_xmls(folder: Path) -> bool:
    return folder.is_dir() and any(folder.glob("*.xml"))


def _candidate_dds_dir(folder: Path) -> Path | None:
    for sub in (folder / BACKUP_FOLDER / "dds_originals", folder / "ui", folder):
        if sub.is_dir() and any(sub.glob("*.dds")):
            return sub
    return None


def capture_modern_base_from_dir(source_dir: Path, target_dir: Path | None = None) -> int:
    """Copia uma base limpa e completa da UI Violet (DDSs + XMLs) para `.theme-bases/ui-violet/`."""
    dds_dir = _candidate_dds_dir(source_dir)
    if dds_dir is None or _detect_dir_kind(dds_dir) != "modern" or not is_violet_art(dds_dir):
        return 0
    dest = target_dir or modern_base_dir()
    dest.mkdir(parents=True, exist_ok=True)

    # Copia XMLs e arquivos de apoio da UI Violet para evitar misturar com outra UI.
    xml_dir = next((sub for sub in (source_dir / "ui", source_dir, dds_dir) if _dir_has_xmls(sub)), None)
    if xml_dir is not None:
        for src in sorted(xml_dir.iterdir()):
            if src.is_file() and not src.name.startswith(".") and src.suffix.lower() in (".xml", ".tga", ".ini", ".png"):
                shutil.copy2(src, dest / src.name)
    xml_bak = source_dir / BACKUP_FOLDER / "xml_originals"
    if _dir_has_xmls(xml_bak):
        for src in sorted(xml_bak.glob("*.xml")):
            if src.is_file() and not src.name.startswith("."):
                shutil.copy2(src, dest / src.name)

    # Copia todos os DDS da pasta (suporte + recoloráveis), mas retorna só a contagem de modernos.
    modern_count = 0
    for src in sorted(dds_dir.glob("*.dds")):
        if src.name.startswith("."):
            continue
        shutil.copy2(src, dest / src.name)
        low = src.name.lower()
        if low not in SKIP_DDS_DEFAULT and not low.startswith("mapworld"):
            if low == "main.dds" or detect_dds_kind(src) == "modern":
                modern_count += 1
    return modern_count


def probe_modern_base_from_game(game_dir: Path | None) -> int:
    """Detecta e guarda a UI Violet se o launcher acabou de aplicá-la em `<jogo>/UI`."""
    if game_dir is None:
        return 0
    ui_dir = game_dir / "UI"
    if not ui_dir.is_dir():
        return 0
    return capture_modern_base_from_dir(ui_dir)


def _official_cached_dds_map(game_dir: Path | None) -> dict[str, Path]:
    if game_dir is None:
        return {}
    official = gamedata.official_ui_files(game_dir)
    result: dict[str, Path] = {}
    for rel_low, (_size, crc) in official.items():
        if "/" in rel_low or not rel_low.endswith(".dds"):
            continue
        if rel_low in SKIP_DDS_DEFAULT or rel_low.startswith("mapworld"):
            continue
        cached = game_updates.cached_version(crc)
        if cached is not None and cached.is_file():
            result[rel_low] = cached
    return result


def _filter_modern_files(folder: Path) -> dict[str, Path]:
    return {
        p.name.lower(): p for p in folder.glob("*.dds")
        if p.name.lower() not in SKIP_DDS_DEFAULT
        and not p.name.lower().startswith("mapworld")
        and (p.name.lower() == "main.dds" or detect_dds_kind(p) == "modern")
    }


def resolve_base_sources_for_env(
    game_dir: Path | None, base: str, project: project_module.Project | None = None,
) -> dict:
    """Resolve de onde vêm as texturas limpas para a base escolhida ('modern' | 'official' | 'current')."""
    base_key = base if base in ("official", "current") else "modern"
    eff_game_dir = (project.game_dir if project is not None and project.game_dir is not None else None) or game_dir

    if base_key == "current":
        if project is None:
            return {"ready": False, "source": None, "count": 0, "files": {}, "needs": "project", "has_xmls": False}
        proj_bak = backup_root_for(project) / "dds_originals"
        src_dir = proj_bak if (proj_bak.is_dir() and any(proj_bak.glob("*.dds"))) else project.ui_dir
        files = {
            p.name.lower(): p for p in src_dir.glob("*.dds")
            if p.name.lower() not in SKIP_DDS_DEFAULT and not p.name.lower().startswith("mapworld")
        }
        if not files:
            return {"ready": False, "source": None, "count": 0, "files": {}, "needs": "project", "has_xmls": False}
        return {"ready": True, "source": "project_current", "count": len(files), "files": files, "needs": None, "has_xmls": _dir_has_xmls(project.ui_dir)}

    if base_key == "official":
        cached = _official_cached_dds_map(eff_game_dir)
        if len(cached) >= 10 or "uiobj02.dds" in cached:
            return {"ready": True, "source": "official_cache", "count": len(cached), "files": cached, "needs": None, "has_xmls": True}
        if eff_game_dir is not None and (eff_game_dir / "UI").is_dir():
            if _detect_dir_kind(eff_game_dir / "UI") == "official":
                game_updates.snapshot_official_ui(eff_game_dir)
                cached = _official_cached_dds_map(eff_game_dir)
                if len(cached) >= 10 or "uiobj02.dds" in cached:
                    return {"ready": True, "source": "official_cache", "count": len(cached), "files": cached, "needs": None, "has_xmls": True}
        if project is not None and _detect_dir_kind(project.ui_dir) == "official":
            files = {
                p.name.lower(): p for p in project.ui_dir.glob("*.dds")
                if p.name.lower() not in SKIP_DDS_DEFAULT and not p.name.lower().startswith("mapworld")
            }
            return {"ready": True, "source": "project", "count": len(files), "files": files, "needs": None, "has_xmls": True}
        return {"ready": False, "source": None, "count": 0, "files": {}, "needs": "official_launcher", "has_xmls": False}

    # Base moderna (UI Violet)
    if project is not None:
        proj_bak = backup_root_for(project) / "dds_originals"
        if _detect_dir_kind(proj_bak) == "modern" and is_violet_art(proj_bak):
            files = _filter_modern_files(proj_bak)
            return {"ready": True, "source": "project_backup", "count": len(files), "files": files, "needs": None, "has_xmls": _dir_has_xmls(project.ui_dir)}

        if _detect_dir_kind(project.ui_dir) == "modern" and is_violet_art(project.ui_dir):
            files = _filter_modern_files(project.ui_dir)
            return {"ready": True, "source": "project", "count": len(files), "files": files, "needs": None, "has_xmls": _dir_has_xmls(project.ui_dir)}

    cached_dir = modern_base_dir()
    if _detect_dir_kind(cached_dir) == "modern" and modern_base_ready():
        files = _filter_modern_files(cached_dir)
        return {"ready": True, "source": "cached_violet", "count": len(files), "files": files, "needs": None, "has_xmls": _dir_has_xmls(cached_dir)}

    return {"ready": False, "source": None, "count": 0, "files": {}, "needs": "violet_launcher", "has_xmls": False}


def resolve_base_sources(project: project_module.Project, base: str) -> dict:
    return resolve_base_sources_for_env(project.game_dir, base, project=project)


def project_recipe_path(project: project_module.Project) -> Path:
    return project.root / THEME_RECIPE_FILE


def load_project_recipe(project: project_module.Project) -> dict | None:
    path = project_recipe_path(project)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("recipe"), dict) and isinstance(data.get("simple"), dict):
            if "v2" in data:
                data["v2"] = theme_recipe.validate(data["v2"])
            return data
    except (OSError, ValueError):
        pass
    return None


def save_project_recipe(
    project: project_module.Project,
    simple: dict | None,
    recipe: dict,
    *,
    recipe_v2: dict | None = None,
) -> Path:
    path = project_recipe_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict = {
        "schema": 1,
        "simple": simple or {},
        "recipe": recipe,
    }
    if recipe_v2 is not None:
        payload["v2"] = theme_recipe.validate(recipe_v2)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def sample_palette_from_ui(ui_dir: Path) -> dict | None:
    """Amostra as cores estruturais dominantes de uma UI customizada (para adaptar telas faltantes)."""
    if not ui_dir.is_dir():
        return None
    by_low = {p.name.lower(): p for p in ui_dir.glob("*.dds")}
    source = next((by_low[n] for n in ("uiobj02.dds", "uiobj01.dds", "uiobj03.dds") if n in by_low), None)
    if source is None:
        return None
    decoded = read_dds_any(source)
    if decoded is None:
        return None
    _hdr, rgba = decoded
    h, w = rgba.shape[:2]
    step = max(1, max(h, w) // 512)
    sample = rgba[::step, ::step]
    rgb = sample[:, :, :3]
    alpha = sample[:, :, 3]
    cmax = rgb.max(axis=-1)
    keep = (alpha >= 200) & (cmax > 18)
    pixels = rgb[keep]
    if len(pixels) < 50:
        return None

    q = (
        ((pixels[:, 0] >> 4).astype(np.uint32) << 8)
        | ((pixels[:, 1] >> 4).astype(np.uint32) << 4)
        | (pixels[:, 2] >> 4).astype(np.uint32)
    )
    vals, cnts = np.unique(q, return_counts=True)
    order = np.argsort(-cnts)[:20]

    clusters: list[dict] = []
    total_px = float(len(pixels))
    for idx in order:
        v = int(vals[idx])
        m = q == v
        med = np.median(pixels[m], axis=0).astype(np.float32)
        lab = rgb_to_oklab(med)
        weight = float(cnts[idx]) / total_px
        merged = False
        for cl in clusters:
            dist = float(np.linalg.norm(lab - cl["lab"]))
            if dist < 0.045:
                cl["weight"] += weight
                merged = True
                break
        if not merged:
            chroma = float(np.hypot(lab[1], lab[2]))
            clusters.append({
                "hex": rgb_to_hex(med),
                "lab": lab,
                "l": float(lab[0]),
                "chroma": chroma,
                "weight": weight,
            })

    if not clusters:
        return None
    clusters.sort(key=lambda c: -c["weight"])
    surface_cl = clusters[0]
    surface = surface_cl["hex"]
    mode = "light" if surface_cl["l"] >= 0.62 else "dark"

    # Destaque: prefere cor com maior croma ou contraste claro em relação à superfície.
    candidates = [c for c in clusters[1:] if c["weight"] >= 0.008]
    def _accent_score(c: dict) -> float:
        l_diff = abs(c["l"] - surface_cl["l"])
        return c["chroma"] * 3.0 + l_diff * 1.4 + min(c["weight"], 0.15) * 0.4

    accent_cl = max(candidates, key=_accent_score) if candidates else surface_cl
    accent = accent_cl["hex"]
    trim_candidates = [
        c for c in candidates
        if c["hex"] != accent and abs(c["l"] - surface_cl["l"]) >= 0.05
    ]
    trim = trim_candidates[0]["hex"] if trim_candidates else ""

    swatches = [surface, accent, trim or accent]
    return {
        "mode": mode,
        "surface": surface,
        "accent": accent,
        "trim": trim,
        "swatches": swatches,
        "sampled_from": source.name,
    }


def find_missing_or_official_atlases(project: project_module.Project, base_files: dict[str, Path]) -> list[str]:
    """Lista os .dds da base que faltam no projeto ou ainda são idênticos ao oficial bege."""
    if not project.ui_dir.is_dir():
        return sorted(base_files)
    official = gamedata.official_ui_files(project.game_dir) if project.game_dir is not None else {}
    existing = {p.name.lower(): p for p in project.ui_dir.glob("*.dds")}
    result: list[str] = []
    for key in sorted(base_files):
        if key in SKIP_DDS_DEFAULT or key.startswith("mapworld"):
            continue
        cur = existing.get(key)
        if cur is None:
            result.append(key)
        elif official and gamedata.is_official(cur, key, official):
            result.append(key)
    return result


def list_preview_atlases(source: Path | dict[str, Path]) -> list[dict]:
    if isinstance(source, dict):
        present = {k.lower(): v for k, v in source.items() if k.lower() not in SKIP_DDS_DEFAULT and not k.lower().startswith("mapworld")}
        display_name = lambda k, p: next((n for n, _ in PREVIEW_PRIORITY if n == k), k if p.suffix.lower() == ".bin" else p.name)
    else:
        if not source.is_dir():
            return []
        present = {
            p.name.lower(): p for p in source.glob("*.dds")
            if p.name.lower() not in SKIP_DDS_DEFAULT and not p.name.lower().startswith("mapworld")
        }
        display_name = lambda _k, p: p.name
    result: list[dict] = []
    seen: set[str] = set()
    for name, label in PREVIEW_PRIORITY:
        if name in present:
            result.append({"file": name, "label": label})
            seen.add(name)
    for key in sorted(present):
        if key not in seen:
            label = display_name(key, present[key])
            result.append({"file": key, "label": label})
    return result


def _crop_semantics(sem: DdsUvSemantics | None, max_w: int, max_h: int) -> DdsUvSemantics | None:
    if sem is None:
        return None

    def _keep(rects: set[Rect]) -> set[Rect]:
        return {r for r in rects if r[0] < max_w and r[1] < max_h and r[0] + r[2] <= max_w and r[1] + r[3] <= max_h}

    return DdsUvSemantics(
        nor_rects=_keep(sem.nor_rects),
        progress_rects=_keep(sem.progress_rects),
        focus_rects=_keep(sem.focus_rects),
        down_rects=_keep(sem.down_rects),
        disable_rects=_keep(sem.disable_rects),
        thumb_rects=_keep(sem.thumb_rects),
    )


def _encode_png(rgba: np.ndarray, max_dim: int) -> bytes:
    img = Image.fromarray(rgba, mode="RGBA")
    w, h = img.size
    if max_dim > 0 and max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        img = img.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()


_LIGHT_BUSCADOR_PIXELS: tuple[tuple[int, int], ...] = (
    (598, 303), (600, 303), (602, 303),
    (597, 304), (598, 304), (600, 304), (602, 304), (603, 304),
    (597, 306), (598, 306), (600, 306), (602, 306), (603, 306),
    (597, 308), (598, 308), (600, 308), (602, 308), (603, 308),
    (598, 309), (600, 309), (602, 309),
)


def _apply_light_readability_overlays(atlas_key: str, rgba: np.ndarray, theme: dict) -> None:
    """Escurece o miolo 9-slice do Buscador (`QuestTraceWnd.xml`) em temas claros para manter texto sem contorno legível."""
    if theme.get("mode") != "light" or theme.get("base_type", "ui_violet") != "ui_violet":
        return
    if atlas_key.lower() != "main.dds":
        return
    h, w = rgba.shape[:2]
    if h <= 310 or w <= 604:
        return
    pal = theme.get("palette", {})
    accent = str(pal.get("scrollbar_thumb") or pal.get("outer_trim") or "#1487CE")
    tint = hex_to_rgb(_oklab_mix("#141923", accent, 0.22))
    rgb_u8 = np.clip(np.round(tint), 0, 255).astype(np.uint8)
    for x, y in _LIGHT_BUSCADOR_PIXELS:
        if int(rgba[y, x, 3]) >= 16 and int(rgba[y, x, :3].max()) > 18:
            rgba[y, x, :3] = rgb_u8
            rgba[y, x, 3] = 190


def paint_with_family(
    key: str, rgba: np.ndarray, recipe: dict, styler: "FamilyStyler", protected: np.ndarray | None, semantics: DdsUvSemantics | None = None,
) -> np.ndarray:
    """Uma textura com o tema, usando o que se sabe da família da UI Violet."""
    if recipe.get("base_type") == "neutral_preserve":
        painted = styler.recolor(key, rgba)
        if painted is None:
            painted, _stats = apply_theme_neutral_preserve(rgba, recipe, extra_protected=protected)
    else:
        painted, _stats = apply_theme(rgba, recipe, semantics, extra_protected=protected)
        _apply_light_readability_overlays(key, painted, recipe)
    painted = styler.fill(key, painted)
    if protected is not None:
        painted[protected] = rgba[protected]
    return painted


# Recorte 1:1 da prévia (largura, altura), na proporção da área em que ela aparece.
PREVIEW_WIDE = (1080, 860)
PREVIEW_NARROW = (540, 900)  # lado a lado: cada metade é alta e estreita


def render_preview_png(
    source_dds: Path,
    recipe: dict,
    *,
    xml_uv_map: dict[str, DdsUvSemantics] | None = None,
    atlas_key: str | None = None,
    max_dim: int = 840,
    crop: bool = True,
    narrow: bool = False,
    styler: "FamilyStyler | None" = None,
) -> tuple[bytes, bytes, int, int]:
    """Processa o DDS em memória e devolve (before_png, after_png, width, height)."""
    decoded = read_dds_any(source_dds)
    if decoded is None:
        raise ValueError(f"Não foi possível decodificar {source_dds.name}")
    _header, rgba = decoded
    full_h, full_w = rgba.shape[:2]
    crop_w, crop_h = PREVIEW_NARROW if narrow else PREVIEW_WIDE
    key = (atlas_key or source_dds.name).lower()
    sem = xml_uv_map.get(key) if xml_uv_map else None
    if styler is not None:
        if crop:
            styler.limit = crop_h, crop_w
            rgba = np.ascontiguousarray(rgba[:crop_h, :crop_w])
            sem = _crop_semantics(sem, rgba.shape[1], rgba.shape[0])
        after_rgba = paint_with_family(key, rgba, recipe, styler, _manual_mask(rgba.shape[:2], recipe, key), sem)
        return _encode_png(rgba, max_dim), _encode_png(after_rgba, max_dim), rgba.shape[1], rgba.shape[0]

    if crop and (full_w > crop_w or full_h > crop_h):
        cw = min(full_w, crop_w)
        ch = min(full_h, crop_h)
        rgba = rgba[:ch, :cw].copy()
        sem = _crop_semantics(sem, cw, ch)
        out_w, out_h = cw, ch
    else:
        out_w, out_h = full_w, full_h

    extra_prot = _manual_mask(rgba.shape[:2], recipe, key)
    base_type = recipe.get("base_type")
    if base_type == "official_ornate":
        after_rgba, _stats = apply_theme_official_ornate(rgba, recipe, extra_protected=extra_prot)
    elif base_type == "neutral_preserve":
        after_rgba, _stats = apply_theme_neutral_preserve(rgba, recipe, extra_protected=extra_prot)
    else:
        after_rgba, _stats = apply_theme(rgba, recipe, sem, extra_protected=extra_prot)
        _apply_light_readability_overlays(key, after_rgba, recipe)
    return _encode_png(rgba, max_dim), _encode_png(after_rgba, max_dim), out_w, out_h


@dataclass
class ThemeApplyResult:
    dds_processed: int = 0
    xml_updated: int = 0
    xml_replacements: int = 0
    backup: str | None = None
    elapsed_ms: int = 0
    files: list[str] = field(default_factory=list)


def _paint_workers() -> int:
    """Texturas pintadas ao mesmo tempo; sobra um núcleo para a tela e a memória não passa de poucas centenas de MB."""
    return max(1, min(4, (os.cpu_count() or 2) - 1))


def apply_theme_to_project(
    project: project_module.Project,
    recipe: dict,
    *,
    simple: dict | None = None,
    recipe_v2: dict | None = None,
    only_files: list[str] | None = None,
    source_map: dict[str, Path] | None = None,
    skip_xml_fonts: bool = False,
    create_version_backup: bool = True,
    progress: Callable[[int, int, str], None] | None = None,
) -> ThemeApplyResult:
    started = time.perf_counter()
    ui_dir = project.ui_dir
    if not ui_dir.is_dir():
        raise FileNotFoundError(f"Pasta ui não encontrada: {ui_dir}")

    base_type = recipe.get("base_type", "ui_violet")
    if base_type == "ui_violet" and isinstance(recipe_v2, dict):
        from . import theme_painter

        return theme_painter.apply_painter_to_project(
            project,
            recipe,
            recipe_v2,
            simple=simple,
            only_files=only_files,
            source_map=source_map,
            skip_xml_fonts=skip_xml_fonts,
            create_version_backup=create_version_backup,
            progress=progress,
        )

    name = str(recipe.get("name") or "Personalizado")
    backup_path = versions.save_version(project, f"antes do tema: {name}") if create_version_backup else None

    backup_root = backup_root_for(project)
    dds_bak_dir = backup_root / "dds_originals"
    xml_bak_dir = backup_root / "xml_originals"
    dds_bak_dir.mkdir(parents=True, exist_ok=True)
    xml_bak_dir.mkdir(parents=True, exist_ok=True)

    repair_utf8_xmls_to_big5(ui_dir, xml_bak_dir)
    uv_map = build_xml_uv_map(ui_dir)

    prof = recipe.get("source_profile", DEFAULT_OFFICIAL_SOURCE_PROFILE if base_type == "official_ornate" else DEFAULT_MODERN_SOURCE_PROFILE)
    wanted = {f.lower() for f in only_files} if only_files else None

    if source_map:
        pairs = [
            (ui_dir / key, src) for key, src in sorted(source_map.items())
            if key not in SKIP_DDS_DEFAULT and not key.startswith("mapworld") and (wanted is None or key in wanted)
        ]
    else:
        pairs = [
            (p, (dds_bak_dir / p.name) if (dds_bak_dir / p.name).exists() else p)
            for p in sorted(ui_dir.glob("*.dds"))
            if p.name.lower() not in SKIP_DDS_DEFAULT
            and not p.name.lower().startswith("mapworld")
            and (wanted is None or p.name.lower() in wanted)
        ]

    styler = None
    if base_type != "official_ornate" and (recipe.get("fill") or recipe.get("pattern") or base_type == "neutral_preserve") and modern_base_ready() and _dir_has_xmls(modern_base_dir()):
        from .theme_family import FamilyStyler, _read

        sources = {target.name.lower(): source for target, source in pairs}
        styler = FamilyStyler(recipe, lambda name: _read(sources.get(name)), ui_dir)
        if base_type == "neutral_preserve" and wanted is not None:
            styler.source = lambda name: _read(sources.get(name) or ui_dir / name)

    def _paint_file(p_ui: Path, src_path: Path) -> bool:
        low = p_ui.name.lower()
        decoded = read_dds_any(src_path)
        if decoded is None:
            return False
        header, rgba = decoded
        op = rgba[:, :, 3] >= 16
        op_n = int(op.sum())
        if op_n == 0:
            return False
        hd, sat, _ = rgb_to_hsv_np(rgba[:, :, :3])

        extra_prot = _manual_mask(rgba.shape[:2], recipe, low)
        if base_type == "official_ornate":
            w_hmin = float(prof.get("warm_hue_min", 12.0))
            w_hmax = float(prof.get("warm_hue_max", 72.0))
            beige = op & (((hd >= w_hmin) & (hd <= w_hmax) & (sat <= 0.45)) | (sat <= 0.14))
            if (float(beige.sum()) * 100.0 / op_n) < float(prof.get("min_beige_pct", 30.0)):
                return False
            p_orig = dds_bak_dir / p_ui.name
            if not p_orig.exists() and p_ui.is_file():
                shutil.copy2(p_ui, p_orig)
            new_rgba, _stats = apply_theme_official_ornate(rgba, recipe, extra_protected=extra_prot)
        elif base_type == "neutral_preserve":
            s_max = float(prof.get("neutral_sat_max", 0.32))
            n_pct = float((op & (sat <= s_max)).sum()) * 100.0 / op_n
            if styler is None and n_pct < float(prof.get("min_neutral_pct", 25.0)):
                return False
            p_orig = dds_bak_dir / p_ui.name
            if not p_orig.exists() and p_ui.is_file():
                shutil.copy2(p_ui, p_orig)
            if styler is not None:
                new_rgba = paint_with_family(low, rgba, recipe, styler, extra_prot)
            else:
                new_rgba, _stats = apply_theme_neutral_preserve(rgba, recipe, extra_protected=extra_prot)
        else:
            hmin = float(prof.get("violet_hue_min_deg", 225))
            hmax = float(prof.get("violet_hue_max_deg", 315))
            smin = float(prof.get("min_saturation", 0.34))
            v_pct = float((op & (hd >= hmin) & (hd <= hmax) & (sat >= smin)).sum()) * 100.0 / op_n
            if v_pct < 8.0:
                return False
            p_orig = dds_bak_dir / p_ui.name
            if not p_orig.exists() and p_ui.is_file():
                shutil.copy2(p_ui, p_orig)
            if styler is not None:
                new_rgba = paint_with_family(low, rgba, recipe, styler, extra_prot, uv_map.get(low))
            else:
                new_rgba, _stats = apply_theme(rgba, recipe, uv_map.get(low), extra_protected=extra_prot)
                _apply_light_readability_overlays(low, new_rgba, recipe)

        write_dds_bgra(p_ui, header, new_rgba, compress_large=True)
        return True

    if styler is not None:
        styler.prepare()  # o que todas as texturas usam fica pronto antes de dividir o trabalho
    total = len(pairs)
    processed: list[str] = []
    with ThreadPoolExecutor(max_workers=_paint_workers()) as pool:
        waiting = {pool.submit(_paint_file, target, source): target.name for target, source in pairs}
        try:
            for index, future in enumerate(as_completed(waiting), 1):
                if future.result():
                    processed.append(waiting[future])
                if progress is not None:
                    progress(index, total, waiting[future])
        except BaseException:
            pool.shutdown(wait=True, cancel_futures=True)
            raise
    processed.sort(key=str.lower)

    xml_updated = 0
    xml_replacements = 0
    if not skip_xml_fonts:
        xml_updated, xml_replacements = sync_xml_font_colors(ui_dir, xml_bak_dir, recipe)

    # Só marca o projeto como gerenciado pelo Estúdio quando aplica o tema completo (nunca no modo cirúrgico).
    if only_files is None:
        save_project_recipe(project, simple, recipe, recipe_v2=recipe_v2)

    project.invalidate_changes()
    return ThemeApplyResult(
        dds_processed=len(processed),
        xml_updated=xml_updated,
        xml_replacements=xml_replacements,
        backup=str(backup_path) if backup_path is not None else None,
        elapsed_ms=int((time.perf_counter() - started) * 1000),
        files=processed,
    )


def _copy_official_clean_ui(game_dir: Path, ui_dir: Path) -> int:
    """Copia apenas arquivos oficiais verificados (cache `.official-ui` ou match exato) para o novo projeto."""
    official = gamedata.official_ui_files(game_dir)
    game_ui = game_dir / "UI"
    game_by_low = (
        {p.name.lower(): p for p in game_ui.iterdir() if p.is_file()}
        if game_ui.is_dir()
        else {}
    )
    copied = 0
    for rel_low, (_size, crc) in official.items():
        if "/" in rel_low:
            continue
        dest_name = game_by_low[rel_low].name if rel_low in game_by_low else rel_low
        cached = game_updates.cached_version(crc)
        if cached is not None and cached.is_file():
            shutil.copy2(cached, ui_dir / dest_name)
            copied += 1
        elif rel_low in game_by_low and gamedata.is_official(game_by_low[rel_low], rel_low, official):
            shutil.copy2(game_by_low[rel_low], ui_dir / dest_name)
            copied += 1
    return copied


def _add_new_controls(project: project_module.Project) -> None:
    """A própria UI Violet pode estar atrás da Padrão: o tema já nasce com os controles que o jogo pede."""
    from . import family_base

    family = family_base.family_folder(project)
    diffs, _unavailable = game_updates.scan(project.game_dir, project.resolve, project.base_bytes, family)
    family_base.insert_new_controls(project, family, [diff for diff in diffs.values() if diff.new_ids])


def create_project_from_theme(
    name: str,
    game_dir: Path | None,
    recipe: dict,
    simple: dict | None,
    base_files: dict[str, Path],
    *,
    recipe_v2: dict | None = None,
    base_key: str | None = None,
    template_project: project_module.Project | None = None,
    projects_root: Path | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> tuple[project_module.Project, ThemeApplyResult]:
    """Cria um novo projeto em `PROJECTS_ROOT` já estilizado com a receita e `theme-recipe.json`."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Informe um nome para o novo projeto.")
    root_base = projects_root or project_module.PROJECTS_ROOT
    dest_root = root_base / project_module.safe_name(clean_name)
    if dest_root.exists():
        raise ValueError(f"Já existe um projeto chamado '{dest_root.name}'.")

    if base_key in ("modern", "official", "current"):
        eff_base_key = base_key
    else:
        bt = recipe.get("base_type")
        eff_base_key = "official" if bt == "official_ornate" else ("current" if bt == "neutral_preserve" else "modern")

    ui_dir = dest_root / "ui"
    ui_dir.mkdir(parents=True, exist_ok=True)
    disk_space.mark_folder(ui_dir)
    try:
        # Copia o esqueleto limpo compatível com a base escolhida, sem misturar arquivos de outra UI.
        if template_project is not None and template_project.ui_dir.is_dir():
            for src in template_project.ui_dir.iterdir():
                if src.is_file() and not src.name.startswith("."):
                    shutil.copy2(src, ui_dir / src.name)
            if eff_base_key == "current":
                for sub in ("dds_originals", "xml_originals"):
                    bak_dir = backup_root_for(template_project) / sub
                    if bak_dir.is_dir():
                        for src in bak_dir.iterdir():
                            if src.is_file() and not src.name.startswith("."):
                                shutil.copy2(src, ui_dir / src.name)
        elif eff_base_key == "modern":
            cached_dir = modern_base_dir()
            if not (modern_base_ready() and _dir_has_xmls(cached_dir)) and game_dir is not None:
                capture_modern_base_from_dir(game_dir / "UI", cached_dir)
            if modern_base_ready() and _dir_has_xmls(cached_dir):
                for src in cached_dir.iterdir():
                    if src.is_file() and not src.name.startswith(".") and src.suffix.lower() in (".xml", ".dds", ".tga", ".ini", ".png"):
                        shutil.copy2(src, ui_dir / src.name)
            elif game_dir is not None:
                if _detect_dir_kind(game_dir / "UI") == "modern" and is_violet_art(game_dir / "UI"):
                    for src in (game_dir / "UI").iterdir():
                        if src.is_file() and not src.name.startswith(".") and src.suffix.lower() in (".xml", ".dds", ".tga", ".ini", ".png"):
                            shutil.copy2(src, ui_dir / src.name)
                else:
                    raise ValueError(
                        "A base UI Violet salva ainda não possui os arquivos XML originais. "
                        "Selecione UI Violet no launcher do jogo (ou importe a pasta da UI Violet) "
                        "uma vez para evitar misturar arquivos de outra UI."
                    )
        elif eff_base_key == "official":
            if game_dir is not None:
                copied = _copy_official_clean_ui(game_dir, ui_dir)
                if copied == 0 and _detect_dir_kind(game_dir / "UI") == "official":
                    for src in (game_dir / "UI").iterdir():
                        if src.is_file() and not src.name.startswith(".") and src.suffix.lower() in (".xml", ".dds", ".tga", ".ini", ".png"):
                            shutil.copy2(src, ui_dir / src.name)

        # Garante que os DDS da base escolhida estejam presentes (preservando o nome real do arquivo).
        for key, src in base_files.items():
            if key in SKIP_DDS_DEFAULT or key.startswith("mapworld"):
                continue
            target = ui_dir / key
            if not target.exists():
                shutil.copy2(src, target)

        project = project_module.Project(root=dest_root, name=clean_name, game_dir=game_dir)
        project.save_manifest()
        if game_dir is not None and eff_base_key == "modern":
            _add_new_controls(project)

        result = apply_theme_to_project(
            project,
            recipe,
            simple=simple,
            recipe_v2=recipe_v2,
            source_map=base_files,
            create_version_backup=False,
            progress=progress,
        )
        return project, result
    except Exception:
        shutil.rmtree(dest_root, ignore_errors=True)
        raise


def restore_originals(project: project_module.Project) -> int:
    """Restaura os arquivos originais guardados em ``<projeto>/_theme_backup/``."""
    backup_root = backup_root_for(project)
    restored = 0
    for sub in ("dds_originals", "xml_originals"):
        folder = backup_root / sub
        if not folder.is_dir():
            continue
        for src in folder.iterdir():
            if not src.is_file():
                continue
            target = project.ui_dir / src.name
            if target.parent.is_dir():
                shutil.copy2(src, target)
                restored += 1
    if restored:
        project.invalidate_changes()
    return restored


def validate_recipe_json(raw: str | dict) -> dict:
    data = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(data, dict) or not isinstance(data.get("palette"), dict):
        raise ValueError("Receita de tema inválida: campo 'palette' obrigatório.")
    base_type = data.get("base_type", "ui_violet")
    if base_type in ("official_ornate", "neutral_preserve"):
        if not data["palette"].get("oklab_tone_curve"):
            raise ValueError("Receita tonal inválida: 'oklab_tone_curve' obrigatório.")
    elif not data["palette"].get("gradient_stops") or "main_surface" not in data["palette"]:
        raise ValueError("Receita moderna inválida: 'main_surface' e 'gradient_stops' obrigatórios.")
    return data
