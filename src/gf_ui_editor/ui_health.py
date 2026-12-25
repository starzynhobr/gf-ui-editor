"""Verificação de uma UI: defeitos que só aparecem com o jogo aberto.

Cada achado aponta o arquivo e os controles. São defeitos vistos em UIs antigas da
comunidade: recorte fora da textura (o jogo dá a volta e desenha outro pedaço), linha-guia
verde esquecida na textura, controle de tipo errado, botão fora da janela, fundo desalinhado
e janelas que o jogo ganhou depois que a UI foi feita.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
import functools
import re
import struct
import tempfile

import numpy as np

from . import coins, family_base, game_updates, gamedata, frames, gradient, missing_windows, project as project_module, repaint, theme_engine
from .xml_document import ANY_TAG_RE, DocumentError, UIDocument

GUIDE = (0, 255, 33)  # cor das linhas-guia das texturas da família da UI Violet
_GUIDE_ICON = 20
_GUIDE_RING = 40  # desenho vazado, como o anel de missão completa: traço bem mais grosso que o de uma guia
SHIFT = 3  # maior desalinhamento procurado, em pixels
FIXABLE = ("guide_lines", "wrong_type", "shifted", "no_mouse", "narrow_gold")
# O jogo só entrega o mouse a um slot com Visible="1" escrito no XML (FUN_00a15090). Nem a UI Violet
# o traz no ícone do VIP, que por isso aparece sem os detalhes.
_NEEDS_MOUSE = {"basicchar.xml": ("8300", "8301")}
ORDER = ("broken_xml", "old_layout", "old_background", "no_room", "wrong_type", "no_mouse", "narrow_gold", "missing_texture", "outside_texture", "outside_window", "shifted", "guide_lines", "missing_window")

_STATE_RE = re.compile(r"<(\w+?)UV\b([^>]*)>")
_STYLE_RE = re.compile(r'\bCtrlType\s*=\s*"([^"]*)"')
_TEXTURE_RE = re.compile(r'\bBGmap\s*=\s*"([^"]*)"')
_BUTTONS = {"262144", "131072"}  # botão e botão de marcar/aba
# Sempre na tela, no lugar que o autor escolheu: a planta da base não serve.
_HUD = {"menu.xml", "basicchar.xml", "radar.xml", "target.xml"}
# Botões sobrepostos de propósito: abas do chat, entrada e escolha de personagem.
_STACKED = {"channel.xml", "channelgroup.xml", "loginwnd.xml", "selectcharacterwnd.xml"}
_TRUST = 0.8  # abaixo disso a pintura não sai no estilo da UI (degradê, foto)
_SLOT = "536870912"
_FUNCTIONAL = _BUTTONS | {"33554432", _SLOT}  # texto e slot; imagem pode ser enfeite do autor
_OBSOLETE = 8
_NEW_LAYOUT = 0.25  # parte dos controles que mudou de lugar para a janela contar como de outra planta
_SAME_PIECE = 0.9  # parte do recorte em que as duas texturas têm (ou não têm) desenho
_HIDDEN = 8  # controle encolhido até aqui é truque de quem quis escondê-lo
_OVERFLOW = 2  # sobra de 1 ou 2 pixels na borda da textura não aparece
_SKIP_STATES = {"offset", "foreground", "thumb"}

Rect = tuple[int, int, int, int]


@dataclass
class Issue:
    kind: str
    file: str
    ids: list[str] = field(default_factory=list)
    texture: str = ""
    inherited: bool = False  # a UI Violet/Black tem o mesmo defeito, no mesmo lugar
    from_family: bool = False  # a UI Violet/Black tem o controle no lugar e com a textura certos
    repairable: bool = False  # XML que volta a abrir só separando os atributos
    replaceable: bool = False  # a UI tem a arte para usar a janela inteira da UI Violet/Black
    paintable: bool = False  # dá para pintar o fundo novo nas cores da UI
    movable: bool = False  # o resto da janela já é igual ao da base: basta mudar o controle de lugar

    @property
    def fixable(self) -> bool:
        return self.kind in FIXABLE or self.from_family or self.repairable or self.replaceable or self.paintable or self.movable


@dataclass
class Report:
    family: str
    match: float
    base_available: bool
    issues: list[Issue]


@dataclass
class _Control:
    window_id: str
    style: str
    start: int  # do <Style>, se houver
    end: int
    rect: Rect  # esquerda, topo, largura e altura visuais
    visible: bool
    texture: str
    states: list[Rect]
    is_root: bool


def _attribute(tag: str, name: str) -> int:
    match = re.search(rf'\b{name}\s*=\s*"\s*(-?\d+)', tag)
    return int(match[1]) if match else 0


def _controls(text: str) -> list[_Control]:
    return list(_parsed_controls(text))


@functools.lru_cache(1600)  # uma verificação lê ~1200 XMLs (UI, base e jogo), cada um de 3 a 8 vezes
def _parsed_controls(text: str) -> tuple[_Control, ...]:
    found: list[_Control] = []

    def visit(node, depth: int) -> None:
        children = node.children or []
        for index, child in enumerate(children):
            if child.name == "BaseWndProperty" and child.window_id is not None:
                previous = children[index - 1] if index and children[index - 1].name == "Style" else None
                tag = text[child.start:child.open_end]
                inner = next((c.start for c in child.children or [] if c.name == "Container_Node"), child.end)
                body = text[child.open_end:inner]
                texture = _TEXTURE_RE.search(body)
                states = []
                for state in _STATE_RE.finditer(body):
                    if state[1].lower() in _SKIP_STATES:
                        continue
                    rect = tuple(_attribute(state[2], f"{state[1]}UV{side}") for side in ("Left", "Top", "Width", "Height"))
                    if rect[2] > 0 and rect[3] > 0:
                        states.append(rect)
                style = _STYLE_RE.search(text[previous.start:previous.end]) if previous is not None else None
                found.append(_Control(
                    child.window_id, style[1] if style else "", (previous or child).start, child.end,
                    # largura e altura são trocadas no XML do jogo
                    (_attribute(tag, "WindowLeft"), _attribute(tag, "WindowTop"),
                     _attribute(tag, "WindowHeight"), _attribute(tag, "WindowWidth")),
                    not re.search(r'\bVisible\s*=\s*"0"', tag), texture[1] if texture else "", states, depth == 0,
                ))
                visit(child, depth + 1)
            else:
                visit(child, depth)

    visit(game_updates._parse(text), 0)
    return tuple(found)


def _dds_size(path: Path) -> tuple[int, int] | None:
    try:
        with open(path, "rb") as handle:
            header = handle.read(20)
    except OSError:
        return None
    if len(header) < 20 or header[:4] != b"DDS ":
        return None
    height, width = struct.unpack("<II", header[12:20])
    return width, height


def _pixels(path: Path) -> np.ndarray | None:
    try:
        decoded = theme_engine.read_dds_any(path)
    except (OSError, ValueError):
        return None
    return decoded[1] if decoded is not None else None


def _long_strokes(mask: np.ndarray) -> np.ndarray:
    """Pixels marcados que estão num traço horizontal comprido."""
    padded = np.zeros((mask.shape[0], mask.shape[1] + 2), np.int8)
    padded[:, 1:-1] = mask
    steps = np.diff(padded, axis=1).ravel()
    lengths = np.flatnonzero(steps == -1) - np.flatnonzero(steps == 1)
    result = np.zeros(mask.shape, bool)
    result[mask] = np.repeat(lengths > _GUIDE_ICON, lengths)
    return result


def _guides(pixels: np.ndarray) -> np.ndarray:
    """Linhas-guia esquecidas, em verde puro. O verde que faz parte de um desenho fica."""
    red, tone, blue = (pixels[..., channel].astype(np.int16) for channel in range(3))
    solid = pixels[..., 3] > 0
    green = (red == GUIDE[0]) & (tone == GUIDE[1]) & (blue == GUIDE[2]) & solid
    if not green.any():
        return green
    # brilho de ícone, botão ou barra: encosta em outro tom de verde
    art = np.pad((tone > red + 60) & (tone > blue + 60) & ~green & solid, 1)
    up, down, left, right = art[:-2, 1:-1], art[2:, 1:-1], art[1:-1, :-2], art[1:-1, 2:]
    across, upright = _long_strokes(green), _long_strokes(green.T).T
    beside = np.where(across, up & down, np.where(upright, left & right, up | down | left | right))
    # seta ou miolo de ícone: pequeno e cheio, enquanto uma linha ou canto só tem o contorno
    _, labels, stats = theme_engine.connected_components_4(green)
    boxes = np.array(stats)
    width, height, area = boxes[:, 2], boxes[:, 3], boxes[:, 4]
    largest = np.maximum(width, height)
    drawing = ((largest <= _GUIDE_ICON) & (area > width + height)) | ((largest <= _GUIDE_RING) & (area > 3 * (width + height)))
    drawing[0] = False
    return green & ~beside & ~drawing[labels]


def _edges(pixels: np.ndarray) -> np.ndarray:
    values = pixels.astype(np.int16)
    edges = np.zeros(values.shape[:2], bool)
    edges[:, 1:] |= np.abs(values[:, 1:] - values[:, :-1]).sum(2) > 60
    edges[1:] |= np.abs(values[1:] - values[:-1]).sum(2) > 60
    return edges


def shift_between(mine: np.ndarray, reference: np.ndarray) -> tuple[int, int]:
    """(dx, dy) que o desenho de `mine` está deslocado em relação a `reference`; (0, 0) se alinhado."""
    if mine.shape != reference.shape or min(mine.shape[:2]) <= 4 * SHIFT:
        return 0, 0
    a, b, m = _edges(mine), _edges(reference), SHIFT
    height, width = a.shape
    core = b[m:height - m, m:width - m]

    def score(dx: int, dy: int) -> float:
        moved = a[m + dy:height - m + dy, m + dx:width - m + dx]
        return (moved & core).sum() / max(1, (moved | core).sum())

    if score(0, 0) > 0.75:
        return 0, 0  # nenhum outro lugar chega a ser 0,25 melhor
    scores = {(dx, dy): score(dx, dy) for dy in range(-m, m + 1) for dx in range(-m, m + 1)}
    best = max(scores, key=lambda key: scores[key])
    return best if scores[best] >= 0.6 and scores[best] - scores[0, 0] >= 0.25 else (0, 0)


_loaded_cache: dict[tuple, frozenset[str]] = {}


def _loaded_windows(game_dir: Path) -> frozenset[str]:
    """XMLs que o jogo cita (exe e Violet.dll); vazio se não deu para saber. O resto é sobra."""
    paths = [game_dir / "GrandFantasia.exe", game_dir / "Violet.dll"]
    key = tuple((str(path), game_updates._signature(path)) for path in paths)
    if key not in _loaded_cache:
        names: set[str] = set()
        for path in paths:
            try:
                data = path.read_bytes()
            except OSError:
                continue
            names.update(name.decode("latin-1").lower() for name in re.findall(rb"[\w .\-]{1,60}\.xml", data, re.IGNORECASE))
        _loaded_cache.clear()
        _loaded_cache[key] = frozenset(names) if len(names) > 100 else frozenset()
    return _loaded_cache[key]


def _collisions(controls: list[_Control]) -> list[tuple[_Control, _Control]]:
    """Pares que se cobrem de verdade; um controle muito maior que o outro é fundo, não botão vizinho."""
    found = []
    for index, first in enumerate(controls):
        for second in controls[index + 1:]:
            (ax, ay, aw, ah), (bx, by, bw, bh) = first.rect, second.rect
            width, height = min(ax + aw, bx + bw) - max(ax, bx), min(ay + ah, by + bh) - max(ay, by)
            small, large = sorted((aw * ah, bw * bh))
            if width > 0 and height > 0 and width * height > 0.12 * small and large <= 6 * small:
                found.append((first, second))
    return found


def _touches(first: Rect, second: Rect) -> bool:
    """Os dois ocupam o mesmo lugar; texto sem tamanho conta pelo ponto em que é escrito."""
    (ax, ay, aw, ah), (bx, by, bw, bh) = first, second
    if min(aw, ah) <= 0 and min(bw, bh) <= 0:
        return abs(ay - by) < 8 and abs(ax - bx) < 40
    return ax < bx + max(bw, 1) and bx < ax + max(aw, 1) and ay < by + max(bh, 1) and by < ay + max(ah, 1)


def _gap(control: _Control, root: Rect) -> int:
    """Distância entre o controle e a janela; 0 ou menos se encostam."""
    left, top, width, height = control.rect
    return max(root[0] - (left + width), left - (root[0] + root[2]), root[1] - (top + height), top - (root[1] + root[3]))


def reference_size(controls: dict[str, _Control]) -> tuple[int, int]:
    return max(item.rect[0] + item.rect[2] for item in controls.values()), max(item.rect[1] + item.rect[3] for item in controls.values())


@dataclass
class _Style:
    """O que já se aprendeu das cores de uma UI, válido enquanto as texturas dela não mudam."""

    key: tuple
    reliability: float
    table: tuple[np.ndarray, np.ndarray] | None  # do pintor de degradê, se foi ele o escolhido
    flat: dict[str, tuple[np.ndarray, np.ndarray]]


# Verificar, adicionar controles, verificar de novo e consertar olham as mesmas texturas: aprende uma vez só.
_last_style: list[_Style] = []


class _Checker:
    def __init__(self, project: project_module.Project, judge: bool = True) -> None:
        assert project.game_dir is not None
        self.judge = judge  # se dizer o que dá para corrigir interessa: exige aprender as cores da UI
        self.project, self.game_dir = project, project.game_dir
        self.family = family_base.detect(self.game_dir, project.resolve)
        self.textures = {
            relative.as_posix().lower(): project.resolve(relative)
            for relative in project.files(refresh=True) if relative.suffix.lower() == ".dds"
        }
        self.loaded = _loaded_windows(self.game_dir)
        self.official = gamedata.official_ui_files(self.game_dir)
        self._opaque: dict[Path, np.ndarray | None] = {}
        self._pairs: dict[str, tuple[np.ndarray, np.ndarray] | None] = {}
        self.painter = repaint.Painter(self.art_pair)
        self.reliability: float | None = None
        self.gradient: gradient.GradientPainter | None = None  # só quando a pintura lisa não serve e esta serve
        self._frame: tuple[frames.Frame | None] | None = None
        self._drawn: list[gradient.Window] | None = None
        self.sizes: dict[str, tuple[int, int] | None] = {}
        art = family_base.theme_base() if self.family.folder is not None else None
        self.reference_art = (
            {path.name.lower(): path for path in art.glob("*.dds")} if art is not None else {}
        )

    def can_paint(self) -> bool:
        """Se dá para pintar no estilo da UI: cor lisa primeiro, degradê se ela não acertar."""
        if self.reliability is None:
            key = self._style_key()
            if _last_style and _last_style[0].key == key:
                known = _last_style[0]
                self.reliability = known.reliability
                self.painter.learned(known.flat)
                if known.table is not None:
                    self.gradient = gradient.GradientPainter(self.art_pair, self.drawn_windows, known.table)
                return self.reliability >= missing_windows.RELIABLE
            self.reliability = self.painter.reliability()
            if self.reliability < missing_windows.RELIABLE and self.reference_art:
                painter = gradient.GradientPainter(self.art_pair, self.drawn_windows)
                score = painter.reliability()
                if score >= missing_windows.RELIABLE:
                    self.reliability, self.gradient = score, painter
            table = self.gradient.table() if self.gradient is not None else None
            _last_style[:] = [_Style(key, self.reliability, table, self.painter.tables)]
        return self.reliability >= missing_windows.RELIABLE

    def _style_key(self) -> tuple:
        """As texturas de onde as cores são aprendidas, com tamanho e data."""
        marks = []
        for name in sorted(self.reference_art):
            for path in (self.textures.get(name), self.reference_art[name]):
                if path is not None:
                    stat = path.stat()
                    marks.append((str(path), stat.st_size, stat.st_mtime_ns))
        return str(self.family.folder), tuple(marks)

    def frame(self) -> frames.Frame | None:
        """A moldura das janelas desta UI, quando não é a da Violet em outras cores."""
        if self._frame is None:
            found = None
            if self.can_paint() and self.gradient is None:
                windows = [(window.texture, window.crop) for window in self.drawn_windows()]
                found = frames.learn(windows, self.art_pair, self.painter.paint_all)
            self._frame = (found,)
        return self._frame[0]

    def drawn_windows(self) -> list[gradient.Window]:
        """O fundo de cada janela da base, recortado do tamanho em que aparece."""
        if self._drawn is not None:
            return self._drawn
        found = []
        for path in sorted(self.family.folder.glob("*.xml")) if self.family.folder is not None else ():
            grounds = [
                control for control in _controls(path.read_bytes().decode(UIDocument.encoding, "replace"))
                if control.visible and control.states and control.states[0][2:] == control.rect[2:]
                and control.rect[2] >= 150 and control.rect[3] >= 120 and min(control.states[0][:2]) >= 0
                and control.texture.lower().endswith(".dds") and not control.texture.lower().startswith(("slot", "map"))
            ]
            if grounds:
                ground = max(grounds, key=lambda control: control.rect[2] * control.rect[3])
                found.append(gradient.Window(path.stem, ground.texture.lower(), ground.states[0]))
        self._drawn = found
        return found

    def ground(self, relative: str, control: _Control, prediction: repaint.Prediction) -> np.ndarray | None:
        """O fundo novo da janela no estilo da UI, ou None se não dá para confiar."""
        pair = self.art_pair(control.texture.lower())
        if pair is None:
            return None
        left, top, width, height = control.states[0]
        area = slice(top, top + height), slice(left, left + width)
        if prediction.trust >= _TRUST:
            pixels = pair[1][area].copy()
            pixels[prediction.changed] = prediction.pixels[prediction.changed]
            return pixels
        if not self.can_paint() or self.gradient is None:
            return None
        window = missing_windows.window_box(_controls(self.project.resolve(relative).read_bytes().decode(UIDocument.encoding, "replace")))
        return self.gradient.paint_crop(pair[0][area], missing_windows.box_in(control.rect, window))

    def coin_row(self, relative: str) -> Callable[[coins.Row, Rect], tuple[np.ndarray, dict[str, Rect]] | None]:
        """A faixa de moedas da UI Violet, pintada nas cores desta UI, e o lugar dos controles dela."""

        def make(row: coins.Row, area: Rect) -> tuple[np.ndarray, dict[str, Rect]] | None:
            reference = self.reference(relative) if self.family.folder is not None else {}
            ground = reference.get(row.ground)
            path = self.reference_art.get(ground.texture.lower()) if ground is not None and ground.states else None
            whole = _pixels(path) if path is not None else None
            if whole is None or not self.can_paint():
                return None
            corner = (0, 0) if ground.is_root else ground.rect[:2]
            left, top = ground.states[0][0] + area[0] - corner[0], ground.states[0][1] + area[1] - corner[1]
            art = whole[top:top + area[3], left:left + area[2]]
            if art.shape[:2] != (area[3], area[2]):
                return None
            if self.gradient is not None:
                painted = self.gradient.paint_crop(art, (area[0], area[1], *reference_size(reference)))
            else:
                painted = self.painter.paint_all(ground.texture.lower(), art)
            return painted, {
                key: item.rect for key, item in reference.items()
                if item is not ground and not item.is_root
                and area[0] <= item.rect[0] < area[0] + area[2] and area[1] <= item.rect[1] < area[1] + area[3]
            }

        return make

    def pixels(self, texture: str) -> np.ndarray | None:
        return _pixels(self.textures[texture]) if texture in self.textures else None

    def size(self, texture: str) -> tuple[int, int] | None:
        if texture not in self.sizes:
            path = self.textures.get(texture)
            self.sizes[texture] = _dds_size(path) if path is not None else None
        return self.sizes[texture]

    def reference(self, relative: str) -> dict[str, _Control]:
        text = game_updates.reference_text(self.family.folder, relative) or game_updates.official_text_for(self.game_dir, relative)
        return {control.window_id: control for control in _controls(text)} if text else {}

    def _family_has(self, relative: str, window_id: str) -> bool:
        """A base da família tem um controle que serve nesta UI: dentro da janela e da textura."""
        text = game_updates.reference_text(self.family.folder, relative)
        controls = _controls(text) if text else []
        known = next((control for control in controls if control.window_id == window_id), None)
        if known is None or known.is_root or _gap(known, controls[0].rect) > 0:
            return False
        texture = known.texture.lower()
        if texture.startswith("slot"):
            return True
        size = self.size(texture)
        return size is not None and all(
            left >= 0 and top >= 0 and left + width <= size[0] + _OVERFLOW and top + height <= size[1] + _OVERFLOW
            for left, top, width, height in known.states
        ) and self._same_piece(texture, known.states)

    def _same_piece(self, texture: str, states: list[Rect]) -> bool:
        """A UI desenhou nesse recorte a mesma peça que a base, e não outra coisa (o contorno coincide)."""
        if texture not in self.textures or texture not in self.reference_art:
            # sem as duas texturas não dá para comparar: só peça pequena, que não cobre a tela se vier errada
            return all(width <= 100 and height <= 60 for _left, _top, width, height in states)
        mine, art = _pixels(self.textures[texture]), _pixels(self.reference_art[texture])
        if mine is None or art is None:
            return False
        for left, top, width, height in states:
            box = (slice(top, top + height), slice(left, left + width))
            ours, theirs = mine[box][..., 3] > 40, art[box][..., 3] > 40
            if ours.shape != theirs.shape or not ours.size or (ours == theirs).mean() < _SAME_PIECE:
                return False
        return True

    def _split(self, issue: Issue) -> list[Issue]:
        """Separa os controles que a base da família resolve dos que pedem ajuste à mão."""
        ready = [window_id for window_id in issue.ids if not issue.inherited and self._family_has(issue.file, window_id)]
        rest = [window_id for window_id in issue.ids if window_id not in ready]
        return [replace(issue, ids=ready, from_family=True)] * bool(ready) + [replace(issue, ids=rest)] * bool(rest)

    def _old_layout(self, relative: str, controls: list[_Control]) -> list[str]:
        """Controles iguais aos da base que ficaram por cima de botões da UI: a planta dela é anterior a eles."""
        text = game_updates.reference_text(self.family.folder, relative)
        base = {control.window_id: control for control in _controls(text)} if text else {}
        if not base or Path(relative).name.lower() in _STACKED:
            return []

        def buttons(items) -> list[_Control]:
            return [
                item for item in items
                if item.style in _BUTTONS and item.visible and item.states and not item.is_root
                and not item.texture.lower().startswith("slot") and min(item.rect[2:]) > 5
            ]

        def same(control: _Control) -> bool:
            known = base.get(control.window_id)
            return known is not None and (known.rect, known.texture.lower(), known.states) == (
                control.rect, control.texture.lower(), control.states
            )

        expected = {frozenset((a.window_id, b.window_id)) for a, b in _collisions(buttons(base.values()))}
        found = []
        for first, second in _collisions(buttons(controls)):
            if same(first) != same(second) and frozenset((first.window_id, second.window_id)) not in expected:
                found.append((first if same(first) else second).window_id)
        return sorted(set(found), key=lambda item: (len(item), item))

    def _no_room(self, relative: str, controls: list[_Control]) -> tuple[list[str], bool]:
        """Controles que a base mudou de lugar para caber um importado, e se basta fazer o mesmo aqui."""
        text = game_updates.reference_text(self.family.folder, relative)
        original = self.project.base_bytes(relative)
        if not text or original is None or Path(relative).name.lower() in _STACKED | _HUD:
            return [], False
        base = {control.window_id: control for control in _controls(text)}
        before = {control.window_id: control.rect for control in _controls(original.decode(UIDocument.encoding, "replace"))}
        shown = [
            control for control in controls
            if control.visible and not control.is_root and control.style != "268435456" and control.window_id in base
        ]
        new = [item for item in shown if item.window_id not in before and item.rect == base[item.window_id].rect]
        moved = [
            control for control in shown
            if before.get(control.window_id) == control.rect != base[control.window_id].rect and any(
                _touches(control.rect, item.rect) and not _touches(base[control.window_id].rect, item.rect) for item in new
            )
        ]
        ids = [control.window_id for control in moved]
        rest_matches = all(
            control.window_id in ids or (control.window_id in base and control.rect == base[control.window_id].rect)
            for control in controls
        )
        return ids, bool(ids) and rest_matches

    def art_pair(self, texture: str) -> tuple[np.ndarray, np.ndarray] | None:
        """A textura na UI Violet e nesta UI."""
        if texture not in self._pairs:
            pair = None
            if texture in self.reference_art and texture in self.textures:
                art, mine = _pixels(self.reference_art[texture]), _pixels(self.textures[texture])
                pair = (art, mine) if art is not None and mine is not None else None
            self._pairs[texture] = pair
        return self._pairs[texture]

    def old_backgrounds(self, relative: str, controls: list[_Control]) -> list[tuple[_Control, repaint.Prediction]]:
        """Fundos que a UI desenhou para a planta antiga, numa janela que já usa a planta da base."""
        if self.family.folder is None or Path(relative).name.lower() in _HUD | _STACKED:
            return []
        text = game_updates.reference_text(self.family.folder, relative)
        base = {control.window_id: control for control in _controls(text)} if text else {}
        placed = [control for control in controls if control.window_id in base]
        if not placed or sum(control.rect == base[control.window_id].rect for control in placed) < 0.9 * len(controls):
            return []
        original = self.project.base_bytes(relative)
        if original is None:
            return []
        before = {control.window_id: control.rect for control in _controls(original.decode(UIDocument.encoding, "replace"))}
        # Sem controle novo ou mudado de lugar, desenho diferente é escolha do autor.
        moved = [
            control.rect for control in controls
            if control.visible and not control.is_root
            and (control.window_id not in before or max(abs(a - b) for a, b in zip(control.rect, before[control.window_id])) > 3)
        ]
        # Um ou outro controle importado não muda a planta: trocar o fundo só apagaria a arte do autor.
        if not before or len(moved) < _NEW_LAYOUT * len(controls):
            return []
        found = []
        for control in placed:
            known = base[control.window_id]
            texture = control.texture.lower()
            if (
                not (control.is_root or control.style == "268435456") or not control.visible
                or not control.states or not known.states
                or texture != known.texture.lower() or control.states[0] != known.states[0]
                or min(control.states[0][2:]) < 90 or texture.startswith(("map", "slot"))
            ):
                continue
            prediction = self.painter.compare(texture, control.states[0])
            if prediction is None:
                continue
            left, top = control.rect[:2]
            if any(
                prediction.changed[max(y - top, 0):max(y - top + max(height, 1), 0), max(x - left, 0):max(x - left + max(width, 1), 0)].any()
                for x, y, width, height in moved if (x, y, width, height) != control.rect
            ):
                found.append((control, prediction))
        return found

    def _can_replace(self, relative: str) -> bool:
        """A UI tem, na própria textura, a arte de tudo que a janela da base desenha."""
        if Path(relative).name.lower() in _HUD:
            return False
        text = game_updates.reference_text(self.family.folder, relative) or ""
        return all(self.has_art(control) for control in _controls(text))

    def has_art(self, control: _Control) -> bool:
        """A textura desta UI tem algo desenhado onde o controle da base recorta."""
        texture = control.texture.lower()
        if not control.states or not texture.endswith(".dds") or texture.startswith("slot"):
            return True
        size = self.size(texture)
        if size is None:
            return False
        art = self._art(self.reference_art.get(texture))
        mine = self._art(self.textures[texture])
        for left, top, width, height in control.states:
            if width <= 0 or height <= 0:
                continue
            area = slice(top, top + height), slice(left, left + width)
            expected = art[area] if art is not None else None
            if left + width > size[0] or top + height > size[1]:
                if expected is not None and expected.shape == (height, width):
                    return False
                continue  # a base também recorta fora da textura
            if expected is None or mine is None or expected.shape != (height, width) or width * height < 400:
                continue
            if expected.mean() > 0.2 and (mine[area] & expected).sum() < 0.6 * expected.sum():
                return False
        return True

    def _art(self, path: Path | None) -> np.ndarray | None:
        """Onde a textura tem alguma coisa desenhada."""
        if path is None:
            return None
        if path not in self._opaque:
            pixels = _pixels(path)
            self._opaque[path] = None if pixels is None else pixels[..., 3] > 0
        return self._opaque[path]

    def entries(self) -> list[game_updates.OfficialEntry]:
        """As janelas do jogo que ele carrega, em ordem."""
        found = sorted(game_updates.official_entries(self.game_dir).values(), key=lambda entry: entry.relative.lower())
        return [entry for entry in found if not self.loaded or Path(entry.relative).name.lower() in self.loaded]

    def missing_window(self, relative: str) -> Issue | None:
        if self.project.resolve(relative).is_file():
            return None
        if self.family.folder is None or not (self.family.folder / relative).is_file():
            return None
        return Issue("missing_window", relative, paintable=self.judge and missing_windows.can_import(self, relative))

    def run(self, progress: Callable[[int, int], None] | None = None) -> list[Issue]:
        issues: list[Issue] = []
        used: dict[str, list[Rect]] = {}
        backgrounds: dict[str, list[tuple[str, str, Rect]]] = {}
        entries = self.entries()
        for index, entry in enumerate(entries):
            if progress is not None:
                progress(index, len(entries))
            path = self.project.resolve(entry.relative)
            if not path.is_file():
                absent = self.missing_window(entry.relative)
                if absent is not None:
                    issues.append(absent)
                continue
            text = path.read_bytes().decode(UIDocument.encoding, "replace")
            reference = game_updates.reference_text(self.family.folder, entry.relative)
            if text != reference and text != game_updates.official_text_for(self.game_dir, entry.relative):
                try:
                    document = UIDocument.load(path, xml_encoding=False)
                    # Um ">" sobrando existe até na UI Violet e o jogo aceita; outro texto derruba o jogo.
                    broken = any(stray.strip("> \t\r\n") for _line, stray in document.stray_texts())
                except (DocumentError, OSError):
                    broken = True
                if broken:
                    issues.append(Issue("broken_xml", entry.relative, repairable=repaired_xml(path.read_bytes()) is not None))
            self._check_file(entry.relative, text, issues, used, backgrounds)
        self._check_textures(issues, used, backgrounds)
        return sorted(issues, key=lambda issue: (ORDER.index(issue.kind), issue.file.lower()))

    def _check_file(self, relative, text, issues, used, backgrounds) -> None:
        controls = _controls(text)
        if not controls:
            return
        reference = self.reference(relative)
        root = controls[0].rect
        reference_root = next((control.rect for control in reference.values() if control.is_root), root)
        official_text = game_updates.official_text_for(self.game_dir, relative) if self.family.folder is not None else None
        official = {control.window_id: control.style for control in _controls(official_text)} if official_text else {}
        images = [c for c in controls if c.visible and c.texture and c.states and c.style == "268435456" and not c.is_root]
        wrong, outside_texture, outside_window, outside_same, missing = [], {}, [], [], {}
        # Número repetido na janela: não dá para saber qual deles é o da base.
        repeated = {key for key, count in Counter(control.window_id for control in controls).items() if count > 1}
        for control in controls:
            known = reference.get(control.window_id)
            shown = control.visible and control.rect[2:] != (0, 0) or control.style == "33554432"
            if (
                known is not None and control.window_id not in repeated
                and shown and not control.is_root and control.style and known.style
                and control.style not in (known.style, official.get(control.window_id))
            ):
                wrong.append(control.window_id)
            texture = control.texture.lower()
            if not control.visible or not control.states or control.rect[2] <= 0 or control.rect[3] <= 0:
                continue
            if texture.startswith("slot") or not texture.endswith(".dds"):
                continue  # Slot32.dds é transparente: serve de "sem textura"
            size = self.size(texture)
            if size is None:
                if texture not in self.textures and texture not in self.official:
                    missing.setdefault(texture, []).append(control.window_id)
                continue
            if max(control.rect[2:]) <= _HIDDEN:
                continue
            if any(
                left < 0 or top < 0 or left + width > size[0] + _OVERFLOW or top + height > size[1] + _OVERFLOW
                for left, top, width, height in control.states
            ):
                inherited = self.family.folder is not None and known is not None and (
                    (known.texture.lower(), known.states) == (texture, control.states)
                )
                outside_texture.setdefault((texture, inherited), []).append(control.window_id)
                continue
            used.setdefault(texture, []).extend(control.states)
            if min(control.states[0][2:]) >= 200 and known is not None and known.texture.lower() == texture and known.states[:1] == control.states[:1]:
                backgrounds.setdefault(texture, []).append((relative, control.window_id, control.states[0]))
            # Longe demais é truque de quem quis esconder; perto da janela é botão solto.
            stacked = Path(relative).name.lower() in _STACKED  # as setas da escolha de personagem ficam embaixo do painel
            if not stacked and control.style in _BUTTONS and root[2] > 40 and root[3] > 40 and 0 < _gap(control, root) < 300:
                on_panel = any(_gap(control, image.rect) <= 0 for image in images)
                if not on_panel and not (known is not None and _gap(known, reference_root) > 0):
                    # no mesmo lugar da base: trocar pelo dela não muda nada
                    (outside_same if known is not None and known.rect == control.rect else outside_window).append(control.window_id)
        overlapping = self._old_layout(relative, controls) if self.family.folder is not None else []
        if not overlapping and reference and official and Path(relative).name.lower() not in _STACKED:
            # texto, slot e botão que o jogo não tem mais: ninguém os esconde e ficam por cima da janela
            gone = [
                control for control in controls
                if control.visible and control.style in _FUNCTIONAL and control.window_id not in reference
                and control.window_id not in official
            ]
            # texto extra costuma ser do autor; slot só existe quando o jogo põe algo nele
            if len(gone) >= _OBSOLETE and any(control.style == _SLOT for control in gone):
                overlapping = [control.window_id for control in gone]
        if overlapping:
            issues.append(Issue("old_layout", relative, overlapping, replaceable=self._can_replace(relative) or (
                self.judge and Path(relative).name.lower() not in _HUD and missing_windows.can_import(self, relative)
            )))
        for control, prediction in self.old_backgrounds(relative, controls):
            issues.append(Issue(
                "old_background", relative, [control.window_id], control.texture.lower(),
                paintable=prediction.trust >= _TRUST or (self.judge and self.can_paint() and self.gradient is not None),
            ))
        if self.family.folder is not None and not overlapping:
            ids, movable = self._no_room(relative, controls)
            if ids:
                issues.append(Issue("no_room", relative, ids, movable=movable))
        if wrong:
            issues.append(Issue("wrong_type", relative, wrong))
        silent = [
            control.window_id for control in controls
            if control.window_id in _NEEDS_MOUSE.get(Path(relative).name.lower(), ()) and control.style == _SLOT
            and _window_tag(text, control.window_id, r"(?![^>]*\bVisible\s*=)") is not None
        ]
        if silent:
            issues.append(Issue("no_mouse", relative, silent))
        if not overlapping:
            narrow = coins.plan(relative, controls, self.pixels, self.coin_row(relative)).fields
            if narrow:
                issues.append(Issue("narrow_gold", relative, narrow))
        if outside_window:
            issues.extend(self._split(Issue("outside_window", relative, outside_window)))
        if outside_same:
            issues.append(Issue("outside_window", relative, outside_same))
        for (texture, inherited), ids in outside_texture.items():
            issues.extend(self._split(Issue("outside_texture", relative, ids, texture, inherited)))
        issues.extend(Issue("missing_texture", relative, ids, texture) for texture, ids in missing.items())

    def _check_textures(self, issues, used, backgrounds) -> None:
        for texture, rects in used.items():
            pixels = _pixels(self.textures[texture])
            if pixels is None:
                continue
            guides = _guides(pixels)
            if guides.any() and any(guides[top:top + height, left:left + width].any() for left, top, width, height in rects):
                issues.append(Issue("guide_lines", texture, texture=texture))
            if texture in self.reference_art and texture in backgrounds:
                reference = _pixels(self.reference_art[texture])
                if reference is None:
                    continue
                for relative, window_id, (left, top, width, height) in backgrounds[texture]:
                    area = slice(top, top + height), slice(left, left + width)
                    if shift_between(pixels[area], reference[area]) != (0, 0):
                        issues.append(Issue("shifted", relative, [window_id], texture))


def missing_windows_of(project: project_module.Project) -> list[Issue]:
    """Só as janelas do jogo que a UI não tem, sem olhar as que ela já tem."""
    checker = _Checker(project)
    return [issue for entry in checker.entries() if (issue := checker.missing_window(entry.relative)) is not None]


def check(project: project_module.Project, progress: Callable[[int, int], None] | None = None, *, judge: bool = True) -> Report:
    """`judge=False`: só o que há de errado, sem ver o que dá para corrigir (bem mais rápido em UI com degradê)."""
    checker = _Checker(project, judge)
    issues = checker.run(progress)
    return Report(checker.family.name, checker.family.match, checker.family.base_available, issues)


# ---- correções -----------------------------------------------------------------
def repaired_xml(raw: bytes) -> bytes | None:
    """XML com atributos colados (`WindowID="1"WindowHeight="492"`) separados e sem texto solto antes
    ou entre as tags (`/>  Description="" />`); None se não basta isso."""
    fixed = re.sub(rb'"([A-Za-z_]\w*\s*=\s*")', rb'" \1', raw)
    text, kept, end = fixed.decode("latin-1"), [], None
    for match in ANY_TAG_RE.finditer(text):
        if end is not None:
            between = text[end:match.start()]
            kept.append(between if not between.strip() else re.sub(r"\S+[ \t]*", "", between).lstrip(" \t"))
        else:  # antes da primeira tag só vale a marca de codificação
            kept.append("\xef\xbb\xbf" if text.startswith("\xef\xbb\xbf") else "")
        kept.append(match.group())
        end = match.end()
    if end is not None:
        fixed = ("".join(kept) + text[end:]).encode("latin-1")
    if fixed == raw:
        return None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "janela.xml"
        path.write_bytes(fixed)
        try:
            UIDocument.load(path, xml_encoding=False)
        except (DocumentError, OSError):
            return None
    return fixed


def _replace_tag_values(block: str, values: dict[str, int]) -> str:
    """Troca atributos da primeira tag BaseWndProperty do bloco."""
    start = block.index("<BaseWndProperty")
    end = block.index(">", start) + 1
    tag = block[start:end]
    for name, value in values.items():
        tag, count = re.subn(rf'(\b{name}\s*=\s*")[^"]*(")', rf"\g<1>{value}\g<2>", tag)
        if not count:
            tag = re.sub(r"\s*/?>$", lambda match: f' {name}="{value}"' + match.group(), tag)
    return block[:start] + tag + block[end:]


def replace_controls(text: str, reference: str, ids: list[str], *, keep_geometry: bool) -> str:
    """Troca os controles pelos da referência; `keep_geometry` mantém o lugar e o tamanho que a UI usa."""
    known = {control.window_id: control for control in _controls(reference)}
    for control in sorted(_controls(text), key=lambda item: item.start, reverse=True):
        source = known.get(control.window_id)
        if control.window_id not in ids or source is None or "<Container_Node" in text[control.start:control.end]:
            continue
        left, top, width, height = control.rect
        block = game_updates.encodable(reference[source.start:source.end])
        if keep_geometry:
            block = _replace_tag_values(block, {
                "WindowLeft": left, "WindowTop": top,
                "WindowHeight": width or source.rect[2], "WindowWidth": height or source.rect[3],
            })
        # O pai é o que a UI já usava: o da referência pode nem existir nela.
        old_style, new_style = re.match(r"<Style\b[^>]*>", text[control.start:]), re.match(r"<Style\b[^>]*>", block)
        if old_style and new_style:
            block = _STYLE_RE.sub(f'CtrlType="{source.style}"', old_style.group(), count=1) + block[new_style.end():]
        text = text[:control.start] + block + text[control.end:]
    return text


def _move_controls(text: str, reference: str, ids: list[str]) -> str:
    """Lugar e tamanho da referência; cor, fonte e recorte continuam os da UI."""
    known = {control.window_id: control.rect for control in _controls(reference)}
    for control in sorted(_controls(text), key=lambda item: item.start, reverse=True):
        if control.window_id in ids and control.window_id in known:
            left, top, width, height = known[control.window_id]
            block = _replace_tag_values(text[control.start:control.end], {
                "WindowLeft": left, "WindowTop": top, "WindowHeight": width, "WindowWidth": height,
            })
            text = text[:control.start] + block + text[control.end:]
    return text


def _place(text: str, places: dict[str, Rect]) -> str:
    for control in sorted(_controls(text), key=lambda item: item.start, reverse=True):
        if control.window_id in places:
            left, top, width, height = places[control.window_id]
            block = _replace_tag_values(text[control.start:control.end], {
                "WindowLeft": left, "WindowTop": top, "WindowHeight": width, "WindowWidth": height,
            })
            text = text[:control.start] + block + text[control.end:]
    return text


def _widen_sort_button(text: str, button_id: str, like_id: str, rect: Rect) -> str:
    """O botão Organizar usa a arte e os estados do outro botão da mochila."""
    known = {control.window_id: control for control in _controls(text)}
    button, like = known[button_id], known[like_id]
    art = re.compile(r"<BackGroundMap\b.*?</BackGroundMap>", re.S), re.compile(r"<ButtonNode\b.*?</ButtonNode>", re.S)
    block, source = text[button.start:button.end], text[like.start:like.end]
    for tag in art:
        new = tag.search(source)
        if new is None or tag.search(block) is None:
            return text
        block = tag.sub(lambda _match, new=new: new.group(), block, count=1)
    return _place(text[:button.start] + block + text[button.end:], {button.window_id: rect})


def _use_texture(text: str, window_id: str, texture: str) -> str:
    """O controle passa a desenhar esta textura desde o canto."""
    control = next(item for item in _controls(text) if item.window_id == window_id)
    block = _TEXTURE_RE.sub(f'BGmap="{texture}"', text[control.start:control.end], count=1)
    tag = re.search(r"<NorUV\b[^>]*>", block)
    if tag is None:
        return text
    fixed = re.sub(r'(\bNorUV(?:Left|Top)\s*=\s*")[^"]*(")', r"\g<1>0\g<2>", tag.group())
    return text[:control.start] + block[:tag.start()] + fixed + block[tag.end():] + text[control.end:]


def _move_patches(text: str, ground_id: str, texture: str) -> str:
    """Retalho que repete um pedaço do fundo passa a recortar o fundo novo, no mesmo ponto."""
    ground = next(control for control in _controls(text) if control.window_id == ground_id)
    left, top = ground.rect[0], ground.rect[1]
    offset = ground.states[0][0] - left, ground.states[0][1] - top
    patches = [
        control for control in _controls(text)
        if control.window_id != ground_id and control.texture.lower() == ground.texture.lower() and len(control.states) == 1
        and control.states[0][2:] == control.rect[2:] and _gap(control, ground.rect) <= 0
        and min(control.rect[2:]) > 0 and (control.states[0][0] - control.rect[0], control.states[0][1] - control.rect[1])
        in (offset, (-left, -top))  # na base, o da loja ficou como se o fundo começasse no canto da textura
    ]
    for patch in patches:
        text = _fix_shift(_use_texture(text, patch.window_id, texture), patch.window_id, patch.rect[0] - left, patch.rect[1] - top)
    return text


def _window_tag(text: str, window_id: str, condition: str = "") -> re.Match | None:
    return re.search(rf'<BaseWndProperty\b{condition}[^>]*?\bWindowID\s*=\s*"{window_id}"[^>]*?(?=\s*/?>)', text)


def _accept_mouse(text: str, ids: list[str]) -> str:
    for window_id in ids:
        tag = _window_tag(text, window_id, r"(?![^>]*\bVisible\s*=)")
        if tag is not None:
            text = f'{text[:tag.end()]} Visible="1"{text[tag.end():]}'
    return text


def _fix_shift(text: str, window_id: str, dx: int, dy: int) -> str:
    control = next(item for item in _controls(text) if item.window_id == window_id)
    block = text[control.start:control.end]
    match = re.search(r"<NorUV\b[^>]*>", block)
    if match is None:
        return text
    tag = match.group()
    for side, delta in (("Left", dx), ("Top", dy)):
        value = _attribute(tag, f"NorUV{side}") + delta
        tag, count = re.subn(rf'(\bNorUV{side}\s*=\s*")[^"]*(")', rf"\g<1>{value}\g<2>", tag)
        if not count and delta:
            tag = tag.replace("<NorUV", f'<NorUV NorUV{side}="{value}"', 1)
    block = block[:match.start()] + tag + block[match.end():]
    return text[:control.start] + block + text[control.end:]


def _fix_gold(project: project_module.Project, checker: _Checker, relative: str, edit, changed: list[str]) -> None:
    """Refaz as linhas de moedas; relê a janela, que as outras correções podem ter trocado."""

    def art(texture: str) -> np.ndarray | None:
        try:
            return _pixels(project.resolve(texture))
        except (OSError, ValueError):
            return checker.pixels(texture)

    controls = _controls(project.resolve(relative).read_bytes().decode(UIDocument.encoding, "replace"))
    found = coins.plan(relative, controls, art, checker.coin_row(relative))
    for ground, pixels in found.grounds.values():
        width, height = ground.states[0][2:]
        # .dds próprio: outras janelas recortam a mesma textura
        name = f"bg-{Path(relative).stem.lower()}-{ground.window_id}.dds"
        with tempfile.TemporaryDirectory() as folder:
            staged = Path(folder) / name
            theme_engine.write_dds_bgra(staged, theme_engine.make_bgra32_dds_header(width, height), pixels, compress_large=False)
            project.write_from(name, staged)
        if ground.texture.lower() != name:
            edit(relative, lambda text, i=ground.window_id, name=name: _use_texture(_move_patches(text, i, name), i, name))
        changed.append(name)
    if found.places:
        edit(relative, lambda text: _place(text, found.places))
    if found.sort is not None:
        button, like, rect = found.sort
        edit(relative, lambda text: _widen_sort_button(text, button.window_id, like.window_id, rect))


def add_windows(
    project: project_module.Project, files: list[str], progress: Callable[[int, int], None] | None = None
) -> list[str]:
    """Traz só estas janelas, nas cores da UI. Nenhum arquivo que a UI já tem muda."""
    done = 0

    def step() -> None:
        nonlocal done
        done += 1
        if progress is not None:
            progress(done, len(files))

    return missing_windows.import_windows(_Checker(project), files, step, keep=True) if files else []


def rebuild_options(project: project_module.Project, relative: str) -> dict[str, bool]:
    checker = _Checker(project)
    if not missing_windows.layout(checker, relative):
        return {"paint": False, "copy": False}
    return {"paint": missing_windows.can_import(checker, relative), "copy": missing_windows.can_copy(checker, relative)}


def rebuild_window(project: project_module.Project, relative: str, mode: str) -> list[str]:
    """Refaz uma janela só, a partir da UI Violet: "paint" nas cores da UI, "copy" com a arte da Violet."""
    if mode not in ("paint", "copy"):
        raise ValueError(f"Modo desconhecido: {mode}")
    checker = _Checker(project)
    if mode == "copy":
        if not missing_windows.can_copy(checker, relative):
            raise ValueError("A UI Violet não tem esta janela.")
        return missing_windows.copy_window(checker, relative)
    # Textura que não veio com a UI foi pintada pelo editor: não vale como arte nem como exemplo das cores dela.
    for name in missing_windows.textures(checker, relative):
        if name in checker.textures and not project.came_with(name):
            del checker.textures[name]
    if not missing_windows.layout(checker, relative) or not missing_windows.can_import(checker, relative):
        raise ValueError("Não dá para pintar esta janela nas cores da UI.")
    return missing_windows.import_windows(checker, [relative], replace=True, keep=True)


def fix(
    project: project_module.Project, issues: list[Issue], progress: Callable[[int, int], None] | None = None
) -> list[str]:
    """Aplica as correções seguras e devolve os arquivos alterados. Quem chama guarda a versão antes."""
    from .document_session import save_document

    checker = _Checker(project)
    changed: list[str] = []
    done = 0

    def step() -> None:
        nonlocal done
        done += 1
        if progress is not None:
            progress(min(done, len(issues)), len(issues))

    def edit(relative: str, transform: Callable[[str], str]) -> None:
        target = project.ui_dir / relative
        document = UIDocument.load(target, source=project.read_path(target))
        before = document.render_text()
        after = transform(before)
        if after != before:
            save_document(document.with_text(after), project)
            changed.append(relative)

    replaced: set[str] = set()
    repainted: set[str] = set()
    for issue in sorted(issues, key=lambda issue: ORDER.index(issue.kind)):
        if not (issue.paintable or issue.kind == "guide_lines"):
            step()
        if issue.file in replaced | repainted:
            continue  # a janela inteira já veio da base
        if issue.kind == "old_layout" and issue.replaceable and checker.family.folder is not None:
            if not checker._can_replace(issue.file):  # falta arte: pinta como numa janela nova
                changed.extend(missing_windows.import_windows(checker, [issue.file], replace=True))
                repainted.add(issue.file)
                continue
            project.write_from(issue.file, checker.family.folder / issue.file)
            replaced.add(issue.file)
            changed.append(issue.file)
        elif issue.kind == "broken_xml":
            fixed = repaired_xml(project.resolve(issue.file).read_bytes())
            if fixed is not None:
                with tempfile.TemporaryDirectory() as folder:
                    staged = Path(folder) / Path(issue.file).name
                    staged.write_bytes(fixed)
                    project.write_from(issue.file, staged)
                changed.append(issue.file)
        elif issue.kind == "no_room":
            reference = game_updates.reference_text(checker.family.folder, issue.file)
            if reference and issue.movable:
                edit(issue.file, lambda text, reference=reference, ids=issue.ids: _move_controls(text, reference, ids))
        elif issue.kind == "no_mouse":
            edit(issue.file, lambda text, ids=issue.ids: _accept_mouse(text, ids))
        elif issue.kind == "wrong_type":
            reference = game_updates.reference_text(checker.family.folder, issue.file) or game_updates.official_text_for(
                checker.game_dir, issue.file
            )
            if reference:
                edit(issue.file, lambda text, reference=reference, ids=issue.ids: replace_controls(
                    text, reference, ids, keep_geometry=True))
        elif issue.from_family:
            reference = game_updates.reference_text(checker.family.folder, issue.file)
            if reference:
                edit(issue.file, lambda text, reference=reference, ids=issue.ids: replace_controls(
                    text, reference, ids, keep_geometry=False))
        elif issue.kind == "shifted" and issue.texture in checker.reference_art and issue.texture in checker.textures:
            mine, art = _pixels(checker.textures[issue.texture]), _pixels(checker.reference_art[issue.texture])
            text = checker.project.resolve(issue.file).read_bytes().decode(UIDocument.encoding, "replace")
            for control in _controls(text):
                if mine is None or art is None or control.window_id not in issue.ids or not control.states:
                    continue
                left, top, width, height = control.states[0]
                area = slice(top, top + height), slice(left, left + width)
                dx, dy = shift_between(mine[area], art[area])
                inside = 0 <= left + dx and 0 <= top + dy and left + dx + width <= mine.shape[1] and top + dy + height <= mine.shape[0]
                if (dx, dy) != (0, 0) and inside:
                    edit(issue.file, lambda text, i=control.window_id, x=dx, y=dy: _fix_shift(text, i, x, y))
    missing = [issue.file for issue in issues if issue.kind == "missing_window" and issue.paintable]
    if missing:
        changed.extend(missing_windows.import_windows(checker, missing, step))
    painted = replaced | repainted | {issue.file for issue in issues if issue.kind == "old_background" and issue.paintable}
    for relative in sorted(painted):
        if relative not in replaced | repainted:
            step()
        text = project.resolve(relative).read_bytes().decode(UIDocument.encoding, "replace")
        for control, prediction in checker.old_backgrounds(relative, _controls(text)):
            pixels = checker.ground(relative, control, prediction)
            if pixels is None:
                continue
            pixels[_guides(pixels)] = 0  # a textura de origem pode trazer linhas-guia
            height, width = pixels.shape[:2]
            # .dds próprio: outras janelas recortam a mesma textura
            name = f"bg-{Path(relative).stem.lower()}-{control.window_id}.dds"
            with tempfile.TemporaryDirectory() as folder:
                staged = Path(folder) / name
                theme_engine.write_dds_bgra(
                    staged, theme_engine.make_bgra32_dds_header(width, height), pixels, compress_large=False
                )
                project.write_from(name, staged)
            edit(relative, lambda text, i=control.window_id, name=name: _use_texture(_move_patches(text, i, name), i, name))
            changed.append(name)
    for issue in issues:
        if issue.kind == "narrow_gold":
            _fix_gold(project, checker, issue.file, edit, changed)
    # Por último: as medidas acima leem as texturas como estavam.
    guides = {issue.texture for issue in issues if issue.kind == "guide_lines"}
    for relative in missing:  # as janelas novas usam texturas que ninguém recortava antes
        for texture in missing_windows.textures(checker, relative) & set(checker.textures) - guides:
            pair = checker.art_pair(texture)
            if pair is not None and _guides(pair[1]).any():
                guides.add(texture)
    for texture in sorted(guides & set(checker.textures)):
        step()
        pixels = _pixels(checker.textures[texture])
        if pixels is None:
            continue
        pixels = pixels.copy()
        pixels[_guides(pixels)] = 0
        name = next(relative.as_posix() for relative in project.files() if relative.as_posix().lower() == texture)
        with tempfile.TemporaryDirectory() as folder:
            staged = Path(folder) / Path(name).name
            theme_engine.write_dds_bgra(
                staged, theme_engine.make_bgra32_dds_header(pixels.shape[1], pixels.shape[0]), pixels, compress_large=False
            )
            project.write_from(name, staged)
        changed.append(name)
    if progress is not None and issues:
        progress(len(issues), len(issues))
    return list(dict.fromkeys(changed))
