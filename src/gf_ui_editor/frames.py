"""Moldura da janela tirada das que a UI já tem.

A UI Violet desenha toda janela com a mesma silhueta: cantos cortados e uma barra de título fechada
por uma linha preta. Há UIs que trocam isso por outra moldura (contorno colorido, cantos retos, fundo
com trama), e pintar cor por cor nunca a recria. Aqui a moldura é medida nas janelas originais da UI
e montada em volta das novas, em nove partes: cantos inteiros, lados e título esticados, trama repetida.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

import numpy as np

from .theme_engine import connected_components_4

Pixels = np.ndarray
Rect = tuple[int, int, int, int]
Pair = tuple[Pixels, Pixels]

_CORNER = 8
_MAX_SIDE = 6
_TITLE = range(16, 31)  # linhas em que o título pode acabar
_CLOSE, _OTHER = 24, 60
_MIN_DONORS = 3
_MAX_PERIOD = 16
_REPEATS = 0.85  # parte do fundo que a trama precisa refazer


@dataclass(frozen=True)
class Frame:
    top: Pixels  # título: cantos de _CORNER colunas e uma coluna de meio
    left: Pixels  # uma linha
    right: Pixels
    bottom: Pixels  # cantos de _CORNER colunas e uma coluna de meio
    tile: Pixels | None  # trama do fundo, alinhada ao canto da janela


def _median(pixels: Pixels, axis: int) -> Pixels:
    return np.median(pixels, axis=axis).astype(np.uint8)


def _near(first: Pixels, second: Pixels, limit: int) -> np.ndarray:
    return np.abs(first.astype(np.int16) - second).max(-1) <= limit


def silhouette(art: Pixels) -> tuple[Rect, int] | None:
    """Caixa da janela dentro do recorte e altura do título, se for a silhueta da Violet."""
    drawn = art[..., 3] > 0
    rows, columns = np.flatnonzero(drawn.any(1)), np.flatnonzero(drawn.any(0))
    if not rows.size or not columns.size:
        return None
    top, left = int(rows[0]), int(columns[0])
    height, width = int(rows[-1]) - top + 1, int(columns[-1]) - left + 1
    if width < 60 or height < 60:
        return None
    window = art[top:top + height, left:left + width]
    corners = window[[0, 0, -1, -1], [0, -1, 0, -1], 3]
    middle = _median(window[:, width // 3:2 * width // 3], 1)
    dark = (middle[:, :3].max(1) <= 40) & (middle[:, 3] > 250)
    black = (middle[:, :3].max(1) <= 8) & (middle[:, 3] > 250)
    if corners.any() or not black[0] or dark[1:4].any():
        return None
    title = next((row + 1 for row in _TITLE if black[row] and not dark[row + 1]), None)
    return None if title is None else ((left, top, width, height), title)


def _uniform(lines: Pixels, limit: int) -> int:
    """Quantas linhas seguidas, a partir da primeira, têm uma cor só."""
    for index, line in enumerate(lines[:limit]):
        if _near(line, _median(line, 0), 8).mean() < 0.95:
            return index
    return min(limit, len(lines))


def _body(art: Pixels, side: int) -> np.ndarray:
    """Fundo em volta dos painéis: a cor dominante junto da base, ligada até ela."""
    height, width = art.shape[:2]
    strip = art[height - side - 3:height - side, _CORNER:width - _CORNER].reshape(-1, 4)
    colors, count = np.unique(strip, axis=0, return_counts=True)
    same = (art == colors[count.argmax()]).all(-1)
    labels = connected_components_4(same)[1]
    touching = np.unique(labels[height - side - 3:height - side])
    return same & np.isin(labels, touching[touching > 0])


def _tile(mine: Pixels, body: np.ndarray) -> Pixels | None:
    """O menor quadrado que, repetido, refaz o fundo da UI."""
    ys, xs = np.nonzero(body)
    if ys.size < 400:
        return None
    colors, index, count = np.unique(mine[ys, xs], axis=0, return_inverse=True, return_counts=True)
    index = index.ravel()
    common = np.flatnonzero(count >= 0.01 * ys.size)  # sombra e canto de painel não são trama
    if not common.size or count[common].sum() < _REPEATS * ys.size:
        return None
    for period in range(1, _MAX_PERIOD + 1):
        cell = (ys % period) * period + xs % period
        votes = np.zeros((period * period, len(colors)), np.int64)
        np.add.at(votes, (cell, index), 1)
        if (votes.sum(1) > 0).all() and votes.max(1).sum() >= _REPEATS * ys.size:
            return colors[votes.argmax(1)].reshape(period, period, 4)
    return None


def measure(art: Pixels, mine: Pixels) -> Frame | None:
    """A moldura que a UI desenhou nesta janela."""
    found = silhouette(art)
    if found is None:
        return None
    (left, top, width, height), title = found
    art, mine = art[top:top + height, left:left + width], mine[top:top + height, left:left + width]
    middle = slice(width // 3, 2 * width // 3)
    rows = slice(height // 2, height - 2 * _CORNER)
    west = _uniform(mine[rows].swapaxes(0, 1), _MAX_SIDE)
    east = _uniform(mine[rows].swapaxes(0, 1)[::-1], _MAX_SIDE)
    south = _uniform(mine[::-1][:, middle], _MAX_SIDE)
    if min(west, east, south) < 1 or _uniform(mine[:title, middle], title) < title:
        return None
    title += _uniform(mine[title:, middle], 1)

    def band(lines: Pixels) -> Pixels:
        return np.concatenate([lines[:, :_CORNER], _median(lines[:, middle], 1)[:, None], lines[:, -_CORNER:]], 1)

    side = max(west, east, south)
    inside = _body(art, side)
    inside[:title + 2] = inside[height - side:] = False  # só a trama, sem o contorno
    inside[:, :side] = inside[:, width - side:] = False
    return Frame(
        band(mine[:title]), _median(mine[rows, :west], 0), _median(mine[rows, width - east:], 0),
        band(mine[height - south:]), _tile(mine, inside),
    )


def _parts(first: Frame, second: Frame) -> list[tuple[Pixels, Pixels]]:
    """Os lados das duas, contados de fora para dentro: numa delas um painel pode encostar na borda."""
    top = min(len(first.top), len(second.top))
    west, east = min(len(first.left), len(second.left)), min(len(first.right), len(second.right))
    south = min(len(first.bottom), len(second.bottom))
    return [
        (first.top[:top], second.top[:top]), (first.left[:west], second.left[:west]),
        (first.right[-east:], second.right[-east:]), (first.bottom[-south:], second.bottom[-south:]),
    ]


def _alike(first: Frame, second: Frame) -> bool:
    return all(_near(a, b, _CLOSE).mean() >= 0.9 for a, b in _parts(first, second))


def learn(windows: Iterable[tuple[str, Rect]], load: Callable[[str], Pair | None], paint: Callable[[str, Pixels], Pixels]) -> Frame | None:
    """A moldura que a maioria das janelas da UI usa, ou None se pintar as cores já a recria."""
    frames: list[tuple[Frame, Pixels, Rect, str]] = []
    for texture, (left, top, width, height) in dict.fromkeys(windows):
        pair = load(texture)
        if pair is None:
            continue
        art, mine = (side[top:top + height, left:left + width] for side in pair)
        if art.shape != mine.shape or art.shape[:2] != (height, width):
            continue
        frame = measure(art, mine)
        if frame is not None:
            frames.append((frame, art, (left, top, width, height), texture))
    groups = [[other for other in frames if _alike(frame[0], other[0])] for frame in frames]
    best = max(groups, key=len, default=[])
    if len(best) < _MIN_DONORS or 2 * len(best) <= len(frames):
        return None
    wrong = []
    for frame, art, _rect, texture in best[:_MIN_DONORS]:
        painted = measure(art, paint(texture, art))
        wrong.append(1.0 if painted is None else _difference(frame, painted))
    if np.median(wrong) < 0.25:
        return None
    best.sort(key=lambda item: (item[0].tile is None, len(item[0].left) + len(item[0].right) + len(item[0].bottom)))
    return best[0][0]


def _difference(first: Frame, second: Frame) -> float:
    """Parte da moldura (cantos, lados e base) em outra cor."""
    return float(np.mean([1 - _near(a, b, _OTHER).mean() for a, b in _parts(first, second)]))


def _band(parts: Pixels, width: int) -> Pixels:
    middle = np.repeat(parts[:, _CORNER:_CORNER + 1], width - 2 * _CORNER, 1)
    return np.concatenate([parts[:, :_CORNER], middle, parts[:, -_CORNER:]], 1)


def apply(frame: Frame, art: Pixels, pixels: Pixels) -> bool:
    """Põe a moldura no recorte já pintado (`pixels`, no lugar). O que está desenhado no título fica."""
    found = silhouette(art)
    if found is None:
        return False
    (left, top, width, height), title = found
    area = slice(top, top + height), slice(left, left + width)
    art, target = art[area], pixels[area]
    side = max(len(frame.left), len(frame.right), len(frame.bottom))
    if frame.tile is not None:
        ys, xs = np.nonzero(_body(art, side))
        period = len(frame.tile)
        target[ys, xs] = frame.tile[ys % period, xs % period]
    middle = _median(art[:title, width // 3:2 * width // 3], 1)[:, None]
    drawing = ~_near(art[:title], middle, _CLOSE)
    drawing[:, :_CORNER + 4] = drawing[:, -_CORNER - 4:] = False
    drawing[[0, -1]] = False
    kept = target[:title][drawing].copy()
    target[:, :len(frame.left)] = frame.left
    target[:, width - len(frame.right):] = frame.right
    target[height - len(frame.bottom):] = _band(frame.bottom, width)
    target[:len(frame.top)] = _band(frame.top, width)
    target[:title][drawing] = kept
    return True
