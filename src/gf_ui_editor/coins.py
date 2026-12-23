"""Caixa do ouro das UIs antigas: feita para 99999, corta o 999999 do servidor atual.

A caixinha e as moedas são pintadas no fundo da janela. As UIs da família da UI Violet nasceram da
mesma planta, então a caixa antiga está sempre no mesmo ponto; só conta quando a arte confirma.
A correção estica a caixa da própria UI e empurra em bloco o resto da linha, como a UI Violet fez.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

OLD_WIDTH, HEIGHT = 37, 16
_TAIL = 78  # do fim da caixa do ouro ao fim da moeda de bronze
_CUT = 10  # coluna do miolo que se repete para esticar
_SAME = 14
_PLAIN = 24  # até aqui o pixel é fundo, não peça
Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class Row:
    ground: str  # controle que desenha o fundo
    left: int  # caixa antiga, na janela
    top: int
    new_left: int
    new_width: int
    field: str  # controle do ouro
    moves: tuple[tuple[str, Rect], ...] = ()  # lugares da UI Violet

    @property
    def push(self) -> int:
        return self.new_left + self.new_width - self.left - OLD_WIDTH


ROWS: dict[str, tuple[Row, ...]] = {
    "inventory.xml": (Row("1002", 7, 141, 3, 41, "4001"),),
    "auctionbuy.xml": (Row("1", 168, 433, 163, 42, "3310"),),
    "auctionsell.xml": (
        Row("1", 168, 433, 163, 42, "3310"),
        Row("1", 17, 203, 14, 40, "6110", (("6110", (16, 205, 37, 12)),)),
    ),
    "mailsend.xml": (Row("1", 83, 339, 83, 49, "3200", (
        ("3200", (87, 341, 38, 12)), ("3201", (148, 341, 13, 12)), ("3202", (181, 341, 13, 12)),
    )),),
    "mailread.xml": (Row("1", 49, 345, 49, 47, "3200", (
        ("3200", (79, 349, 10, 10)), ("3201", (114, 349, 10, 10)), ("3202", (146, 349, 10, 10)),
        ("2010", (184, 344, 64, 18)),
    )),),
    "tradeui.xml": (
        Row("5101", 6, 82, 6, 52, "5002", (("5002", (10, 84, 40, 13)), ("5003", (75, 84, 12, 13)), ("5004", (107, 84, 12, 13)))),
        Row("5101", 6, 163, 6, 52, "5102", (("5102", (10, 165, 40, 13)), ("5103", (75, 165, 12, 13)), ("5104", (107, 165, 12, 13)))),
    ),
}

# Coluna de preço do leilão: a caixa cabe, mas a moeda de ouro fica cedo demais. Ouro e prata são
# controles soltos por cima da tira, então basta andar com eles.
_PRICE_WINDOWS = ("auctionbuy.xml", "auctionsell.xml")
_PRICE_BAR = (365, 97)  # esquerda e largura da tira antiga
_PRICE_COLUMNS = {399: 404, 424: 426}
# "Organizar" não cabe no botão antigo da mochila.
_SORT, _SORT_OLD, _SORT_NEW, _SORT_LIKE = "7000", (131, 142, 31, 14), (131, 142, 70, 16), "5002"


def _name(relative: str) -> str:
    return Path(relative).name.lower()


def has_old_box(pixels: np.ndarray, left: int, top: int) -> bool:
    """A caixa antiga, inteira, neste ponto da arte."""
    right, bottom = left + OLD_WIDTH - 1, top + HEIGHT - 1
    if left < 1 or top < 0 or right + 1 + _TAIL >= pixels.shape[1] or bottom >= pixels.shape[0]:
        return False
    art = pixels.astype(int)
    border = art[top, left + OLD_WIDTH // 2]

    def same(area: np.ndarray) -> np.ndarray:
        return np.abs(area - border).max(-1) < _SAME

    middle = top + HEIGHT // 2
    return bool(
        same(art[top, left + 2:right - 1]).all() and same(art[bottom, left + 2:right - 1]).all()
        and same(art[top + 2:bottom - 1, left]).all() and same(art[top + 2:bottom - 1, right]).all()
        and not same(art[middle, left + 1]) and not same(art[middle, left - 1])
    )


def old_rows(relative: str, controls, art) -> list[tuple[Row, object]]:
    """Linhas ainda com a caixa antiga e o controle do fundo; `art(textura)` devolve os pixels ou None."""
    found = []
    for row in ROWS.get(_name(relative), ()):
        ground = next((item for item in controls if item.window_id == row.ground and item.states), None)
        if ground is None or ground.states[0][2:] != ground.rect[2:]:
            continue
        pixels = art(ground.texture.lower())
        left, top, width, height = ground.states[0]
        if pixels is None or left < 0 or top < 0:
            continue
        # A janela raiz desenha a partir do canto; os outros fundos, do lugar deles.
        x, y = (0, 0) if ground.is_root else ground.rect[:2]
        if has_old_box(pixels[top:top + height, left:left + width], row.left - x, row.top - y):
            found.append((row, ground))
    return found


def old_prices(relative: str, controls) -> dict[str, Rect]:
    """Textos e moedas da coluna de preço do leilão e o lugar novo de cada um."""
    if _name(relative) not in _PRICE_WINDOWS:
        return {}
    bars = [item.rect for item in controls if (item.rect[0], item.rect[2]) == _PRICE_BAR and item.rect[3] == HEIGHT]
    return {
        item.window_id: (_PRICE_COLUMNS[item.rect[0]], *item.rect[1:])
        for item in controls
        if item.rect[0] in _PRICE_COLUMNS and max(item.rect[2:]) <= 10
        and any(top <= item.rect[1] < top + HEIGHT for _left, top, _width, _height in bars)
    }


def old_sort_button(relative: str, controls):
    """O botão Organizar antigo e o botão da mochila que empresta a arte; None se já cabe."""
    if _name(relative) != "inventory.xml":
        return None
    known = {item.window_id: item for item in controls}
    button, like = known.get(_SORT), known.get(_SORT_LIKE)
    if button is None or like is None or button.rect != _SORT_OLD or len(like.states) != 4 or like.style != button.style:
        return None
    return button, like, _SORT_NEW


def widen(pixels: np.ndarray, row: Row, x: int = 0, y: int = 0) -> np.ndarray:
    """Fundo com a caixa esticada; `x` e `y` são o canto deste fundo na janela."""
    result = pixels.copy()
    lines = slice(row.top - y, row.top - y + HEIGHT)
    left = row.left - x
    right = left + OLD_WIDTH
    if row.push:
        # Num degradê, o fundo entre as peças segue o do lugar novo; as peças vão como são.
        tail = pixels[lines, right:right + _TAIL].astype(float)
        first, last = pixels[lines, left - 1].astype(float), pixels[lines, right + _TAIL].astype(float)
        slope = (last - first) / (OLD_WIDTH + _TAIL + 1)
        columns = np.arange(OLD_WIDTH + 1, OLD_WIDTH + 1 + _TAIL)[None, :, None]
        plain = np.abs(tail - (first[:, None] + slope[:, None] * columns)).max(-1, keepdims=True) < _PLAIN
        moved = np.where(plain, tail + slope[:, None] * row.push, tail)
        result[lines, right + row.push:right + row.push + _TAIL] = np.clip(np.round(moved), 0, 255).astype(pixels.dtype)
    box = pixels[lines, left:right]
    extra = np.repeat(box[:, _CUT:_CUT + 1], row.new_width - OLD_WIDTH, axis=1)
    result[lines, row.new_left - x:row.new_left - x + row.new_width] = np.concatenate([box[:, :_CUT], extra, box[:, _CUT:]], axis=1)
    return result
