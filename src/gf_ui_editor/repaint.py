"""Pinta arte da UI Violet nas cores de outra UI da mesma família de textura.

As duas UIs desenham as mesmas peças nos mesmos lugares da textura. Comparando pixel a pixel dá
para aprender "esta cor da Violet virou esta aqui" e prever como a UI desenharia algo que ela não
tem. Serve para UI de cor lisa; em degradê a mesma cor vira várias, e `trust` cai.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .theme_engine import connected_components_4

BLOCK = 16
_MIN_SHARE = 0.55  # parte dos pixels da cor que precisa concordar com o destino
_MIN_COUNT = 12
_DIFFERENT = 60  # diferença por canal que já é outro desenho, não outra tonalidade
_POOL = ("main.dds", "uiobj01.dds", "uiobj02.dds", "uiobj12.dds", "uiobj18.dds")

_PROBES = ("uiobj15.dds", "uiobj05.dds")
_BAR_ROWS = 20
_PHOTO, _PHOTO_COLORS, _PHOTO_GRAYS = 8, 28, 8

Pixels = np.ndarray
Load = Callable[[str], "tuple[Pixels, Pixels] | None"]


def _keys(pixels: Pixels) -> np.ndarray:
    return np.ascontiguousarray(pixels).view(np.uint32)[..., 0]


def _colors(keys: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(keys).view(np.uint8).reshape(-1, 4)


def _vivid(colors: np.ndarray) -> np.ndarray:
    """Cor de ícone ou moeda; o roxo de fundo da própria Violet não conta."""
    rgb = colors[:, :3].astype(np.int16)
    spread = rgb.max(1) - rgb.min(1)
    purple = (rgb[:, 2] >= rgb[:, 0]) & (rgb[:, 0] >= rgb[:, 1])
    return spread > np.where(purple, 150, 60)


def largest(values: np.ndarray) -> np.ndarray:
    """O maior canal de cada pixel; `values.max(2)` dá o mesmo, umas 10 vezes mais devagar."""
    result = np.maximum(values[..., 0], values[..., 1])
    for channel in range(2, values.shape[-1]):
        np.maximum(result, values[..., channel], out=result)
    return result


def _theme_purple(colors: np.ndarray) -> np.ndarray:
    """Roxo de fundo, barra e borda da Violet."""
    rgb = colors[..., :3].astype(np.int16)
    return (rgb[..., 2] >= rgb[..., 0]) & (rgb[..., 0] >= rgb[..., 1]) & (rgb[..., 2] - rgb[..., 1] > 24)


def _learn(reference: Pixels, mine: Pixels, skip: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    height, width = min(reference.shape[0], mine.shape[0]), min(reference.shape[1], mine.shape[1])
    reference, mine = reference[:height, :width], mine[:height, :width]
    drawn = reference[..., 3] > 0
    if skip is not None:
        drawn &= ~skip[:height, :width]
    # peça que a UI não desenhou e linha-guia não ensinam cor: a pintura sairia furada ou rosa
    rgb = mine[..., :3]
    drawn &= ~((reference[..., 3] > 250) & (mine[..., 3] < 40))
    drawn &= ~((rgb[..., 0] > 240) & (rgb[..., 1] < 30) & (rgb[..., 2] > 240))
    pairs = (_keys(reference)[drawn].astype(np.uint64) << np.uint64(32)) | _keys(mine)[drawn]
    if not pairs.size:
        return np.zeros(0, np.uint32), np.zeros(0, np.uint32)
    unique, count = np.unique(pairs, return_counts=True)
    source, target = (unique >> np.uint64(32)).astype(np.uint32), (unique & np.uint64(0xFFFFFFFF)).astype(np.uint32)
    order = np.lexsort((-count, source))
    source, target, count = source[order], target[order], count[order]
    first = np.r_[True, source[1:] != source[:-1]]
    total = np.bincount(np.cumsum(first) - 1, count)
    keep = (count[first] / total >= _MIN_SHARE) & (total >= _MIN_COUNT)
    return source[first][keep], target[first][keep]


def _whole_pieces(blocks: np.ndarray) -> np.ndarray:
    """Junta blocos vizinhos em retângulos, para não emendar metade de um quadro na outra."""
    result = np.zeros_like(blocks)
    pad = np.pad(blocks, 1)
    near = pad[1:-1, 1:-1] | pad[:-2, 1:-1] | pad[2:, 1:-1] | pad[1:-1, :-2] | pad[1:-1, 2:]
    count, labels, _ = connected_components_4(near)
    for label in range(1, count + 1):
        own = labels == label
        if (blocks & own).sum() < 3:
            continue  # canto arredondado ou reto: estilo do autor, não outro desenho
        rows, columns = np.flatnonzero(own.any(1)), np.flatnonzero(own.any(0))
        result[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1] = True
    return result


@dataclass
class Prediction:
    pixels: Pixels
    known: np.ndarray  # cor aprendida nas texturas da UI
    changed: np.ndarray  # onde a UI tem outro desenho
    trust: float  # quanto a previsão acerta onde o desenho é o mesmo


def _distinct(keys: np.ndarray, use: np.ndarray) -> np.ndarray:
    """Quantas cores diferentes há em cada bloco, contando só os pixels de `use`."""
    height, width = keys.shape
    rows, columns = height // _PHOTO, width // _PHOTO
    blocks = np.where(use, keys, 0).reshape(rows, _PHOTO, columns, _PHOTO).transpose(0, 2, 1, 3).reshape(rows, columns, -1)
    ordered = np.sort(blocks, axis=2)
    return (ordered[..., 1:] != ordered[..., :-1]).sum(2) + (ordered[..., 0] != 0)


def _pictures(art: Pixels) -> np.ndarray:
    """Pixels de foto e de ícone cinza, que não seguem as cores da UI."""
    height, width = art.shape[:2]
    padded = np.zeros((-(-height // _PHOTO) * _PHOTO, -(-width // _PHOTO) * _PHOTO, 4), np.uint8)
    padded[:height, :width] = art
    keys, drawn, purple = _keys(padded), padded[..., 3] > 0, _theme_purple(padded)
    gray = drawn & (np.ptp(padded[..., :3].astype(np.int16), axis=2) <= 12)

    def spread(blocks: np.ndarray) -> np.ndarray:
        return np.repeat(np.repeat(blocks, _PHOTO, 0), _PHOTO, 1)

    def share(mask: np.ndarray) -> np.ndarray:
        return mask.reshape(padded.shape[0] // _PHOTO, _PHOTO, padded.shape[1] // _PHOTO, _PHOTO).mean((1, 3))

    # barra em degradê também tem muitas cores, mas quase iguais ao longo de cada linha
    light = np.where(drawn, padded[..., :3].astype(np.float32).mean(2), 0).reshape(-1, _PHOTO, padded.shape[1] // _PHOTO, _PHOTO)
    uneven = np.median(np.ptp(light, axis=3), axis=1) > 8
    photo = (_distinct(keys, drawn) > _PHOTO_COLORS) & (uneven | (share(purple & drawn) < 0.85 * share(drawn)))
    for _ in range(3):  # partes lisas no meio da foto
        around = np.pad(photo, 1).astype(np.int8)
        count = sum(np.roll(np.roll(around, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1))[1:-1, 1:-1]
        photo = photo | (count >= 5)
    icon = _distinct(keys, gray) > _PHOTO_GRAYS
    whole = _whole_photos(padded)
    # a cor de fundo do tema em volta do desenho é pintada como o resto
    common, count = np.unique(keys[drawn & purple], return_counts=True)
    ground = np.isin(keys, common[count > 0.01 * max(int(drawn.sum()), 1)]) & purple
    return ((spread(photo) & drawn & ~ground) | (spread(icon) & gray) | whole)[:height, :width]


def _whole_photos(art: Pixels) -> np.ndarray:
    """Quadro com borda preta e uma foto dentro: fica inteiro, mesmo nas partes lisas, escuras ou roxas."""
    result = np.zeros(art.shape[:2], bool)
    _count, labels, stats = connected_components_4((largest(art[..., :3]) > 8) & (art[..., 3] > 250))
    for label, (left, top, width, height, area) in enumerate(stats):
        if label == 0 or width < 60 or height < 24 or area < 0.9 * width * height:
            continue
        box = (slice(top, top + height), slice(left, left + width))
        colors, count = np.unique(_keys(art[box]), return_counts=True)
        if len(colors) < 200 or count.max() > 0.35 * area:
            continue
        # barra e painel em degradê têm muitas cores, mas quase nenhuma mudança ao longo da linha
        light = art[box][2:-2, 4:-4, :3].astype(np.float32).mean(2)
        low, high = np.percentile(light, (10, 90), axis=1)
        if np.median(high - low) > 6:
            result[box] |= labels[box] == label
    return result


def _majority(art: Pixels, pixels: Pixels, kept: np.ndarray, reach: int = 5) -> Pixels:
    """Tons quase iguais ao longo da linha viram uma cor só: a que mais aparece em volta."""
    # borda da Violet é preto puro: não muda nem dá palpite sobre o degradê que encosta nela
    kept = kept | ((largest(art[..., :3]) <= 8) & (art[..., 3] > 0))
    source, painted = art.astype(np.int16), pixels.astype(np.int16)
    step_art = largest(np.abs(np.diff(source, axis=1)))
    step_new = largest(np.abs(np.diff(painted, axis=1)))
    broken = (step_art <= 24) & (step_new > 60)
    unsure = np.zeros(kept.shape, bool)
    unsure[:, 1:] |= broken
    unsure[:, :-1] |= broken
    unsure &= ~kept & (art[..., 3] > 0)
    rows, columns = np.nonzero(unsure)
    if not rows.size:
        return pixels
    offsets = np.arange(-reach, reach + 1)
    around = np.clip(columns[:, None] + offsets, 0, art.shape[1] - 1)
    result, keys = np.array(pixels, order="C"), _keys(pixels)
    for part in np.array_split(np.arange(rows.size), max(1, rows.size // 100000)):
        r, c, near = rows[part], columns[part], around[part]
        colors = keys[r[:, None], near]
        alike = (largest(np.abs(source[r[:, None], near] - source[r, c][:, None])) <= 24) & ~kept[r[:, None], near]
        votes = ((colors[:, :, None] == colors[:, None, :]) & alike[:, None, :]).sum(2) * alike
        result[r, c] = pixels[r, near[np.arange(len(part)), votes.argmax(1)]]
    return result


def _whole_borders(art: Pixels, pixels: Pixels, kept: np.ndarray) -> Pixels:
    """Borda preta da Violet com pixels quase pretos no meio: todos levam a cor da borda, sem pontilhado."""
    light, solid = largest(art[..., :3]), art[..., 3] > 250
    black = (light <= 2) & solid
    almost = (light > 2) & (light <= 16) & (light - art[..., :3].min(2) <= 4) & solid & ~kept
    result = pixels.copy()
    for step in (1, 2, 3):
        for left, right in ((slice(None, -step), slice(step, None)), (slice(step, None), slice(None, -step))):
            near = almost[:, left] & black[:, right]
            result[:, left][near] = pixels[:, right][near]
            almost[:, left] &= ~near
    return result


def _without_streaks(art: Pixels, pixels: Pixels, kept: np.ndarray) -> Pixels:
    """Tira risco que a troca de cores criou no meio de um degradê: na arte os vizinhos são quase iguais."""
    pixels = _whole_borders(art, pixels, kept)
    result = pixels.copy()
    source, painted = art.astype(np.int16), pixels.astype(np.int16)
    for thick in (1, 2):
        above, below = slice(0, -thick - 1), slice(thick + 1, None)
        for offset in range(1, thick + 1):
            middle = slice(offset, offset - thick - 1)
            smooth = (largest(np.abs(source[middle] - source[above])) <= 24) & (largest(np.abs(source[middle] - source[below])) <= 24)
            odd = (largest(np.abs(painted[middle] - painted[above])) > 90) & (largest(np.abs(painted[middle] - painted[below])) > 90)
            bad = smooth & odd & ~kept[middle] & (source[middle][..., 3] > 0)
            result[middle][bad] = pixels[above][bad]
    result = _majority(art, result, kept)
    for _ in range(3):  # faixa clara de 2 ou 3 linhas entre a borda e o degradê do título
        result = _majority(art.swapaxes(0, 1), result.swapaxes(0, 1), kept.T, 7).swapaxes(0, 1)
    return np.ascontiguousarray(result)


def _stretch(rows: np.ndarray, height: int) -> np.ndarray:
    at = np.linspace(0, len(rows) - 1, height)
    return np.stack([np.interp(at, np.arange(len(rows)), rows[:, channel]) for channel in range(rows.shape[1])], axis=1)


def _title_bars(art: Pixels) -> list[tuple[slice, slice, np.ndarray]]:
    """Barras de título da Violet: faixa larga que escurece de cima para baixo, cada linha de uma cor só."""
    light = largest(art[..., :3])
    inside = (art[..., 3] > 200) & (light > 14) & _theme_purple(art)
    _count, labels, stats = connected_components_4(inside)
    found = []
    for index in range(1, len(stats)):
        left, top, width, height, area = (int(value) for value in stats[index])
        if not (14 <= height <= 24 and width >= 150 and area >= 0.85 * width * height):
            continue
        box = slice(top, top + height), slice(left, left + width)
        rows = np.median(light[box], axis=1)
        if 40 <= rows[0] <= 145 and rows[0] - rows[-1] >= 30 and (np.diff(rows) <= 2).all():
            # as últimas linhas, quase pretas, ainda são do título: a borda é a linha preta de verdade
            columns = slice(left, left + width)
            foot = 0
            while foot < 3 and top + height + foot < len(light) and 2 < np.median(light[top + height + foot, columns]) <= 24:
                foot += 1
            box = slice(top, top + height + foot), columns
            piece = labels[box] == index
            piece[height:] = (light[box][height:] > 2) & (light[box][height:] <= 24) & (art[box][height:, :, 3] > 200)
            found.append((*box, piece))
    return found


def _level_bar(box: Pixels, inside: np.ndarray) -> None:
    """Cada linha do título com a cor que mais aparece nela, sem risco entre linhas parecidas."""
    keys = _keys(box)
    rows = np.zeros(len(box), np.uint32)
    for y in range(len(box)):
        colors, count = np.unique(keys[y][inside[y]], return_counts=True)
        rows[y] = colors[count.argmax()] if len(colors) else 0
    drawn = np.flatnonzero(inside.any(1))
    line = _colors(rows)[drawn].astype(np.int16)
    for thick in (1, 2, 3):  # faixa de até 3 linhas que destoa da cor de cima e da de baixo
        for start in range(1, len(line) - thick):
            above, below, band = line[start - 1], line[start + thick], line[start:start + thick]
            gap = np.abs(above - below).max()
            if gap <= 60 and (np.minimum(np.abs(band - above), np.abs(band - below)).max(1) > max(16, gap)).all():
                line[start:start + thick] = above
    if len(line) > 1 and np.abs(line[-1] - line[-2]).max() > 60:  # cor da borda uma linha antes da borda
        line[-1] = line[-2]
    for y, color in zip(drawn, line):
        box[y][inside[y]] = color


class Painter:
    def __init__(self, load: Load) -> None:
        self._load = load
        self._bar: tuple[np.ndarray | None] | None = None
        self._tables: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    def _table(self, texture: str) -> tuple[np.ndarray, np.ndarray]:
        if texture not in self._tables:
            pair = self._load(texture)
            self._tables[texture] = _learn(*pair) if pair is not None else (np.zeros(0, np.uint32), np.zeros(0, np.uint32))
        return self._tables[texture]

    @property
    def tables(self) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Cores já aprendidas, por textura."""
        return self._tables

    def learned(self, tables: dict[str, tuple[np.ndarray, np.ndarray]]) -> None:
        """Aproveita o que outra passada aprendeu com as mesmas texturas."""
        self._tables = tables

    def _pool(self) -> tuple[np.ndarray, np.ndarray]:
        tables = [self._table(name) for name in _POOL]
        return np.concatenate([source for source, _ in tables]), np.concatenate([target for _, target in tables])

    def paint(self, texture: str, art: Pixels, table: tuple[np.ndarray, np.ndarray] | None = None, *, keep_vivid: bool = False) -> tuple[Pixels, np.ndarray]:
        """Arte da Violet nas cores da UI, e onde a cor é conhecida (o resto usa a mais próxima)."""
        keys, inverse = np.unique(_keys(art), return_inverse=True)
        result, known = keys.copy(), np.zeros(len(keys), bool)
        colors = _colors(keys)
        vivid = _vivid(colors)
        own = self._table(texture)
        tables = [(own, np.ones(len(keys), bool)), *((self._table(name), np.ones(len(keys), bool)) for name in _POOL if name != texture)]
        if table is not None:
            tables = [(table, tables[0][1]), (own, ~vivid), *tables[1:]]
        if keep_vivid:  # ícone colorido só muda se a UI mudou os dela na textura principal
            tables = [(self._table("main.dds"), vivid), *((pair, allowed & ~vivid) for pair, allowed in tables)]
        for (source, target), allowed in tables:
            if not source.size:
                continue
            at = np.minimum(np.searchsorted(source, keys), len(source) - 1)
            hit = (source[at] == keys) & ~known & allowed
            result[hit], known = target[at[hit]], known | hit
        known |= colors[:, 3] == 0
        missing = np.flatnonzero(~known)
        source, target = table if table is not None and table[0].size else own
        other = 90
        if not source.size:  # textura que a UI não tem: vale o que as outras ensinaram
            source, target = self._pool()
            other = 24
        if missing.size and source.size:
            palette = _colors(source).astype(np.int32)
            shades, back = np.unique(_keys(colors[missing] & 0xFC), return_inverse=True)
            near = np.zeros(len(shades), np.int64)
            for part in np.array_split(np.arange(len(shades)), max(1, len(shades) // 256)):
                near[part] = np.abs(palette[None] - _colors(shades[part]).astype(np.int32)[:, None]).sum(2).argmin(1)
            nearest = near[back.ravel()]
            distance = np.abs(palette[nearest] - colors[missing].astype(np.int32)).sum(1)
            # cor viva que a UI nunca trocou (moeda, ícone) fica como é
            limit = np.where(vivid[missing], 24, np.where(_theme_purple(colors[missing]), 1000, other))
            close = distance <= limit
            result[missing[close]] = target[nearest[close]]
        inverse = inverse.reshape(art.shape[:2])
        return _colors(result)[inverse], known[inverse]

    def paint_all(self, texture: str, art: Pixels) -> Pixels:
        """Textura inteira nas cores da UI; ícone e foto (muitas cores juntas) ficam como são."""
        kept = _pictures(art)
        flat = art.copy()
        flat[kept] = 0
        pixels, _known = self.paint(texture, flat, keep_vivid=True)
        pixels[kept] = art[kept]
        return self._even_bars(art, _without_streaks(art, pixels, kept))

    def _bar_style(self) -> np.ndarray | None:
        """O degradê do título nesta UI, de cima a baixo, visto nas barras que ela já tem."""
        if self._bar is None:
            seen = []
            for texture in dict.fromkeys((*_PROBES, *_POOL)):
                pair = self._load(texture)
                if pair is None:
                    continue
                height, width = min(pair[0].shape[0], pair[1].shape[0]), min(pair[0].shape[1], pair[1].shape[1])
                mine = pair[1][:height, :width]
                for rows, columns, _inside in _title_bars(pair[0][:height, :width]):
                    if (mine[rows, columns, 3] > 200).mean() > 0.95:
                        seen.append(_stretch(np.median(mine[rows, columns], axis=1), _BAR_ROWS))
            style = np.median(seen, axis=0) if len(seen) >= 4 else None
            if style is not None and np.mean([np.abs(item - style).max(1).mean() <= 14 for item in seen]) < 0.6:
                style = None  # cada janela tem um título diferente
            self._bar = (style,)
        return self._bar[0]

    def _even_bars(self, art: Pixels, pixels: Pixels) -> Pixels:
        """Título que saiu manchado, por cores que a UI quase não usa, recebe o degradê das outras janelas."""
        style = None
        for rows, columns, inside in _title_bars(art):
            style = self._bar_style()
            if style is None:
                _level_bar(pixels[rows, columns], inside)
                continue
            box = pixels[rows, columns]
            wanted = _stretch(style, box.shape[0])
            wrong = largest(np.abs(box.astype(np.float64) - wanted[:, None])) > 40
            colors = box.astype(np.int16)
            uneven = largest(np.abs(colors - np.median(colors, axis=1)[:, None])) > 30  # na arte, cada linha é de uma cor só
            if wrong[inside].mean() < 0.25 and uneven[inside].mean() < 0.02:  # uma linha ou outra é a borda da UI
                _level_bar(box, inside)
                continue
            box[inside] = np.broadcast_to(np.clip(wanted.round(), 0, 255).astype(np.uint8)[:, None], box.shape)[inside]
        return pixels

    def reliability(self) -> float:
        """Quanto a pintura acerta em texturas que a UI já tem: perto de 1 em cor lisa, baixo em degradê."""
        scores = []
        for texture in _PROBES:
            pair = self._load(texture)
            if pair is None:
                continue
            height, width = min(pair[0].shape[0], pair[1].shape[0]), min(pair[0].shape[1], pair[1].shape[1])
            art, mine = pair[0][:height, :width], pair[1][:height, :width]
            drawn = art[..., 3] > 0
            if drawn.any():
                distance = largest(np.abs(self.paint(texture, art)[0].astype(np.int16) - mine))[drawn]
                scores.append(float((distance <= 40).mean()))
        return sum(scores) / len(scores) if scores else 0.0

    def compare(self, texture: str, rect: tuple[int, int, int, int]) -> Prediction | None:
        """Como o recorte deveria ficar nesta UI, contra o que ela desenhou."""
        pair = self._load(texture)
        if pair is None:
            return None
        left, top, width, height = rect
        area = slice(max(top, 0), top + height), slice(max(left, 0), left + width)
        art, mine = pair[0][area], pair[1][area]
        if art.shape != mine.shape or art.shape[:2] != (height, width):
            return None
        pixels, known = self.paint(texture, art)
        distance = largest(np.abs(pixels.astype(np.int16) - mine))
        distance[(pixels[..., 3] == 0) & (mine[..., 3] == 0)] = 0
        blocks = np.zeros((-(-height // BLOCK), -(-width // BLOCK)), bool)
        wrong = (distance > _DIFFERENT) & known
        for y in range(blocks.shape[0]):
            for x in range(blocks.shape[1]):
                blocks[y, x] = wrong[y * BLOCK:(y + 1) * BLOCK, x * BLOCK:(x + 1) * BLOCK].mean() > 0.05  # uma linha de 1 pixel já conta
        same = known & ~np.repeat(np.repeat(blocks, BLOCK, 0), BLOCK, 1)[:height, :width] & (art[..., 3] > 0)
        trust = float((distance[same] <= 24).sum()) / max(int(same.sum()), 1) * float(known.mean())
        changed = np.repeat(np.repeat(_whole_pieces(blocks), BLOCK, 0), BLOCK, 1)[:height, :width]
        if changed.any():
            # o desenho diferente ensina cor errada (moeda em cima de fundo): aprende de novo sem ele
            skip = np.zeros(pair[0].shape[:2], bool)
            skip[area] = changed
            pixels, known = self.paint(texture, art, _learn(*pair, skip))
            pixels = self._even_bars(art, np.array(pixels, order="C"))
        return Prediction(pixels, known, changed, trust)
