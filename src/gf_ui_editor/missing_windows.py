"""Traz para a UI as janelas que ela não tem, com a planta da UI Violet/Black e as cores dela.

Cada janela usa a textura da própria UI quando a arte está lá. O que falta é pintado a partir da
Violet: textura inteira com o nome oficial, `vl-<textura>` quando a UI já tem uma com esse nome mas
sem a arte, ou `bg-<janela>-<id>` para um fundo só.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import tempfile
from typing import TYPE_CHECKING

import numpy as np

from . import frames, game_updates, gradient, theme_engine
from .xml_document import UIDocument

if TYPE_CHECKING:
    from .ui_health import _Checker, _Control

RELIABLE = 0.5  # acerto mínimo do pintor nas janelas que a UI já tem
_IMAGE = "268435456"
_HIGHLIGHT = "vl-destaque.dds"
# Na própria UI Violet a arte destas não casa com os controles: precisam ser desenhadas.
_BROKEN_IN_BASE = {"autoelflotterygosetting.xml", "commondlgj.xml", "contractwnd.xml"}


def layout(checker: "_Checker", relative: str) -> str | None:
    """Planta da janela. A arte vem da UI Violet, e em alguns arquivos a UI Black recorta de outro lugar:
    vale a da Violet sempre que ela tem os mesmos controles."""
    from . import family_base
    from .ui_health import _controls

    text = game_updates.reference_text(checker.family.folder, relative)
    base = family_base.theme_base()
    if text and base is not None and (base / relative).is_file():
        violet = (base / relative).read_bytes().decode(UIDocument.encoding, "replace")
        if {control.window_id for control in _controls(violet)} == {control.window_id for control in _controls(text)}:
            return violet
    return text


def textures(checker: "_Checker", relative: str) -> set[str]:
    from .ui_health import _controls

    text = layout(checker, relative) or ""
    return {
        control.texture.lower() for control in _controls(text)
        if control.states and control.texture.lower().endswith(".dds") and not control.texture.lower().startswith("slot")
    }


def can_import(checker: "_Checker", relative: str) -> bool:
    if Path(relative).name.lower() in _BROKEN_IN_BASE:
        return False
    return checker.can_paint() and all(name in checker.reference_art for name in textures(checker, relative))


def window_box(controls: list["_Control"]) -> tuple[int, int, int, int]:
    """Área da janela; em algumas a raiz é só um ponto e quem dá o tamanho é o fundo."""
    root = controls[0].rect
    return root if min(root[2:]) > 40 else max((control.rect for control in controls), key=lambda rect: rect[2] * rect[3])


def box_in(rect: tuple[int, int, int, int], window: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    return rect[0] - window[0], rect[1] - window[1], window[2], window[3]


def _place(checker: "_Checker", files: list[str]) -> None:
    """Conta ao pintor de degradê onde cada recorte aparece na janela."""
    from .ui_health import _controls

    if checker.gradient is None:
        return
    for relative in files:
        controls = _controls(layout(checker, relative) or "")
        if not controls:
            continue
        window = window_box(controls)
        for control in controls:
            checker.gradient.place(
                control.texture.lower(), [gradient.Placement(state, box_in(control.rect, window)) for state in control.states]
            )


def _swap(text: str, window_id: str, texture: str) -> str:
    from .ui_health import _TEXTURE_RE, _controls

    control = next(item for item in _controls(text) if item.window_id == window_id)
    block = _TEXTURE_RE.sub(f'BGmap="{texture}"', text[control.start:control.end], count=1)
    return text[:control.start] + block + text[control.end:]


def _crop(pixels: np.ndarray, rect: tuple[int, int, int, int]) -> np.ndarray | None:
    left, top, width, height = rect
    if left < 0 or top < 0:
        return None
    area = pixels[top:top + height, left:left + width]
    return area if area.shape[:2] == (height, width) else None


def _leaks(checker: "_Checker", control: "_Control", below: list["_Control"]) -> bool:
    """O painel é opaco na Violet e transparente aqui, e há desenho embaixo que apareceria."""
    pair = checker.art_pair(control.texture.lower())
    if pair is None:
        return False
    art, mine = _crop(pair[0], control.states[0]), _crop(pair[1], control.states[0])
    if art is None or mine is None or art[..., 3].min() < 250 or mine[..., 3].min() >= 250:
        return False
    x, y, width, height = control.rect
    for other in below:
        left, top, wide, high = other.rect
        under = checker.art_pair(other.texture.lower())
        crop = _crop(under[1], other.states[0]) if under is not None and other.states[0][2:] == (wide, high) else None
        if crop is None or x < left or y < top or x + width > left + wide or y + height > top + high:
            continue
        hidden = crop[y - top + 4:y - top + height - 4, x - left + 4:x - left + width - 4]
        if hidden.size and (hidden[..., :3].max(2).astype(float) * hidden[..., 3] / 255).std() > 8:
            return True
    return False


def _covers_frame(checker: "_Checker", control: "_Control", below: list["_Control"]) -> bool:
    """Retalho do próprio fundo posto no mesmo lugar: está ali para tampar a sobra de uma lista."""
    pair = checker.art_pair(control.texture.lower())
    if pair is None or control.is_root:
        return False
    left, top, width, height = control.states[0]
    art, mine = _crop(pair[0], control.states[0]), _crop(pair[1], control.states[0])
    if art is None or mine is None or art[..., 3].min() < 250 or mine[..., 3].min() >= 250:
        return False
    return any(
        other.texture.lower() == control.texture.lower()
        and (left - control.rect[0], top - control.rect[1])
        == (other.states[0][0] - other.rect[0], other.states[0][1] - other.rect[1])
        for other in below
    )


def _paint_ahead(checker: "_Checker", files: list[str]) -> dict[str, np.ndarray]:
    """As texturas que a UI não tem, pintadas ao mesmo tempo: é a parte mais demorada."""
    from .ui_health import _pixels

    wanted = sorted({
        texture for relative in files for texture in textures(checker, relative)
        if texture in checker.reference_art and texture not in checker.textures
        and not checker.project.read_path(checker.project.ui_dir / texture).is_file()
    })
    if len(wanted) < 2:
        return {}
    painter = checker.gradient or checker.painter
    if checker.gradient is not None:
        checker.gradient.table()  # aprende antes, uma vez só

    def paint(texture: str) -> np.ndarray | None:
        art = _pixels(checker.reference_art[texture])
        return painter.paint_all(texture, art) if art is not None else None

    with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
        return {texture: pixels for texture, pixels in zip(wanted, pool.map(paint, wanted)) if pixels is not None}


def import_windows(
    checker: "_Checker", files: list[str], step: Callable[[], None] = lambda: None, *, replace: bool = False, keep: bool = False,
) -> list[str]:
    """`keep`: nenhum arquivo que a UI já tem muda; a arte nova vai para um .dds com outro nome."""
    from .ui_health import _controls, _guides, _pixels, _use_texture

    project, changed = checker.project, []
    names: dict[str, str] = {}

    def own(name: str) -> str:
        """O nome em que a arte pode ser gravada."""
        if keep and name not in names:
            root, number = Path(name).stem, 2
            free = name
            while project.read_path(project.ui_dir / free).is_file():
                free, number = f"{root}-{number}.dds", number + 1
            names[name] = free
        return names.get(name, name)

    def write(name: str, fill: Callable[[Path], None]) -> None:
        with tempfile.TemporaryDirectory() as folder:
            staged = Path(folder) / Path(name).name
            fill(staged)
            project.write_from(name, staged)
        changed.append(name)

    def write_texture(name: str, pixels: np.ndarray) -> None:
        if name not in changed:
            pixels = pixels.copy()
            pixels[_guides(pixels)] = 0  # a textura de origem pode trazer linhas-guia
            write(name, lambda path: theme_engine.write_dds_bgra(
                path, theme_engine.make_bgra32_dds_header(pixels.shape[1], pixels.shape[0]), pixels, compress_large=False
            ))

    def paint(texture: str, name: str) -> bool:
        if name in changed:
            return True
        art = _pixels(checker.reference_art[texture])
        if art is None:
            return False
        if checker.gradient is None:
            pixels = ahead.pop(texture, None)
            if pixels is None:
                pixels = checker.painter.paint_all(texture, art)
            frame = checker.frame()
            if frame is not None:
                for left, top, width, height in {window.crop for window in checker.drawn_windows() if window.texture == texture}:
                    area = slice(top, top + height), slice(left, left + width)
                    frames.apply(frame, art[area], pixels[area])
            write_texture(name, pixels)
            return True
        # uma pintura anterior também serve outras janelas: só mudam os recortes destas
        before = project.ui_dir / name
        pixels = ahead.pop(texture, None) if not before.is_file() else None
        if pixels is None:
            pixels = checker.gradient.paint_all(texture, art, _pixels(before) if before.is_file() else None)
        write_texture(name, pixels)
        return True

    checker.can_paint()  # escolhe o pintor
    _place(checker, files)
    ahead = _paint_ahead(checker, files)
    for relative in files:
        step()
        text = layout(checker, relative)
        if not text or (project.resolve(relative).is_file() and not replace):
            continue
        below: list["_Control"] = []
        for control in _controls(text):
            texture = control.texture.lower()
            if not control.states or not texture.endswith(".dds") or texture.startswith("slot") or texture not in checker.reference_art:
                continue
            size = checker_size(checker, texture)
            left, top, width, height = control.states[0]
            if size is not None and control.style == _IMAGE and (left >= size[0] or top >= size[1]):
                # a própria base recorta fora da textura: é a faixa de item selecionado
                highlight = own(_HIGHLIGHT)
                write_texture(highlight, np.full((16, 16, 4), (255, 255, 255, 60), np.uint8))
                text = _fit(_use_texture(text, control.window_id, highlight), control.window_id, 16)
                continue
            if texture not in checker.textures:
                painted = own(texture)
                if paint(texture, painted) and painted != texture:
                    text = _swap(text, control.window_id, painted)
                continue
            name = own(f"bg-{Path(relative).stem.lower()}-{control.window_id}.dds")
            if not checker.has_art(control):
                painted = own(f"vl-{texture}")
                if paint(texture, painted):
                    text = _swap(text, control.window_id, painted)
                continue
            if not (control.is_root or control.style == _IMAGE) or not control.visible:
                continue
            pair = checker.art_pair(texture)
            if pair is not None and (_leaks(checker, control, below) or _covers_frame(checker, control, below)):
                panel = _crop(pair[1], control.states[0]).copy()
                panel[..., 3] = 255
                panel[_guides(pair[1])[top:top + height, left:left + width]] = 0
                write_texture(name, panel)
                text = _use_texture(text, control.window_id, name)
            elif pair is not None and checker.gradient is None and min(width, height) >= 90:
                prediction = checker.painter.compare(texture, control.states[0])
                if prediction is not None and prediction.changed.any() and prediction.trust >= 0.8:
                    pixels = _crop(pair[1], control.states[0]).copy()
                    pixels[prediction.changed] = prediction.pixels[prediction.changed]
                    write_texture(name, pixels)
                    text = _use_texture(text, control.window_id, name)
            below.append(control)
        data = game_updates.encodable(text).encode(UIDocument.encoding, "replace")
        write(relative, lambda path, data=data: path.write_bytes(data) and None)
    project.invalidate_changes()
    return changed


def can_copy(checker: "_Checker", relative: str) -> bool:
    """A janela pode vir com a arte da UI Violet, como ela é."""
    return bool(layout(checker, relative)) and all(name in checker.reference_art for name in textures(checker, relative))


def copy_window(checker: "_Checker", relative: str) -> list[str]:
    """A janela com a planta e a arte da UI Violet, em .dds próprios: as outras janelas não mudam."""
    from .ui_health import _controls

    project, changed, names = checker.project, [], {}
    for texture in sorted(textures(checker, relative)):
        data, root, number = checker.reference_art[texture].read_bytes(), f"violet-{Path(texture).stem}", 2
        name = f"{root}.dds"
        while (path := project.read_path(project.ui_dir / name)).is_file() and path.read_bytes() != data:
            name, number = f"{root}-{number}.dds", number + 1  # a pessoa editou a que já estava aqui
        if not path.is_file():
            project.write_from(name, checker.reference_art[texture])
            changed.append(name)
        names[texture] = name
    text = layout(checker, relative) or ""
    for control in _controls(text):
        if control.states and control.texture.lower() in names:
            text = _swap(text, control.window_id, names[control.texture.lower()])
    with tempfile.TemporaryDirectory() as folder:
        staged = Path(folder) / Path(relative).name
        staged.write_bytes(game_updates.encodable(text).encode(UIDocument.encoding, "replace"))
        project.write_from(relative, staged)
    project.invalidate_changes()
    return [*changed, relative]


def checker_size(checker: "_Checker", texture: str) -> tuple[int, int] | None:
    from .ui_health import _dds_size

    return _dds_size(checker.reference_art[texture])


def _fit(text: str, window_id: str, side: int) -> str:
    """Recorte do tamanho da textura (quadrada)."""
    from .ui_health import _controls

    control = next(item for item in _controls(text) if item.window_id == window_id)
    block = re.sub(r'(\bNorUV(?:Width|Height)\s*=\s*")[^"]*(")', rf"\g<1>{side}\g<2>", text[control.start:control.end])
    return text[:control.start] + block + text[control.end:]
