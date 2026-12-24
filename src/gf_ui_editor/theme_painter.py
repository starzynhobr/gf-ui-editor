"""Adaptador entre o Estúdio de Temas e o pintor portátil (`painter`).

Usa exclusivamente a API pública de `gf_ui_editor.painter`:
`capabilities()`, `render(recipe, out_dir, textures=None)`, `preview(recipe, windows)` e `font_colors(recipe)`.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
from pathlib import Path
import re
import shutil
import tempfile
import time
import xml.etree.ElementTree as ET

import numpy as np

from . import game_layout, hud_layout, multi_resolution, painter, project as project_module, theme_engine, theme_recipe, versions

OPTIONAL_EVENT_TEXTURE = "uiobj-botaolargo.dds"

PREVIEW_WINDOWS: tuple[str, ...] = (
    "Inventory",
    "ItemMallHot",
    "SelfEquipment",
    "Diary_QuestLog",
    "MailSend",
)

PREVIEW_WINDOW_LABELS: dict[str, str] = {
    "Inventory": "Mochila",
    "ItemMallHot": "Loja de Itens",
    "SelfEquipment": "Personagem",
    "Diary_QuestLog": "Diário de Missões",
    "MailSend": "Correio",
}

_BGMAP_RE = re.compile(r'BGmap\s*=\s*"([^"]+)"', re.IGNORECASE)
_CTRL_RE = re.compile(r"<BaseCtrlProperty\b[^>]*/>")
_FC_RE = re.compile(r'(FontColor=")(-?\d+)(")')
_WND_OPEN_RE = re.compile(r"<BaseWndProperty\b([^>]*)>")
_WID_ATTR_RE = re.compile(r'WindowID="([^"]*)"')


def should_use_painter(base_key: str, recipe_v2: object) -> bool:
    """Base Moderna + receita v2 usa o pintor novo; demais casos ficam no motor atual."""
    return base_key == "modern" and isinstance(recipe_v2, dict)


def capabilities_for_base(
    base_key: str,
    *,
    studio_all: bool | None = None,
) -> tuple[list[str], dict[str, list[str]]]:
    """Retorna `(modules, module_controls)` adequados para a base selecionada."""
    show_all = theme_recipe.is_studio_all() if studio_all is None else bool(studio_all)
    if show_all:
        return list(theme_recipe.ALL_MODULES), {}
    if base_key == "modern":
        mods = [str(m) for m in painter.capabilities()]
        controls: dict[str, list[str]] = {}
        if "text" in mods:
            controls["text"] = ["color", "titleColor", "xml_font_sync"]
        if "hud" in mods:
            controls["hud"] = ["place", "model", "targetModel", "hp", "mp", "exp"]
        return mods, controls
    return list(theme_recipe.ENGINE_MODULES), theme_recipe.module_controls(all_modules=False)


def xmls_reference_texture(ui_dir: Path, texture_name: str) -> bool:
    """True se algum XML ativo de `ui_dir` referenciar `texture_name` em BGmap."""
    if not ui_dir.is_dir():
        return False
    wanted = texture_name.strip().lower()
    for xp in sorted(ui_dir.glob("*.xml")):
        if xp.stem.lower().endswith(("_bac", "_bak", "_old", "_backup")):
            continue
        try:
            raw = xp.read_bytes()
        except OSError:
            continue
        text = raw.decode("cp950", errors="replace")
        for match in _BGMAP_RE.finditer(text):
            ref = Path(match.group(1).strip().replace("\\", "/")).name.lower()
            if ref == wanted:
                return True
    return False


def _rel_luminance(hex_color: str) -> float:
    rgb = theme_engine.hex_to_rgb(hex_color).astype(np.float64) / 255.0
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return float(lin @ (0.2126, 0.7152, 0.0722))


def _contrast_ratio(hex_a: str, hex_b: str) -> float:
    la, lb = _rel_luminance(hex_a), _rel_luminance(hex_b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _ensure_contrast(fg_hex: str, backgrounds: list[str], min_ratio: float = 4.5) -> str:
    """Garante contraste legível da cor de texto sobre todos os fundos informados."""
    if all(_contrast_ratio(fg_hex, bg) >= min_ratio for bg in backgrounds):
        return fg_hex
    dark_candidate = "#181B22"
    light_candidate = "#F3F5F8"
    min_dark = min(_contrast_ratio(dark_candidate, bg) for bg in backgrounds)
    min_light = min(_contrast_ratio(light_candidate, bg) for bg in backgrounds)
    return dark_candidate if min_dark >= min_light else light_candidate


def _is_neutral_rgb(r: int, g: int, b: int) -> bool:
    """Identifica cores neutras (branco, cinza, preto) para preservar cores com significado."""
    return (max(r, g, b) - min(r, g, b)) <= 32


def sync_xml_font_colors_v2(
    ui_dir: Path,
    xml_backup_dir: Path,
    recipe_v2: dict,
    *,
    enabled: bool = True,
) -> tuple[int, int]:
    """Aplica `painter.font_colors(recipe_v2)` nos XMLs preservando cp950, contorno e cores semânticas."""
    if not enabled or not ui_dir.is_dir():
        return 0, 0

    v2 = theme_recipe.validate(recipe_v2)
    colors = painter.font_colors(v2, v2["window"]["panel"])
    raw_body = str(colors.get("color") or v2["text"]["color"])
    raw_title = str(colors.get("titleColor") or v2["text"]["titleColor"])

    # O texto comum fica sobre os painéis, que podem ser escuros numa janela clara.
    win_bgs = [v2["window"]["panel"]]
    title_bgs = (
        [v2["window"]["color"]]
        if v2["title"]["style"] == "line"
        else [v2["title"]["top"], v2["title"]["bottom"]]
    )

    body_hex = _ensure_contrast(raw_body, win_bgs)
    title_hex = _ensure_contrast(raw_title, title_bgs)
    body_colorref = str(theme_engine.hex_to_colorref(body_hex))
    title_colorref = str(theme_engine.hex_to_colorref(title_hex))
    # Letra clara com contorno preto (FontStyle 1) se lê em qualquer fundo: vale a cor escolhida.
    outlined_refs = {
        ref: str(theme_engine.hex_to_colorref(chosen))
        for ref, chosen in ((title_colorref, v2["text"]["titleColor"]), (body_colorref, v2["text"]["color"]))
        if _contrast_ratio(chosen, "#000000") >= 7
    }
    light_bg = min(_rel_luminance(bg) for bg in win_bgs) > 0.35

    xml_backup_dir.mkdir(parents=True, exist_ok=True)
    files_changed = 0
    replacements_total = 0

    for xp in sorted(ui_dir.glob("*.xml")):
        if xp.stem.lower().endswith(("_bac", "_bak", "_old", "_backup")):
            continue
        bak = xml_backup_dir / xp.name
        if not bak.exists():
            shutil.copy2(xp, bak)

        raw = bak.read_bytes()
        mine = xp.read_bytes()
        if mine != raw:
            try:
                kept = theme_engine.with_original_fonts(mine.decode("cp950"), raw.decode("cp950"))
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

        button_ids: set[str] = set()
        title_ids: set[str] = set()
        try:
            tree = ET.fromstring(text)
            for elem in tree.iter("BaseWndProperty"):
                wid = elem.attrib.get("WindowID", "")
                if elem.find("ButtonNode") is not None:
                    button_ids.add(wid)
                    continue
                top = elem.attrib.get("WindowTop")
                if top is not None:
                    try:
                        if int(float(top)) <= 24:
                            title_ids.add(wid)
                    except ValueError:
                        pass
        except ET.ParseError:
            continue

        events: list[tuple[int, int, str]] = []
        changed_here = 0

        for m in _CTRL_RE.finditer(text):
            tag = m.group(0)
            fc_m = _FC_RE.search(tag)
            if not fc_m:
                continue
            c_val = int(fc_m.group(2))
            if c_val < 0:
                continue

            prefix = text[max(0, m.start() - 600):m.start()]
            opens = list(_WND_OPEN_RE.finditer(prefix))
            wid = ""
            if opens:
                wm = _WID_ATTR_RE.search(opens[-1].group(1))
                wid = wm.group(1) if wm else ""
            if wid and wid in button_ids:
                continue

            r = c_val & 0xFF
            g = (c_val >> 8) & 0xFF
            b = (c_val >> 16) & 0xFF
            is_title = bool(wid) and wid in title_ids
            # Na Violet o título e os nomes dos atributos são amarelo puro: ali é cor de tema, não aviso.
            is_stat = xp.stem.lower() == "selfequipment" and wid.startswith("200") and len(wid) == 5
            if not _is_neutral_rgb(r, g, b) and not ((is_title or is_stat) and (r, g, b) == (255, 255, 0)):
                continue

            rn, gn, bn = r / 255.0, g / 255.0, b / 255.0
            lin = lambda ch: ch / 12.92 if ch <= 0.04045 else ((ch + 0.055) / 1.055) ** 2.4
            luma = 0.2126 * lin(rn) + 0.7152 * lin(gn) + 0.0722 * lin(bn)

            if is_title:
                target_ref = title_colorref
            elif is_stat:
                target_ref = body_colorref
            elif light_bg:
                if luma < 0.45:
                    continue
                target_ref = body_colorref
            else:
                if not (luma <= 0.35 or luma >= 0.72):
                    continue
                target_ref = body_colorref

            if 'FontStyle="1"' in tag:
                target_ref = outlined_refs.get(target_ref, target_ref)

            if fc_m.group(2) == target_ref:
                continue
            new_tag = tag[:fc_m.start(2)] + target_ref + tag[fc_m.end(2):]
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


def apply_xml_adjustments(ui_dir: Path) -> int:
    """Troca os recortes pedidos pelo pintor, só onde o XML ainda usa o recorte original."""
    files = {p.name.lower(): p for p in ui_dir.glob("*.xml")}
    changed = 0
    for item in painter.xml_adjustments():
        path = files.get(f"{item['xml']}.xml".lower())
        if path is None:
            continue
        raw = path.read_bytes()
        block = re.search(
            rb'<BaseWndProperty WindowID="%s"(?:(?!</?BaseWndProperty\b).)*' % str(item["control"]).encode("ascii"),
            raw, re.DOTALL,
        )
        if block is None or f'BGmap="{item["texture"]}"'.lower().encode("ascii") not in block[0].lower():
            continue
        new = block[0]
        for key, old, value in zip(("Left", "Top", "Width", "Height"), item["from"], item["to"]):
            attr = b'NorUV%s="%d"' % (key.encode("ascii"), old)
            if new.count(attr) != 1:
                break
            new = new.replace(attr, b'NorUV%s="%d"' % (key.encode("ascii"), value))
        else:
            path.write_bytes(raw[:block.start()] + new + raw[block.end():])
            changed += 1
    return changed


def _apply_protected_masks_over(
    painted_rgba: np.ndarray,
    orig_source: Path | None,
    mask: np.ndarray | None,
) -> np.ndarray:
    if mask is None or orig_source is None or not orig_source.is_file():
        return painted_rgba
    decoded = theme_engine.read_dds_any(orig_source)
    if decoded is None:
        return painted_rgba
    _hdr, orig_rgba = decoded
    oh, ow = orig_rgba.shape[:2]
    ph, pw = painted_rgba.shape[:2]
    ch, cw = min(oh, ph), min(ow, pw)
    if ch <= 0 or cw <= 0:
        return painted_rgba
    out = painted_rgba.copy()
    sub_mask = mask[:ch, :cw]
    if np.any(sub_mask):
        out[:ch, :cw][sub_mask] = orig_rgba[:ch, :cw][sub_mask]
    return out


def render_preview_png(
    source_dds: Path,
    recipe_v2: dict,
    *,
    atlas_key: str,
    protected_recipe: dict | None = None,
    max_dim: int = 0,
    crop: bool = True,
    narrow: bool = False,
) -> tuple[bytes, bytes, int, int] | None:
    """Renderiza prévia Antes/Depois de um atlas pelo pintor novo; None se o atlas não for do pintor."""
    v2 = theme_recipe.validate(recipe_v2)
    key = atlas_key.strip().lower()
    with tempfile.TemporaryDirectory(prefix="gf-painter-prev-") as tmp:
        rendered = painter.render(v2, Path(tmp), textures=[key])
        staged = rendered.get(key)
        if staged is None or not staged.is_file():
            return None
        dec_before = theme_engine.read_dds_any(source_dds)
        dec_after = theme_engine.read_dds_any(staged)
        if dec_before is None or dec_after is None:
            return None
        _hb, before_rgba = dec_before
        _ha, after_rgba = dec_after

    mask = theme_engine._manual_mask(after_rgba.shape[:2], protected_recipe or {}, key)
    if mask is not None:
        ch = min(before_rgba.shape[0], after_rgba.shape[0])
        cw = min(before_rgba.shape[1], after_rgba.shape[1])
        sub = mask[:ch, :cw]
        if np.any(sub):
            after_rgba = after_rgba.copy()
            after_rgba[:ch, :cw][sub] = before_rgba[:ch, :cw][sub]

    crop_w, crop_h = theme_engine.PREVIEW_NARROW if narrow else theme_engine.PREVIEW_WIDE
    if crop and (after_rgba.shape[1] > crop_w or after_rgba.shape[0] > crop_h):
        cw = min(after_rgba.shape[1], crop_w)
        ch = min(after_rgba.shape[0], crop_h)
        after_rgba = after_rgba[:ch, :cw].copy()
        before_rgba = before_rgba[: min(before_rgba.shape[0], ch), : min(before_rgba.shape[1], cw)].copy()

    out_h, out_w = after_rgba.shape[:2]
    return (
        theme_engine._encode_png(before_rgba, max_dim),
        theme_engine._encode_png(after_rgba, max_dim),
        out_w,
        out_h,
    )


def render_windows_preview(
    recipe_v2: dict,
    windows: list[str] | tuple[str, ...] | None = None,
) -> list[dict]:
    """Monta as janelas reais do jogo com `painter.preview()` e devolve PNGs em data URL."""
    v2 = theme_recipe.validate(recipe_v2)
    chosen = list(windows) if windows else list(PREVIEW_WINDOWS)
    images = painter.preview(v2, chosen)
    result: list[dict] = []
    for name in chosen:
        im = images.get(name)
        if im is None:
            continue
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=False)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        stem = str(name).removesuffix(".xml")
        result.append({
            "id": stem,
            "label": PREVIEW_WINDOW_LABELS.get(stem, stem),
            "image": f"data:image/png;base64,{b64}",
            "width": im.width,
            "height": im.height,
        })
    return result


def apply_painter_to_project(
    project: project_module.Project,
    recipe: dict,
    recipe_v2: dict,
    *,
    simple: dict | None = None,
    only_files: list[str] | None = None,
    source_map: dict[str, Path] | None = None,
    skip_xml_fonts: bool = False,
    create_version_backup: bool = True,
    progress: Callable[[int, int, str], None] | None = None,
) -> theme_engine.ThemeApplyResult:
    """Aplica o pintor novo ao projeto com staging atômico, backup, máscaras e fallback de DDS extras."""
    started = time.perf_counter()
    ui_dir = project.ui_dir
    if not ui_dir.is_dir():
        raise FileNotFoundError(f"Pasta ui não encontrada: {ui_dir}")

    v2 = theme_recipe.validate(recipe_v2)
    name = str(v2.get("name") or recipe.get("name") or "Personalizado")
    backup_path = versions.save_version(project, f"antes do tema: {name}") if create_version_backup else None

    backup_root = theme_engine.backup_root_for(project)
    dds_bak_dir = backup_root / "dds_originals"
    xml_bak_dir = backup_root / "xml_originals"

    wanted = {f.lower() for f in only_files} if only_files else None
    include_optional_btn = xmls_reference_texture(ui_dir, OPTIONAL_EVENT_TEXTURE)

    existing_ui_by_low = {p.name.lower(): p for p in ui_dir.glob("*.dds")}
    recipe_path = theme_engine.project_recipe_path(project)
    pre_recipe_bytes = recipe_path.read_bytes() if recipe_path.is_file() else None

    # Snapshots para rollback completo em caso de qualquer falha no meio.
    touched_files: dict[Path, bytes | None] = {}
    created_backups: list[Path] = []

    def _record_touch(path: Path) -> None:
        if path not in touched_files:
            touched_files[path] = path.read_bytes() if path.is_file() else None

    try:
        with tempfile.TemporaryDirectory(prefix="gf-painter-stage-") as stage_root:
            stage_root_path = Path(stage_root)
            stage_raw = stage_root_path / "raw"
            stage_final = stage_root_path / "final"
            stage_final.mkdir(parents=True, exist_ok=True)

            # 1. Renderiza pelo pintor novo na pasta de staging (nunca toca no projeto antes de terminar).
            painted_map = painter.render(v2, stage_raw, textures=list(wanted) if wanted is not None else None)
            if not include_optional_btn:
                painted_map.pop(OPTIONAL_EVENT_TEXTURE, None)

            # Modelos de placa e de alvo: cada um tem a sua textura, fora dos atlas do jogo.
            for texture, art in (hud_layout.textures(v2) if only_files is None else {}).items():
                painted_map[texture] = stage_raw / texture
                header = theme_engine.make_bgra32_dds_header(art.width, art.height)
                theme_engine.write_dds_bgra(painted_map[texture], header, np.asarray(art), compress_large=False)

            # 2. Lista os DDS fora do pintor (seguem o motor atual).
            if source_map:
                fallback_pairs = [
                    (ui_dir / key, src)
                    for key, src in sorted(source_map.items())
                    if key not in painted_map
                    and key != OPTIONAL_EVENT_TEXTURE
                    and key not in theme_engine.SKIP_DDS_DEFAULT
                    and not key.startswith("mapworld")
                    and (wanted is None or key in wanted)
                ]
            else:
                fallback_pairs = [
                    (p, (dds_bak_dir / p.name) if (dds_bak_dir / p.name).exists() else p)
                    for p in sorted(ui_dir.glob("*.dds"))
                    if p.name.lower() not in painted_map
                    and p.name.lower() != OPTIONAL_EVENT_TEXTURE
                    and p.name.lower() not in theme_engine.SKIP_DDS_DEFAULT
                    and not p.name.lower().startswith("mapworld")
                    and (wanted is None or p.name.lower() in wanted)
                ]

            total_steps = max(1, len(painted_map) + len(fallback_pairs))
            done_steps = 0
            staged_outputs: list[tuple[Path, Path, str]] = []  # (staged_file, dest_ui_file, display_name)

            # 3. Aplica máscaras protegidas e compactação DXT5 nos arquivos do pintor.
            for key, raw_dds in sorted(painted_map.items()):
                dest_path = existing_ui_by_low.get(key) or (ui_dir / key)
                orig_source = (
                    (dds_bak_dir / dest_path.name)
                    if (dds_bak_dir / dest_path.name).is_file()
                    else (dest_path if dest_path.is_file() else (source_map.get(key) if source_map else None))
                )
                staged_dest = stage_final / dest_path.name
                has_masks = bool((recipe.get("protected_masks") or {}).get(key))
                needs_compress = raw_dds.stat().st_size >= theme_engine.DXT5_SIZE_THRESHOLD

                if has_masks or needs_compress:
                    decoded = theme_engine.read_dds_any(raw_dds)
                    if decoded is None:
                        raise ValueError(f"Falha ao ler textura gerada pelo pintor: {key}")
                    header, rgba = decoded
                    mask = theme_engine._manual_mask(rgba.shape[:2], recipe, key)
                    rgba = _apply_protected_masks_over(rgba, orig_source, mask)
                    theme_engine.write_dds_bgra(staged_dest, header, rgba, compress_large=True)
                else:
                    shutil.copy2(raw_dds, staged_dest)

                staged_outputs.append((staged_dest, dest_path, dest_path.name))
                done_steps += 1
                if progress is not None:
                    progress(done_steps, total_steps, dest_path.name)

            # 4. Pinta DDS fora do pintor no motor atual (também em staging).
            if fallback_pairs:
                uv_map = theme_engine.build_xml_uv_map(ui_dir)
                prof = recipe.get("source_profile", theme_engine.DEFAULT_MODERN_SOURCE_PROFILE)
                hmin = float(prof.get("violet_hue_min_deg", 225))
                hmax = float(prof.get("violet_hue_max_deg", 315))
                smin = float(prof.get("min_saturation", 0.34))

                def _paint_fallback(p_ui: Path, src_path: Path) -> tuple[Path, Path, str] | None:
                    low = p_ui.name.lower()
                    decoded = theme_engine.read_dds_any(src_path)
                    if decoded is None:
                        return None
                    header, rgba = decoded
                    op = rgba[:, :, 3] >= 16
                    op_n = int(op.sum())
                    if op_n == 0:
                        return None
                    hd, sat, _ = theme_engine.rgb_to_hsv_np(rgba[:, :, :3])
                    v_pct = float((op & (hd >= hmin) & (hd <= hmax) & (sat >= smin)).sum()) * 100.0 / op_n
                    if v_pct < 8.0:
                        return None
                    extra_prot = theme_engine._manual_mask(rgba.shape[:2], recipe, low)
                    new_rgba, _stats = theme_engine.apply_theme(rgba, recipe, uv_map.get(low), extra_protected=extra_prot)
                    theme_engine._apply_light_readability_overlays(low, new_rgba, recipe)
                    staged_fb = stage_final / p_ui.name
                    theme_engine.write_dds_bgra(staged_fb, header, new_rgba, compress_large=True)
                    return staged_fb, p_ui, p_ui.name

                with ThreadPoolExecutor(max_workers=theme_engine._paint_workers()) as pool:
                    waiting = {pool.submit(_paint_fallback, target, source): target.name for target, source in fallback_pairs}
                    try:
                        for future in as_completed(waiting):
                            item = future.result()
                            if item is not None:
                                staged_outputs.append(item)
                            done_steps += 1
                            if progress is not None:
                                progress(done_steps, total_steps, waiting[future])
                    except BaseException:
                        pool.shutdown(wait=True, cancel_futures=True)
                        raise

            # 5. Commit no projeto (faz backup dos originais antes de gravar cada arquivo).
            dds_bak_dir.mkdir(parents=True, exist_ok=True)
            xml_bak_dir.mkdir(parents=True, exist_ok=True)

            processed: list[str] = []
            for staged_file, dest_path, display_name in staged_outputs:
                bak_file = dds_bak_dir / dest_path.name
                if not bak_file.exists() and dest_path.is_file():
                    shutil.copy2(dest_path, bak_file)
                    created_backups.append(bak_file)
                _record_touch(dest_path)
                shutil.copy2(staged_file, dest_path)
                processed.append(display_name)

            # 6. Repara UTF-8 -> cp950 e aplica cores de texto nos XMLs.
            xml_updated = 0
            xml_replacements = 0
            if not skip_xml_fonts:
                for xp in sorted(ui_dir.glob("*.xml")):
                    _record_touch(xp)
                theme_engine.repair_utf8_xmls_to_big5(ui_dir, xml_bak_dir)
                xml_enabled = bool((simple or {}).get("xml_font_sync", True))
                xml_updated, xml_replacements = sync_xml_font_colors_v2(
                    ui_dir, xml_bak_dir, v2, enabled=xml_enabled,
                )

                apply_xml_adjustments(ui_dir)

            # Placa e alvo no modelo escolhido. Com a placa embaixo, cada tela precisa do seu lugar:
            # liga as pastas de resolução da UI, sem mexer no que a pessoa já configurou.
            if only_files is None:
                for window in hud_layout.WINDOWS:
                    window_xml = hud_layout.window_path(ui_dir, window)
                    if window_xml is not None:
                        _record_touch(window_xml)
                store = multi_resolution.ResolutionStore(project.root)
                _record_touch(store.path)
                settings = store.load()
                screen = settings.base or (
                    game_layout.client_resolution(project.game_dir) if project.game_dir is not None else None
                ) or hud_layout.DEFAULT_SCREEN
                hud_layout.apply(ui_dir, v2, screen)
                if v2["hud"]["place"] == hud_layout.BOTTOM and not (settings.base and settings.layout):
                    settings.base, settings.layout = screen, True
                    store.save(settings)
                kept = {name.lower() for name in hud_layout.textures(v2)}
                for unused in list(ui_dir.glob("uiobj-*.dds")):
                    if hud_layout.is_model_texture(unused.name) and unused.name.lower() not in kept:
                        _record_touch(unused)
                        unused.unlink()

            # 7. Salva theme-recipe.json com a chave v2 (nunca no modo cirúrgico).
            if only_files is None:
                theme_engine.save_project_recipe(project, simple, recipe, recipe_v2=v2)

            processed.sort(key=str.lower)
            project.invalidate_changes()
            return theme_engine.ThemeApplyResult(
                dds_processed=len(processed),
                xml_updated=xml_updated,
                xml_replacements=xml_replacements,
                backup=str(backup_path) if backup_path is not None else None,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
                files=processed,
            )
    except BaseException:
        # Rollback completo: projeto volta ao estado exato de antes da chamada.
        for path, old_bytes in touched_files.items():
            try:
                if old_bytes is None:
                    if path.is_file():
                        path.unlink()
                else:
                    path.write_bytes(old_bytes)
            except OSError:
                pass
        for bak_file in created_backups:
            try:
                if bak_file.is_file():
                    bak_file.unlink()
            except OSError:
                pass
        try:
            if pre_recipe_bytes is None:
                if recipe_path.is_file():
                    recipe_path.unlink()
            else:
                recipe_path.write_bytes(pre_recipe_bytes)
        except OSError:
            pass
        project.invalidate_changes()
        raise
