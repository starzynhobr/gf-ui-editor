"""Pinta arte da UI Violet no estilo de uma UI em degradê da mesma família de textura.

Numa UI em degradê a mesma cor da Violet vira muitas, mas não ao acaso: o degradê atravessa a janela,
então a cor depende da peça e do lugar dela na janela. As janelas que a UI já tem ensinam isso.
Cada cor da Violet aponta para um dos poucos degradês inteiros da UI ou para uma cor lisa; barras
(título, cabeçalho, botão) são reconhecidas pelo contorno e pintadas como uma peça só.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .repaint import _colors, _keys, _pictures, _theme_purple, largest
from .theme_engine import connected_components_4

Pixels = np.ndarray
Rect = tuple[int, int, int, int]
Load = Callable[[str], "tuple[Pixels, Pixels] | None"]

_GRID = 20  # a janela é medida numa grade de 20 x 20
_CELLS = _GRID * _GRID
_TITLE, _BAR, _SMALL = -1, -2, -3
_BUTTON = (560, 84, 20, 8)  # miolo do botão comum no main.dds da família
_TESTS = 6
_CLOSE = 40


@dataclass(frozen=True)
class Window:
    """Fundo de uma janela que a UI já desenhou."""

    name: str
    texture: str
    crop: Rect


@dataclass(frozen=True)
class Placement:
    """Recorte de uma textura e onde ele cai na janela (canto do recorte e tamanho da janela)."""

    crop: Rect
    box: Rect


def _shades(pixels: Pixels) -> np.ndarray:
    """Tom de cada pixel, juntando os quase iguais."""
    return (_keys(pixels) & np.uint32(0xFCFCFCFC)).astype(np.int64)


def _pieces(art: Pixels) -> np.ndarray:
    """Tom de cada pixel da Violet; barra em degradê vertical vira uma classe só."""
    kinds, values = _shades(art), art.astype(np.int16)
    height, width = kinds.shape
    red, tone, blue = values[..., 0], values[..., 1], values[..., 2]
    body = (values[..., 3] > 200) & (blue >= red) & (red >= tone - 3) & (blue - tone >= 3) & (largest(values[..., :3]) > 2)
    count, labels, stats = connected_components_4(body)
    for label in range(1, count + 1):
        left, top, wide, high, _area = stats[label]
        if not (10 <= high <= 32 and wide >= 14):
            continue
        area = slice(top, top + high), slice(left, left + wide)
        crop, own = values[area], labels[area] == label
        if own.sum() < 0.45 * high * wide:
            continue
        rows = np.array([np.median(crop[y][own[y]], 0) if own[y].any() else np.zeros(4) for y in range(high)])
        light = rows[:, :3].sum(1)
        same = own & (largest(np.abs(crop - rows[:, None])) <= 26)
        if same.sum() < 0.8 * own.sum() or light[1:4].mean() - light[-4:-1].mean() < 45:
            continue
        if (np.abs(np.diff(rows[:, :3], axis=0)).max(1) > 45).sum() > 1:
            continue
        if wide >= 60:  # o fim do degradê às vezes já é preto no meio da linha
            for y in range(high):
                columns = np.flatnonzero(own[y])
                if columns.size > 0.5 * wide:
                    line = slice(columns[0], columns[-1] + 1)
                    same[y, line] |= crop[y, line, :3].max(1) <= 40
        title = top <= 4 and height > 60 and wide > 0.6 * width
        kinds[area][same] = _TITLE if title else _SMALL if wide < 60 else _BAR
    return kinds


def _cells(height: int, width: int) -> np.ndarray:
    return (np.arange(height) * _GRID // height)[:, None] * _GRID + (np.arange(width) * _GRID // width)[None]


_Y, _X = np.mgrid[:_GRID, :_GRID] / (_GRID - 1.0)
_BASIS = np.stack([_X**i * _Y**j for i in range(6) for j in range(6 - i)], -1).reshape(_CELLS, -1)


def _surface(count: np.ndarray, mean: np.ndarray) -> np.ndarray:
    """Degradê liso que cobre a janela inteira, mesmo onde não houve exemplo."""
    weight = np.sqrt(np.minimum(count, 60))[:, None]
    calm = np.eye(_BASIS.shape[1]) * 0.3
    calm[0, 0] = 0
    known = _BASIS * weight
    return _BASIS @ np.linalg.solve(known.T @ known + calm, known.T @ (mean * weight))


def _agreeing(samples: list) -> list[np.ndarray]:
    """Grupos de janelas que pintam esta cor do mesmo jeito, do maior para o menor (média entre estilos desbota)."""
    mean = np.stack([total / np.maximum(count, 1)[:, None] for _, _, count, total in samples])
    seen = np.stack([count >= 3 for _, _, count, _ in samples])
    size = np.array([count.sum() for _, _, count, _ in samples])
    near = np.zeros((len(samples), len(samples)), bool)
    for index in range(len(samples)):
        both = seen & seen[index]
        shared = both.sum(1)
        distance = (largest(np.abs(mean - mean[index])) * both).sum(1) / np.maximum(shared, 1)
        near[index] = (shared >= 2) & (distance <= 30)
        near[index, index] = True
    left, groups = np.ones(len(samples), bool), []
    while left.any() and len(groups) < 4:
        best = int(((near & left).sum(1) * left + size / size.sum() * 0.5 * left).argmax())
        group = near[best] & left
        groups.append(np.flatnonzero(group))
        left &= ~group
    return groups


@dataclass(frozen=True)
class _Seen:
    """O que o pintor precisa saber da arte da Violet, igual em qualquer lugar da janela."""

    wanted: np.ndarray
    inverse: np.ndarray
    pictures: np.ndarray


def _look(art: Pixels) -> _Seen:
    wanted, inverse = np.unique(_pieces(art), return_inverse=True)
    return _Seen(wanted, inverse, _pictures(art))


class GradientPainter:
    def __init__(
        self, load: Load, windows: Callable[[], list[Window]], table: tuple[np.ndarray, np.ndarray] | None = None,
    ) -> None:
        self._load, self._windows = load, windows
        self._samples: dict[int, list] | None = None
        self._known: dict[str, tuple[Pixels, Pixels, Window]] = {}
        self._table = table
        self._placements: dict[str, dict[Placement, None]] = {}

    def _learn(self) -> dict[int, list]:
        if self._samples is not None:
            return self._samples
        self._samples = {}
        for window in self._windows():
            pair = self._load(window.texture)
            if pair is None:
                continue
            left, top, width, height = window.crop
            art, mine = (pixels[top:top + height, left:left + width] for pixels in pair)
            if art.shape != mine.shape or art.shape[:2] != (height, width):
                continue
            self._known[window.name] = art, mine, window
            drawn = art[..., 3] > 0
            kinds, inverse = np.unique(_pieces(art)[drawn], return_inverse=True)
            at, colors = inverse * _CELLS + _cells(height, width)[drawn], mine[drawn].astype(float)
            size = len(kinds) * _CELLS
            count = np.bincount(at, minlength=size).reshape(-1, _CELLS)
            total = np.stack([np.bincount(at, colors[:, i], minlength=size) for i in range(4)], -1).reshape(-1, _CELLS, 4)
            for index in np.flatnonzero(count.sum(1) >= 60):
                self._samples.setdefault(int(kinds[index]), []).append(
                    (window.name, (window.texture, window.crop), count[index].astype(np.float32), total[index].astype(np.float32))
                )
        return self._samples

    def _styles(self, skip: Window | None = None) -> tuple[np.ndarray, np.ndarray]:
        """Para cada tom da Violet, a cor em cada célula da janela. `skip` fica de fora, para a prova cega."""
        colors, whole = {}, []
        for kind, samples in self._learn().items():
            if skip is not None:
                samples = [item for item in samples if item[0] != skip.name and item[1] != (skip.texture, skip.crop)]
            if sum(item[2].sum() for item in samples) < 200:
                continue
            samples = sorted(samples, key=lambda item: -item[2].sum())[:60]
            for order, group in enumerate(_agreeing(samples)):
                count = sum(samples[index][2] for index in group)
                mean = sum(samples[index][3] for index in group) / np.maximum(count, 1)[:, None]
                if order == 0:
                    colors[kind] = count, mean
                if (count >= 3).mean() > 0.8 and kind != _TITLE:
                    whole.append((float(count.sum()), count, mean))
        styles: list[np.ndarray] = []
        for _, count, mean in sorted(whole, key=lambda item: -item[0]):
            surface, seen = _surface(count, mean), count >= 3
            smooth = np.abs(surface - mean)[seen].max(1).mean() <= 14
            if smooth and all(np.abs(surface - other).max(1).mean() > 14 for other in styles):
                styles.append(surface)
                if len(styles) >= 8:
                    break
        table: dict[int, np.ndarray] = {}
        for kind, (count, mean) in colors.items():
            seen = count >= 3
            weight = count * seen
            if kind == _TITLE:  # o título só muda ao longo da largura
                rows, amount = mean.reshape(_GRID, _GRID, 4)[:2], count.reshape(_GRID, _GRID)[:2, :, None]
                table[kind] = np.repeat(((rows * amount).sum(0) / np.maximum(amount.sum(0), 1))[None], _GRID, 0)
                continue
            total = max(float(weight.sum()), 1.0)
            flat = (mean * (weight + 1e-6)[:, None]).sum(0) / (weight + 1e-6).sum()
            flat_error = (np.abs(flat - mean).max(1) * weight).sum() / total
            errors = [(np.abs(style - mean).max(1) * weight).sum() / total for style in styles]
            best = int(np.argmin(errors)) if errors else -1
            if flat_error <= 8 or best < 0 or (errors[best] > 26 and seen.mean() <= 0.5 and flat_error < errors[best]):
                chosen = np.tile(flat, (_CELLS, 1))
            elif errors[best] > 26 and seen.mean() > 0.5:
                chosen = _surface(count, mean)
            else:
                chosen = styles[best]
            table[kind] = chosen.reshape(_GRID, _GRID, 4)
        main = self._load("main.dds")
        if main is not None:
            left, top, width, height = _BUTTON
            button = np.median(main[1][top:top + height, left:left + width].reshape(-1, 4), 0)
            table[_SMALL] = np.tile(button, (_CELLS, 1)).reshape(_GRID, _GRID, 4)
        for kind, other in ((_BAR, _TITLE), (_SMALL, _BAR)):
            if kind not in table and other in table:
                table[kind] = table[other]
        kinds = np.array(sorted(table), np.int64)
        return kinds, np.stack([table[int(kind)] for kind in kinds]) if len(kinds) else np.zeros((0, _GRID, _GRID, 4))

    def table(self) -> tuple[np.ndarray, np.ndarray]:
        """A cor de cada tom da Violet em cada parte da janela."""
        if self._table is None:
            self._table = self._styles()
        return self._table

    def _paint(
        self, art: Pixels, table: tuple[np.ndarray, np.ndarray], box: Rect | None = None, seen: "_Seen | None" = None,
    ) -> Pixels:
        kinds, colors = table
        if not len(kinds):
            return art.copy()
        seen = seen or _look(art)
        wanted, inverse = seen.wanted, seen.inverse
        at = np.minimum(np.searchsorted(kinds, wanted), len(kinds) - 1)
        strange = np.flatnonzero((kinds[at] != wanted) & (wanted >= 0))
        far = np.zeros(len(wanted), bool)
        if strange.size:
            palette = _colors(np.maximum(kinds, 0).astype(np.uint32)).astype(np.int32)
            shades = _colors(wanted[strange].astype(np.uint32)).astype(np.int32)
            for part in np.array_split(np.arange(strange.size), max(1, strange.size // 500)):
                distance = np.abs(shades[part][:, None] - palette[None]).sum(2) + (kinds < 0) * 9999
                at[strange[part]] = distance.argmin(1)
                far[strange[part]] = distance.min(1) > 40
        inverse = inverse.reshape(art.shape[:2])
        which = at[inverse]
        height, width = art.shape[:2]
        left, top, wide, high = box or (0, 0, width, height)
        y = np.clip((np.arange(height) + top + 0.5) * _GRID / high - 0.5, 0, _GRID - 1)[:, None]
        x = np.clip((np.arange(width) + left + 0.5) * _GRID / wide - 0.5, 0, _GRID - 1)[None]
        y0, x0 = y.astype(int), x.astype(int)
        y1, x1 = np.minimum(y0 + 1, _GRID - 1), np.minimum(x0 + 1, _GRID - 1)
        dy, dx = (y - y0)[..., None], (x - x0)[..., None]
        result = (
            colors[which, y0, x0] * (1 - dy) * (1 - dx) + colors[which, y1, x0] * dy * (1 - dx)
            + colors[which, y0, x1] * (1 - dy) * dx + colors[which, y1, x1] * dy * dx
        )
        result = np.clip(result.round(), 0, 255).astype(np.uint8)
        # cor viva que a UI nunca mostrou, ícone e foto ficam como são
        kept = (far[inverse] & ~_theme_purple(art)) | seen.pictures
        result[kept] = art[kept]
        result[art[..., 3] == 0] = 0
        return result

    def place(self, texture: str, placements: list[Placement]) -> None:
        """Avisa onde cada recorte da textura aparece, antes de pintar a textura."""
        self._placements.setdefault(texture, {}).update(dict.fromkeys(placements))

    def paint_crop(self, art: Pixels, box: Rect, seen: "_Seen | None" = None) -> Pixels:
        height, width = art.shape[:2]
        left, top, wide, high = box
        wide, high = max(wide, width), max(high, height)
        return self._paint(art, self.table(), (min(max(left, 0), wide - 1), min(max(top, 0), high - 1), wide, high), seen)

    def paint_all(self, texture: str, art: Pixels, over: Pixels | None = None) -> Pixels:
        """Textura inteira. `over`: a que já foi pintada antes, de que só os recortes avisados mudam."""
        result = over.copy() if over is not None and over.shape == art.shape else self.paint_crop(art, (0, 0, art.shape[1], art.shape[0]))
        looks: dict[Rect, _Seen] = {}  # o mesmo recorte aparece em várias janelas
        for item in sorted(self._placements.get(texture, ()), key=lambda item: -item.crop[2] * item.crop[3]):
            left, top, width, height = item.crop
            if left < 0 or top < 0 or width * height < 60:
                continue
            crop = art[top:top + height, left:left + width]
            if crop.shape[:2] == (height, width):
                if item.crop not in looks:
                    looks[item.crop] = _look(crop)
                result[top:top + height, left:left + width] = self.paint_crop(crop, item.box, looks[item.crop])
        return result

    def reliability(self) -> float:
        """Prova cega: pinta janelas que a UI já tem sem olhar para elas e mede quanto ficou próximo."""
        self._learn()
        names = sorted(self._known)
        if len(names) < 30:
            return 0.0
        scores = []
        for name in names[:: max(1, len(names) // _TESTS)][:_TESTS]:
            art, mine, window = self._known[name]
            painted, drawn = self._paint(art, self._styles(window)), art[..., 3] > 0
            scores.append(float((largest(np.abs(painted.astype(np.int16) - mine))[drawn] <= _CLOSE).mean()) if drawn.any() else 0.0)
        return sum(scores) / len(scores)
