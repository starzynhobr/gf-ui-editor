"""Estúdio de Temas para UIs da família da UI Violet: recolore o desenho do autor e pinta degradês.

O tema já sabe pintar a UI Violet. Como a UI do projeto desenha as mesmas peças nos mesmos lugares,
basta comparar: onde o desenho é o mesmo vale a cor que o tema deu à Violet, e no resto cada cor do
autor vira a cor que ela virou onde deu para comparar. A forma das peças continua a do autor.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cached_property
from pathlib import Path

import numpy as np

from . import gradient, pattern, repaint, theme_engine
from .xml_document import UIDocument

Pixels = np.ndarray
Rect = tuple[int, int, int, int]

_RELIABLE = 0.5
_SAME = 24
_MATCH = 0.55
_BAR_HEIGHT = 30
_TITLE_LIFT = 0.05
_POOL = ("main.dds", "uiobj01.dds", "uiobj02.dds")


def _read(path: Path | None) -> Pixels | None:
    decoded = theme_engine.read_dds_any(path) if path is not None and path.is_file() else None
    return decoded[1] if decoded is not None else None


def base_name(texture: str) -> str:
    """Textura da Violet de onde esta veio (`vl-` é arte pintada pelo Verificar UI)."""
    return texture[3:] if texture.startswith("vl-") else texture


def _is_ground(width: int, height: int) -> bool:
    """Fundo de janela, ou uma das faixas dele (o rodapé da Fama tem 36 de altura)."""
    return min(width, height) >= 40 or (width >= 200 and height >= 24)


def screens(ui_dir: Path) -> list[list]:
    """Controles de cada janela da pasta."""
    from .ui_health import _controls

    return [_controls(path.read_bytes().decode(UIDocument.encoding, "replace")) for path in sorted(ui_dir.glob("*.xml"))]


def window_crops(windows: list[list]) -> dict[str, list[tuple[Rect, Rect]]]:
    """Textura -> recortes grandes e o lugar de cada um na janela, do maior para o menor."""
    from .missing_windows import box_in, window_box

    crops: dict[str, dict[Rect, Rect]] = {}
    for controls in windows:
        if not controls:
            continue
        window = window_box(controls)
        if min(window[2:]) < 40:
            continue
        for control in controls:
            texture = control.texture.lower()
            if (
                control.states and control.visible and texture.endswith(".dds") and not texture.startswith(("slot", "map"))
                and control.states[0][2:] == control.rect[2:] and _is_ground(*control.rect[2:])
            ):
                left, top, width, height = control.states[0]
                x, y, wide, high = box_in(control.rect, window)
                # recorte que começa fora da textura (barra de baixo, escolha de personagem): vale a parte de dentro
                out_x, out_y = max(0, -left), max(0, -top)
                if _is_ground(width - out_x, height - out_y):
                    crop = left + out_x, top + out_y, width - out_x, height - out_y
                    crops.setdefault(texture, {}).setdefault(crop, (x + out_x, y + out_y, wide, high))
    return {
        texture: sorted(found.items(), key=lambda item: -item[0][2] * item[0][3]) for texture, found in crops.items()
    }


def button_rects(windows: list[list]) -> dict[str, list[Rect]]:
    """Textura -> todos os estados dos botões."""
    found: dict[str, set[Rect]] = {}
    for controls in windows:
        for control in controls:
            if len(control.states) >= 3 and control.visible:
                found.setdefault(control.texture.lower(), set()).update(control.states)
    return {texture: sorted(rects) for texture, rects in found.items()}


class FamilyStyler:
    """Pinta as texturas de um projeto (ou da própria Violet) com uma receita."""

    def __init__(self, recipe: dict, source: Callable[[str], Pixels | None], xml_dir: Path | None) -> None:
        self.recipe = recipe
        self.modern = recipe.get("family") or recipe
        self.source, self.xml_dir = source, xml_dir
        self._pairs: dict[str, tuple[Pixels, Pixels] | None] = {}
        self._arts: dict[str, Pixels | None] = {}
        self._alike: dict[str, np.ndarray] = {}
        self._themed: dict[str, Pixels] = {}
        self._tables: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._layouts: dict[tuple, tuple[np.ndarray, ...]] = {}
        self._orders: dict[tuple, tuple[list, dict]] = {}
        self.painter = repaint.Painter(self._pair)
        self.limit: tuple[int, int] | None = None  # (altura, largura): a prévia só pinta o canto que mostra

    def adopt(self, other: "FamilyStyler") -> None:
        """Aproveita o que outro pintor já aprendeu das mesmas texturas."""
        self._pairs, self._arts, self._alike, self.painter = other._pairs, other._arts, other._alike, other.painter
        self._layouts, self._orders = other._layouts, other._orders
        for name in ("flat", "_uv", "_screens", "_crops", "_buttons"):
            if name in other.__dict__:
                self.__dict__[name] = other.__dict__[name]

    def _cut(self, pixels: Pixels) -> Pixels:
        return np.ascontiguousarray(pixels[:self.limit[0], :self.limit[1]]) if self.limit else pixels

    def _art(self, texture: str) -> Pixels | None:
        name = base_name(texture)
        if name not in self._arts:
            self._arts[name] = _read(theme_engine.modern_base_dir() / name)
        return self._arts[name]

    def _pair(self, texture: str) -> tuple[Pixels, Pixels] | None:
        if texture not in self._pairs:
            art, mine = self._art(texture), self.source(texture)
            self._pairs[texture] = (art, mine) if art is not None and mine is not None else None
        return self._pairs[texture]

    @cached_property
    def flat(self) -> bool:
        """UI de cor lisa da família: dá para saber que cor é cada peça."""
        return self.painter.reliability() >= _RELIABLE

    @cached_property
    def _uv(self) -> dict:
        folder = theme_engine.modern_base_dir()
        return theme_engine.build_xml_uv_map(folder) if folder.is_dir() else {}

    @cached_property
    def _crops(self) -> dict[str, list[tuple[Rect, Rect]]]:
        return window_crops(self._screens)

    @cached_property
    def _buttons(self) -> dict[str, list[Rect]]:
        return button_rects(self._screens)

    @cached_property
    def _screens(self) -> list[list]:
        return screens(self.xml_dir) if self.xml_dir is not None and self.xml_dir.is_dir() else []

    def prepare(self) -> None:
        """Calcula de uma vez o que as texturas dividem, para poderem ser pintadas em paralelo."""
        _ = self._crops, self._buttons, self._uv
        if self.recipe.get("base_type") == "neutral_preserve" and self.flat:
            for name in _POOL:
                self._colors(name)

    def _violet_themed(self, texture: str, art: Pixels) -> Pixels:
        name = base_name(texture)
        if name not in self._themed:
            self._themed[name] = theme_engine.apply_theme(art, self.modern, self._uv.get(name))[0]
        return self._themed[name]

    def _compare(self, texture: str) -> tuple[Pixels, np.ndarray] | None:
        """A Violet com o tema e onde a UI tem o mesmo desenho que ela."""
        pair = self._pair(texture)
        if pair is None:
            return None
        art, mine = pair
        height, width = min(art.shape[0], mine.shape[0]), min(art.shape[1], mine.shape[1])
        if texture not in self._alike:  # não depende das cores do tema
            predicted, known = self.painter.paint(texture, art)
            close = np.abs(predicted[:height, :width].astype(np.int16) - mine[:height, :width]).max(2) <= _SAME
            self._alike[texture] = close & known[:height, :width]
        themed = self._violet_themed(texture, art)
        changed = (themed[:height, :width] != art[:height, :width]).any(2) & (art[:height, :width, 3] > 0)
        same = np.zeros(mine.shape[:2], bool)
        same[:height, :width] = self._alike[texture] & changed
        full = np.zeros_like(mine)
        full[:height, :width] = themed[:height, :width]
        return full, same & (mine[..., 3] > 0)

    def _colors(self, texture: str) -> tuple[np.ndarray, np.ndarray]:
        """Cor do autor -> cor do tema, onde o desenho é o mesmo."""
        if texture not in self._tables:
            compared, empty = self._compare(texture), np.zeros(0, np.uint32)
            if compared is None or not compared[1].any():
                self._tables[texture] = empty, empty
            else:
                themed, same = compared
                pairs = (repaint._keys(self._pairs[texture][1])[same].astype(np.uint64) << np.uint64(32)) | repaint._keys(themed)[same]
                unique, count = np.unique(pairs, return_counts=True)
                source = (unique >> np.uint64(32)).astype(np.uint32)
                target = (unique & np.uint64(0xFFFFFFFF)).astype(np.uint32)
                order = np.lexsort((-count, source))
                first = np.r_[True, source[order][1:] != source[order][:-1]]
                self._tables[texture] = source[order][first], target[order][first]
        return self._tables[texture]

    def recolor(self, texture: str, mine: Pixels) -> Pixels | None:
        """O desenho do autor com as cores do tema; None quando a UI não é de cor lisa desta família."""
        if not self.flat:
            area = self.theme_area(texture, mine)
            if area is None:
                return None
            # a cor do autor não diz que peça é: vale a peça da Violet, no contorno e na transparência dele
            result = mine.copy()
            result[area, :3] = _fit(self._violet_themed(texture, self._art(texture)), mine.shape)[area, :3]
            return result
        result, done = mine.copy(), mine[..., 3] == 0
        compared = self._compare(texture)
        if compared is not None and self._cut(compared[0]).shape == mine.shape:
            themed, same = (self._cut(part) for part in compared)
            same = same | self._bars(texture, mine, themed)
            result[same, :3] = themed[same, :3]
            done |= same
        art = self._art(texture)
        if art is not None:  # ícone igual ao da Violet, que o tema não muda: moeda, item, seta
            themed, art = _fit(self._violet_themed(texture, art), mine.shape), _fit(art, mine.shape)
            done |= (art == mine).all(2) & (themed == art).all(2)
        keys = repaint._keys(mine)
        done |= repaint._pictures(mine)
        for name in (texture,) if self.limit else dict.fromkeys((texture, *_POOL)):
            source, target = self._colors(name)
            if not source.size:
                continue
            at = np.minimum(np.searchsorted(source, keys), len(source) - 1)
            hit = (source[at] == keys) & ~done
            result[hit, :3] = repaint._colors(target[at[hit]])[:, :3]
            done |= hit
        return result

    def theme_area(self, texture: str, mine: Pixels) -> np.ndarray | None:
        """Pixels de fundo, barra e borda, sem ícone, numa UI da família que usa muitas cores."""
        art = self._art(texture)
        if art is None:
            return None
        themed, art = _fit(self._violet_themed(texture, art), mine.shape), _fit(art, mine.shape)
        ours = mine[..., 3] > 0
        if outline_match(art, mine) < _MATCH:
            return None
        return (themed != art).any(2) & ours & ~repaint._pictures(art)

    def _bars(self, texture: str, mine: Pixels, themed: Pixels) -> np.ndarray:
        """Miolo de botão, aba e título: a peça inteira recebe a pintura, senão o degradê sai salpicado."""
        found = np.zeros(mine.shape[:2], bool)
        art = self._art(texture)
        if art is None:
            return found
        art = _fit(art, mine.shape)
        inside = (art[..., 3] > 0) & (art[..., :3].max(2) > 18) & repaint._theme_purple(art)
        _count, labels, stats = theme_engine.connected_components_4(inside)
        for index in range(1, len(stats)):
            left, top, width, height, area = (int(value) for value in stats[index])
            if not (6 <= height <= _BAR_HEIGHT and width >= 12 and area >= 0.6 * width * height):
                continue
            box = slice(top, top + height), slice(left, left + width)
            piece = (labels[box] == index) & (mine[box][..., 3] > 0)
            if not piece.any():
                continue
            colors = mine[box][..., :3].astype(np.int16)
            fill = piece & (np.abs(colors - np.median(colors[piece], axis=0)).max(2) <= 40)
            if fill.sum() >= 0.6 * piece.sum():
                found[box] |= fill
        return found & (themed != art).any(2)

    def fill(self, texture: str, painted: Pixels) -> Pixels:
        """Degradê que atravessa cada janela e trama no fundo dela, por cima dos fundos já pintados."""
        setting, weave = self.recipe.get("fill"), self.recipe.get("pattern")
        crops = self._crops.get(texture)
        if not (isinstance(setting, dict) or isinstance(weave, dict)) or not crops:
            return painted
        stops, direction = (setting["stops"], setting.get("direction")) if setting else ([], None)
        art = self._art(texture)
        if art is not None:
            art = theme_engine.plain_name_columns(art)
        if art is None or texture not in self._orders:
            whole = art if art is not None else painted
            broken = {item[0]: _cut_through(whole, item[0]) for item in crops}
            order = sorted(crops, key=lambda item: (broken[item[0]], -item[0][2] * item[0][3])), broken
            if art is not None:
                self._orders[texture] = order
        else:
            order = self._orders[texture]
        crops, broken = order
        art = _fit(art, painted.shape) if art is not None else None
        surface = theme_engine.hex_to_rgb(self.modern["palette"]["main_surface"])
        level = float(theme_engine.rgb_to_oklab(surface[None])[0, 0])
        points = [[index / (len(stops) - 1), color] for index, color in enumerate(stops)]
        result, done = painted.copy(), np.zeros(painted.shape[:2], bool)
        for (left, top, width, height), (x, y, wide, high) in crops:
            full = width, height
            width, height = min(width, painted.shape[1] - left), min(height, painted.shape[0] - top)
            if width <= 0 or height <= 0:
                continue
            area = slice(top, top + height), slice(left, left + width)
            target = result[area]
            # pedaço de um fundo já pintado fica como está
            if target.shape[:2] != (height, width) or done[area].mean() > 0.5:
                continue
            title = np.zeros((height, width), bool)
            if art is not None and art.shape == painted.shape:
                # onde fica cada peça não depende das cores: trocar a cor na prévia aproveita
                place = texture, left, top, width, height, y
                if place not in self._layouts:
                    pieces = gradient._pieces(art[area])
                    title = _whole_title(pieces == gradient._TITLE, art[area])
                    title[:max(0, 30 - y)] |= pieces[:max(0, 30 - y)] == gradient._BAR  # janela montada em faixas
                    ground = repaint._theme_purple(art[area]) & (pieces >= 0) & ~_recessed(art[area])
                    self._layouts[place] = title, ground
                title, ground = self._layouts[place]
            else:
                ground = np.zeros((height, width), bool)
                for name in ("main_surface", "secondary_surface", "elevated_surface", "outer_trim"):
                    color = theme_engine.hex_to_rgb(self.modern["palette"][name])
                    ground |= np.abs(target[..., :3].astype(np.float32) - color).max(2) <= 10
            mask = (ground | title if setting else ground) & (target[..., 3] > 0) & ~done[area]
            for bx, by, bw, bh in self._buttons.get(texture, ()) if broken[left, top, *full] else ():
                x0, y0, x1, y1 = bx - left, by - top, bx - left + bw, by - top + bh
                inside = x0 >= 0 and y0 >= 0 and x1 <= width and y1 <= height
                if not inside and x0 < width and y0 < height and x1 > 0 and y1 > 0:
                    mask[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = False  # a beirada do recorte corta o botão
            if not mask.any():
                continue
            lab = theme_engine.rgb_to_oklab(target[mask][:, :3].astype(np.float32))
            if setting:
                across = (np.arange(width) + x + 0.5)[None] / max(wide, width)
                down = (np.arange(height) + y + 0.5)[:, None] / max(high, height)
                along = {"horizontal": across + 0 * down, "vertical": down + 0 * across}.get(direction, (across * 2 + down) / 3)
                relief = lab[:, 0] - level
                lab = theme_engine.rgb_to_oklab(theme_engine.sample_gradient_oklab(points, np.clip(along, 0, 1)[mask]))
                lab[:, 0] += np.where(title[mask], _TITLE_LIFT, np.clip(relief, -0.12, 0.12))
            if weave:
                same_art = art is not None and art.shape == painted.shape
                woven = ground & ~title & ~pattern.tables(art[area] if same_art else target)
                rows, columns = np.nonzero(mask)
                lab[:, 0] += np.where(woven[mask], pattern.lightness(weave, columns + x, rows + y), 0)
            lab[:, 0] = np.clip(lab[:, 0], 0, 1)
            colors = target[mask]
            colors[:, :3] = np.clip(np.round(theme_engine.oklab_to_rgb(lab)), 0, 255).astype(np.uint8)
            target[mask] = colors
            done[area] = True
        return result


def _fit(art: Pixels, shape: tuple[int, ...]) -> Pixels:
    """A textura da Violet no tamanho da textura da UI; o que falta fica transparente."""
    if art.shape == shape:
        return art
    result = np.zeros(shape, art.dtype)
    height, width = min(art.shape[0], shape[0]), min(art.shape[1], shape[1])
    result[:height, :width] = art[:height, :width]
    return result


def _cut_through(art: Pixels, crop: Rect) -> int:
    """0 = janela inteira; 1 e 2 = o recorte passa pelo meio de peças.

    A UI Violet ainda traz janelas abandonadas (Shop2, Untitled…) que apontam para o meio das atuais.
    """
    left, top, width, height = crop
    right, bottom = min(left + width, art.shape[1]), min(top + height, art.shape[0])
    if right <= left or bottom <= top:
        return 2
    rows, columns, worst = slice(top, bottom), slice(left, right), 0.0
    sides = (
        (left, art[rows, left], art[rows, left - 1]),
        (right < art.shape[1], art[rows, right - 1], art[rows, min(right, art.shape[1] - 1)]),
        (top, art[top, columns], art[top - 1, columns]),
        (bottom < art.shape[0], art[bottom - 1, columns], art[min(bottom, art.shape[0] - 1), columns]),
    )
    for inside, own, beyond in sides:
        if inside:
            same = np.abs(own.astype(np.int16) - beyond).max(1) <= 3
            worst = max(worst, float((same & (own[:, 3] > 0) & (own[:, :3].max(1) > 18)).mean()))
    return 2 if worst > 0.9 else int(worst > 0.6)


def outline_match(art: Pixels, mine: Pixels) -> float:
    """Quanto dos contornos pretos da Violet também separa peças nesta textura."""
    line = (art[..., :3].max(2) <= 8) & (art[..., 3] > 250)
    tone = mine[..., :3].astype(np.int16).sum(2)
    step = np.zeros(tone.shape, bool)
    for axis in (0, 1):
        change = np.abs(np.diff(tone, axis=axis)) > 30
        front, back = (slice(None, -1), slice(None)), (slice(1, None), slice(None))
        front, back = (front, back) if axis == 0 else (front[::-1], back[::-1])
        step[front] |= change
        step[back] |= change
    return float(step[line].mean()) if line.any() else 0.0


def _whole_title(title: np.ndarray, art: Pixels) -> np.ndarray:
    """A barra de título até as pontas: na do minimapa a Violet tem um esfumado que não parece barra."""
    rows = title.mean(1) > 0.6
    if not rows.any():
        return title
    body = (art[..., 3] > 200) & (art[..., :3].max(2) > 2) & repaint._theme_purple(art) & rows[:, None]
    _count, labels, _stats = theme_engine.connected_components_4(title | body)
    touching = np.unique(labels[title])
    return title | (np.isin(labels, touching[touching > 0]) & body)


def _recessed(art: Pixels) -> np.ndarray:
    """Slot e campo de texto da Violet: roxo bem saturado, continuam na cor lisa do tema."""
    values = art[..., :3].astype(np.int16)
    high = values.max(2)
    return (high - values.min(2)) >= 0.9 * np.maximum(high, 1)
