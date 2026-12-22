"""Verificação de uma UI: defeitos que só aparecem com o jogo aberto.

Cada achado aponta o arquivo e os controles. São defeitos vistos em UIs antigas da
comunidade: recorte fora da textura (o jogo dá a volta e desenha outro pedaço), linha-guia
verde esquecida na textura, controle de tipo errado, botão fora da janela, fundo desalinhado
e janelas que o jogo ganhou depois que a UI foi feita.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
import re
import struct
import tempfile

import numpy as np

from . import family_base, game_updates, gamedata, project as project_module, theme_engine
from .xml_document import DocumentError, UIDocument

GUIDE = (0, 255, 33)  # cor das linhas-guia das texturas da família da UI Violet
SHIFT = 3  # maior desalinhamento procurado, em pixels
FIXABLE = ("guide_lines", "wrong_type", "shifted")
ORDER = ("broken_xml", "wrong_type", "missing_texture", "outside_texture", "outside_window", "shifted", "guide_lines", "missing_window")

_STATE_RE = re.compile(r"<(\w+?)UV\b([^>]*)>")
_STYLE_RE = re.compile(r'\bCtrlType\s*=\s*"([^"]*)"')
_TEXTURE_RE = re.compile(r'\bBGmap\s*=\s*"([^"]*)"')
_BUTTONS = {"262144", "131072"}  # botão e botão de marcar/aba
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

    @property
    def fixable(self) -> bool:
        return self.kind in FIXABLE or self.from_family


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
    return found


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


def _guides(pixels: np.ndarray) -> np.ndarray:
    return (
        (pixels[..., 0] == GUIDE[0]) & (pixels[..., 1] == GUIDE[1]) & (pixels[..., 2] == GUIDE[2]) & (pixels[..., 3] > 0)
    )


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
    scores = {}
    for dy in range(-m, m + 1):
        for dx in range(-m, m + 1):
            moved = a[m + dy:height - m + dy, m + dx:width - m + dx]
            scores[dx, dy] = (moved & core).sum() / max(1, (moved | core).sum())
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


def _gap(control: _Control, root: Rect) -> int:
    """Distância entre o controle e a janela; 0 ou menos se encostam."""
    left, top, width, height = control.rect
    return max(root[0] - (left + width), left - (root[0] + root[2]), root[1] - (top + height), top - (root[1] + root[3]))


class _Checker:
    def __init__(self, project: project_module.Project) -> None:
        assert project.game_dir is not None
        self.project, self.game_dir = project, project.game_dir
        self.family = family_base.detect(self.game_dir, project.resolve)
        self.textures = {
            relative.as_posix().lower(): project.resolve(relative)
            for relative in project.files(refresh=True) if relative.suffix.lower() == ".dds"
        }
        self.loaded = _loaded_windows(self.game_dir)
        self.official = gamedata.official_ui_files(self.game_dir)
        self.sizes: dict[str, tuple[int, int] | None] = {}
        art = project_module.PROJECTS_ROOT / family_base.THEME_BASE
        self.reference_art = (
            {path.name.lower(): path for path in art.glob("*.dds")} if self.family.folder is not None and art.is_dir() else {}
        )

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
            left + width <= size[0] + _OVERFLOW and top + height <= size[1] + _OVERFLOW for left, top, width, height in known.states
        )

    def _split(self, issue: Issue) -> list[Issue]:
        """Separa os controles que a base da família resolve dos que pedem ajuste à mão."""
        ready = [window_id for window_id in issue.ids if not issue.inherited and self._family_has(issue.file, window_id)]
        rest = [window_id for window_id in issue.ids if window_id not in ready]
        return [replace(issue, ids=ready, from_family=True)] * bool(ready) + [replace(issue, ids=rest)] * bool(rest)

    def run(self, progress: Callable[[int, int], None] | None = None) -> list[Issue]:
        issues: list[Issue] = []
        used: dict[str, list[Rect]] = {}
        backgrounds: dict[str, list[tuple[str, str, Rect]]] = {}
        entries = sorted(game_updates.official_entries(self.game_dir).values(), key=lambda entry: entry.relative.lower())
        for index, entry in enumerate(entries):
            if progress is not None:
                progress(index, len(entries))
            if self.loaded and Path(entry.relative).name.lower() not in self.loaded:
                continue
            path = self.project.resolve(entry.relative)
            if not path.is_file():
                if self.family.folder is not None and (self.family.folder / entry.relative).is_file():
                    issues.append(Issue("missing_window", entry.relative))
                continue
            text = path.read_bytes().decode(UIDocument.encoding, "replace")
            reference = game_updates.reference_text(self.family.folder, entry.relative)
            if text != reference and text != game_updates.official_text_for(self.game_dir, entry.relative):
                try:
                    UIDocument.load(path, xml_encoding=False)
                except (DocumentError, OSError):
                    issues.append(Issue("broken_xml", entry.relative))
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
        wrong, outside_texture, outside_window, missing = [], {}, [], {}
        for control in controls:
            known = reference.get(control.window_id)
            shown = control.visible and control.rect[2:] != (0, 0) or control.style == "33554432"
            if (
                known is not None and shown and not control.is_root and control.style and known.style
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
            if control.style in _BUTTONS and root[2] > 40 and root[3] > 40 and 0 < _gap(control, root) < 300:
                on_panel = any(_gap(control, image.rect) <= 0 for image in images)
                if not on_panel and not (known is not None and _gap(known, reference_root) > 0):
                    outside_window.append(control.window_id)
        if wrong:
            issues.append(Issue("wrong_type", relative, wrong))
        if outside_window:
            issues.extend(self._split(Issue("outside_window", relative, outside_window)))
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


def check(project: project_module.Project, progress: Callable[[int, int], None] | None = None) -> Report:
    checker = _Checker(project)
    issues = checker.run(progress)
    return Report(checker.family.name, checker.family.match, checker.family.base_available, issues)


# ---- correções -----------------------------------------------------------------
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


def fix(project: project_module.Project, issues: list[Issue]) -> list[str]:
    """Aplica as correções seguras e devolve os arquivos alterados. Quem chama guarda a versão antes."""
    from .document_session import save_document

    checker = _Checker(project)
    changed: list[str] = []

    def edit(relative: str, transform: Callable[[str], str]) -> None:
        target = project.ui_dir / relative
        document = UIDocument.load(target, source=project.read_path(target))
        before = document.render_text()
        after = transform(before)
        if after != before:
            save_document(document.with_text(after), project)
            changed.append(relative)

    for issue in issues:
        if issue.kind == "wrong_type":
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
    # Por último: as medidas acima leem as texturas como estavam.
    for texture in {issue.texture for issue in issues if issue.kind == "guide_lines"} & set(checker.textures):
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
    return changed
