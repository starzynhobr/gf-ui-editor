"""Caixa do ouro das UIs antigas: feita para 99999, corta o 999999 do servidor atual.

A caixinha e as moedas são pintadas no fundo da janela. As UIs da família da UI Violet nasceram da
mesma planta, então a caixa antiga está sempre no mesmo ponto; só conta quando a arte confirma.
A correção estica a caixa da própria UI e empurra em bloco o resto da linha, como a UI Violet fez.

Três jeitos, do mais fiel ao mais garantido:
1. a caixa no ponto de sempre, ou alguns pixels ao lado: estica a arte da UI;
2. sem espaço à esquerda (há uma moldura em volta): cresce para a direita e leva a moldura junto;
3. caixa estreita que não se reconhece: a faixa inteira da UI Violet, pintada nas cores da UI.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

OLD_WIDTH, HEIGHT = 37, 16
_TAIL = 78  # do fim da caixa do ouro ao fim da moeda de bronze
_CUT = 10  # coluna do miolo que se repete para esticar
_SAME = 14
_NARROW = (12, 36)  # miolo de caixa em que seis dígitos não cabem
_PLAIN = 24  # até aqui o pixel é fundo, não peça
_REACH = 6  # quanto a faixa pode estar fora do lugar de sempre
_BAND = 14  # linhas a mais, para cima e para baixo, que uma moldura em volta pode ocupar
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


@dataclass
class Plan:
    """O que mudar na janela: fundos redesenhados, controles que andam e o botão Organizar."""

    fields: list[str] = field(default_factory=list)
    grounds: dict[str, tuple[object, np.ndarray]] = field(default_factory=dict)
    places: dict[str, Rect] = field(default_factory=dict)
    sort: tuple[object, object, Rect] | None = None


def _constant(art: np.ndarray, top: int, bottom: int, left: int, right: int) -> bool:
    """Em cada linha, nada muda de uma coluna para a outra: dá para tirar ou repetir colunas ali."""
    area = art[top:bottom, left:right].astype(int)
    return area.shape[1] > 0 and bool((np.abs(area - area[:, :1]).max(-1) < _SAME).all())


def stretch(art: np.ndarray, top: int, bottom: int, cut: int, start: int, count: int) -> tuple[np.ndarray, int, int, int] | None:
    """Repete a coluna `cut` e empurra o que está à direita até um trecho liso depois de `start`.

    A faixa cresce em altura até pegar inteira a moldura em volta. Devolve o fundo, a faixa e onde
    o empurrão acaba; None se não há espaço.
    """
    height, width = art.shape[:2]
    low, high = top, bottom
    while True:
        end = next((x for x in range(start, width - count) if _constant(art, low, high, x, x + count + 1)), None)
        if end is None:
            return None
        before = low, high
        while low > 0 and not _constant(art, low - 1, low, cut, end + count + 1):
            low -= 1
        while high < height and not _constant(art, high, high + 1, cut, end + count + 1):
            high += 1
        if top - low > _BAND or high - bottom > _BAND:
            return None
        if (low, high) == before:
            break
    result = art.copy()
    lines = art[low:high]
    result[low:high] = np.concatenate(
        [lines[:, :cut + 1], np.repeat(lines[:, cut:cut + 1], count, axis=1), lines[:, cut + 1:end], lines[:, end + count:]], axis=1
    )
    return result, low, high, end


def _inner_width(art: np.ndarray, x: int, y: int) -> int:
    """Largura do trecho de cor lisa em volta do ponto: o miolo da caixa, ou muito mais se não há caixa."""
    if not (0 <= y < art.shape[0] and 0 <= x < art.shape[1]):
        return 0
    # Compara com a coluna vizinha: o sombreado de dentro da caixa muda aos poucos, a borda não.
    joined = np.abs(np.diff(art[y].astype(int), axis=0)).max(-1) < _PLAIN
    left = right = x
    while left > 0 and joined[left - 1]:
        left -= 1
    while right < len(joined) and joined[right]:
        right += 1
    return right - left + 1


def _moved(rect: Rect, dx: int, dy: int = 0) -> Rect:
    return rect[0] + dx, rect[1] + dy, rect[2], rect[3]


def _grow(plan: Plan, row: Row, ground, art: np.ndarray, corner: tuple[int, int], controls) -> np.ndarray | None:
    """Alarga a caixa que está fora do lugar de sempre; None se não há como sem estragar o desenho."""
    left, top = row.left - corner[0], row.top - corner[1]
    gain, end = row.left - row.new_left, left + OLD_WIDTH + _TAIL
    room = left - gain - 1 >= 0 and _constant(art, top, top + HEIGHT, left - gain - 1, left)
    if room and (not row.push or _constant(art, top, top + HEIGHT, end, end + row.push + 1)):
        plan.places.update(row.moves)
        return widen(art, row, *corner)
    count = row.new_width - OLD_WIDTH
    found = stretch(art, top, top + HEIGHT, left + _CUT, end, count)
    if found is None:
        return None
    result, low, high, stop = found
    for item in controls:
        x, y = item.rect[0] - corner[0], item.rect[1] - corner[1]
        if item is not ground and not item.is_root and low <= y < high and left + _CUT < x < stop:
            plan.places[item.window_id] = _moved(item.rect, count)
    return result


def plan(
    relative: str, controls, art: Callable[[str], np.ndarray | None],
    component: Callable[[Row, Rect], tuple[np.ndarray, dict[str, Rect]] | None] | None = None,
) -> Plan:
    """`art(textura)` devolve os pixels; `component(linha, área)`, a faixa da UI Violet nas cores da UI
    e o lugar dos controles dela."""
    result, known = Plan(places=old_prices(relative, controls)), {item.window_id: item for item in controls}
    result.fields += result.places
    for row in ROWS.get(_name(relative), ()):
        ground, number = known.get(row.ground), known.get(row.field)
        if ground is None or not ground.states or ground.states[0][2:] != ground.rect[2:]:
            continue
        if row.ground in result.grounds:
            pixels = result.grounds[row.ground][1]
        else:
            whole = art(ground.texture.lower())
            left, top, width, height = ground.states[0]
            if whole is None or left < 0 or top < 0:
                continue
            pixels = whole[top:top + height, left:left + width]
        # A janela raiz desenha a partir do canto; os outros fundos, do lugar deles.
        corner = (0, 0) if ground.is_root else ground.rect[:2]
        x, y = row.left - corner[0], row.top - corner[1]
        drawn = None
        if has_old_box(pixels, x, y):
            result.places.update(row.moves)
            drawn = widen(pixels, row, *corner)
        elif number is not None:
            shifts = sorted(
                ((dx, dy) for dx in range(-_REACH, _REACH + 1) for dy in range(-_REACH, _REACH + 1)), key=lambda shift: sum(map(abs, shift))
            )
            shift = next((
                (dx, dy) for dx, dy in shifts
                if has_old_box(pixels, x + dx, y + dy)
                and 0 <= number.rect[0] - row.left - dx < OLD_WIDTH and 0 <= number.rect[1] - row.top - dy < HEIGHT
            ), None)
            if shift is not None:
                dx, dy = shift
                drawn = _grow(result, replace(
                    row, left=row.left + dx, top=row.top + dy, new_left=row.new_left + dx,
                    moves=tuple((key, _moved(rect, dx, dy)) for key, rect in row.moves),
                ), ground, pixels, corner, controls)
            if drawn is None and component is not None:
                middle = min(max(number.rect[1], row.top + 2), row.top + HEIGHT - 3) - corner[1]
                inner = _inner_width(pixels, row.left + OLD_WIDTH // 2 - corner[0], middle)
                area = (row.new_left, row.top, row.push + row.left + OLD_WIDTH + _TAIL - row.new_left, HEIGHT)
                if shift is not None or _NARROW[0] <= inner < min(_NARROW[1], row.new_width - 4):
                    made = component(row, area)
                    if made is not None:
                        drawn = pixels.copy()
                        ax, ay = area[0] - corner[0], area[1] - corner[1]
                        drawn[ay:ay + area[3], ax:ax + area[2]] = made[0]
                        result.places.update({key: rect for key, rect in made[1].items() if key in known})
        if drawn is not None:
            result.grounds[row.ground] = ground, drawn
            result.fields.append(row.field)
    _plan_sort(result, relative, controls, art)
    return result


def _plan_sort(result: Plan, relative: str, controls, art) -> None:
    """O botão Organizar antigo passa a caber no texto, no lugar de sempre ou onde o autor o pôs."""
    if _name(relative) != "inventory.xml":
        return
    known = {item.window_id: item for item in controls}
    button, like = known.get(_SORT), known.get(_SORT_LIKE)
    if button is None or like is None or button.rect[2] != _SORT_OLD[2] or len(like.states) != 4 or like.style != button.style:
        return
    rect = _SORT_NEW
    if button.rect != _SORT_OLD:
        # Cresce para a esquerda, e a moldura pintada em volta dele cresce junto.
        ground, (left, top, width, height) = known.get("1002"), button.rect
        gain = _SORT_NEW[2] - width
        rect = left - gain, top + (height - _SORT_NEW[3]) // 2, *_SORT_NEW[2:]
        if ground is None or not ground.states or ground.states[0][2:] != ground.rect[2:] or any(
            item is not ground and item is not button and not item.is_root and min(item.rect[2:]) > 0
            and item.rect[0] < left + width and rect[0] < item.rect[0] + item.rect[2]
            and item.rect[1] < rect[1] + rect[3] and rect[1] < item.rect[1] + item.rect[3]
            for item in controls
        ):
            return
        if ground.window_id in result.grounds:
            pixels = result.grounds[ground.window_id][1]
        else:
            whole, (x, y, wide, high) = art(ground.texture.lower()), ground.states[0]
            if whole is None or x < 0 or y < 0:
                return
            pixels = whole[y:y + high, x:x + wide]
        x, y, wide = left - ground.rect[0], top - ground.rect[1], pixels.shape[1]
        if y < 0 or y + height > pixels.shape[0] or x < 0 or x + width > wide:
            return
        found = stretch(pixels[:, ::-1], y, y + height, wide - 1 - x - width // 2, wide - x, gain)
        if found is None:
            return
        grown = found[0][:, ::-1]
        if not np.array_equal(grown, pixels):
            result.grounds[ground.window_id] = ground, grown
    result.sort = button, like, rect
    result.fields.append(_SORT)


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
