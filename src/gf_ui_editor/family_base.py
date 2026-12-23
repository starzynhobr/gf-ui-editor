"""Base de comparação das UIs da mesma família da UI Violet.

As UIs antigas da comunidade usam a mesma planta de textura da UI Violet (e da UI Black,
que tem os mesmos controles com outras cores), não a da UI Padrão: o mesmo controle recorta
a mesma área do .dds. Completar uma dessas UIs com os controles da UI Padrão deixa botões
soltos ou com pedaços errados de textura; os da Violet/Black encaixam.

Os XMLs dessas UIs não vêm na lista de arquivos do launcher. O editor os guarda em
`<projetos>/.family-base/<ui>/` quando o launcher as deixa aplicadas na pasta `UI/`.
Sem essa cópia, vale a que o estúdio de temas guardou em `.theme-bases/ui-violet/`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil

from . import game_updates, project as project_module
from .xml_document import UIDocument

BASE_FOLDER = ".family-base"
THEME_BASE = Path(".theme-bases") / "ui-violet"
LAUNCHER_UIS = ("black", "violet")  # valores de UIAplicada= no Launcher.ini
MIN_MATCH = 0.8  # recortes iguais aos da base para ser da família (as medidas passam de 97%)
MIN_LEAD = 0.2  # vantagem sobre a UI Padrão, que tem alguns recortes em comum
MIN_SAMPLES = 60
MIN_PLACED = 3  # controles no lugar da base (e não no da oficial) para a janela seguir a planta dela

_WINDOW_RE = re.compile(r"<BaseWndProperty\b[^>]*>")
_ID_RE = re.compile(r'\bWindowID\s*=\s*"([^"]*)"')
_TEXTURE_RE = re.compile(r'\bBGmap\s*=\s*"([^"]*)"')
_NORMAL_RE = re.compile(r"<NorUV\b([^>]*)>")
_NUMBER_RE = re.compile(r'\bNorUV(Left|Top|Width|Height)\s*=\s*"(-?\d+)"')

Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class Family:
    """Resultado da comparação: `folder` só existe quando a UI é da família e há base guardada."""

    name: str  # "violet", "official" ou "unknown"
    match: float = 0.0  # fração de recortes iguais aos da base da família
    folder: Path | None = None
    base_available: bool = False


def applied_launcher_ui(game_dir: Path) -> str:
    """UI que o launcher deixou na pasta `UI/`, ou "" se a escolhida ainda não foi aplicada."""
    values: dict[str, str] = {}
    try:
        lines = (game_dir / "Launcher.ini").read_text(encoding="latin-1").splitlines()
    except OSError:
        return ""
    for line in lines:
        key, separator, value = line.partition("=")
        if separator:
            values.setdefault(key.strip().lower(), value.strip().lower())
    applied = values.get("uiaplicada", "")
    return applied if applied == values.get("ui") else ""


def capture(game_dir: Path) -> str:
    """Guarda os XMLs da UI Violet/Black se ela é a UI aplicada. Devolve o nome dela ou ""."""
    name = applied_launcher_ui(game_dir)
    if name not in LAUNCHER_UIS:
        return ""
    target = project_module.PROJECTS_ROOT / BASE_FOLDER / name
    copied = False
    # Só nomes da lista do launcher: a pasta UI acumula sobras de outras ferramentas.
    for entry in game_updates.official_entries(game_dir).values():
        source, copy = game_dir / "UI" / entry.relative, target / entry.relative
        try:
            stat = source.stat()
            old = copy.stat() if copy.is_file() else None
            if old is not None and (old.st_size, old.st_mtime_ns) == (stat.st_size, stat.st_mtime_ns):
                continue
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copy)
            copied = True
        except OSError:
            continue
    if copied or not (target / ".captured").is_file():
        try:
            target.mkdir(parents=True, exist_ok=True)
            (target / ".captured").write_text(name, encoding="ascii")
        except OSError:
            pass
    return name


def theme_base() -> Path | None:
    """Cópia da UI Violet do estúdio de temas; None se não existe ou se outra UI foi gravada por cima."""
    from . import theme_engine

    folder = project_module.PROJECTS_ROOT / THEME_BASE
    if not folder.is_dir():
        return None
    overwritten = (folder / "uiobj02.dds").is_file() and not theme_engine.is_violet_art(folder)
    return None if overwritten else folder


def base_folder() -> Path | None:
    """A cópia mais recente entre Black e Violet; na falta delas, a do estúdio de temas."""
    root = project_module.PROJECTS_ROOT
    found = []
    for name in LAUNCHER_UIS:
        try:
            found.append((os.stat(root / BASE_FOLDER / name / ".captured").st_mtime_ns, root / BASE_FOLDER / name))
        except OSError:
            continue
    if found:
        return max(found)[1]
    theme = theme_base()
    return theme if theme is not None and any(theme.glob("*.xml")) else None


def family_folder(project: "project_module.Project | None") -> Path | None:
    """Base com que comparar o projeto (None se ele não é da família). Vale até a base mudar."""
    if project is None or project.game_dir is None:
        return None
    base = base_folder()
    if base is None:
        return None
    try:
        stamp = os.stat(base / ".captured").st_mtime_ns
    except OSError:
        stamp = 0
    key = (str(project.root), str(base), stamp)
    if key not in _families:
        _families.clear()
        _families[key] = detect(project.game_dir, project.resolve)
    return _families[key].folder


_families: dict[tuple[str, str, int], Family] = {}


def placement_text(family: Path | None, relative: str, own: str, official: str) -> str | None:
    """XML da Violet/Black de onde tirar os controles novos desta janela; None se a planta é a da oficial.

    Uma UI muito mexida não conta como da família no todo, mas quase sempre guarda as medidas da
    Violet em cada janela. Na oficial a mesma janela pode ser maior, e o controle cairia fora dela.
    """
    if family is not None:
        return game_updates.reference_text(family, relative)
    reference = game_updates.reference_text(base_folder(), relative)
    if reference is None:
        return None
    from . import ui_health

    mine, base, other = (
        {control.window_id: control.rect for control in ui_health._controls(text)} for text in (own, reference, official)
    )
    votes = [
        (rect == base[window_id], rect == other[window_id])
        for window_id, rect in mine.items()
        if window_id in base and window_id in other and base[window_id] != other[window_id]
    ]
    like_base, like_official = sum(vote[0] for vote in votes), sum(vote[1] for vote in votes)
    return reference if like_base >= MIN_PLACED and like_base > like_official else None


def insert_new_controls(
    project: "project_module.Project", family: Path | None, diffs: "list[game_updates.FileDiff]",
) -> tuple[list[str], int, list[str]]:
    """Coloca nos XMLs do projeto os controles que o jogo passou a exigir: (arquivos, controles, pulados)."""
    from .document_session import save_document

    fixed: list[str] = []
    skipped: list[str] = []
    total = 0
    for diff in diffs:
        official = game_updates.official_text_for(project.game_dir, diff.relative)
        if official is None:
            skipped.append(diff.relative)
            continue
        target = project.ui_dir / diff.relative
        document = UIDocument.load(target, source=project.read_path(target))
        text, inserted = game_updates.insert_with_family(
            document.render_text(), official,
            placement_text(family, diff.relative, document.render_text(), official),
            set(diff.new_ids), relative=diff.relative,
        )
        if inserted:
            save_document(document.with_text(text), project)
            fixed.append(diff.relative)
            total += len(inserted)
    return fixed, total, skipped


def base_text(folder: Path | None, relative: str) -> str | None:
    if folder is None:
        return None
    try:
        return (folder / relative).read_bytes().decode(UIDocument.encoding, "replace")
    except OSError:
        return None


def texture_rects(text: str) -> dict[str, tuple[str, Rect]]:
    """Textura e recorte normal de cada controle que desenha alguma coisa."""
    found: dict[str, tuple[str, Rect]] = {}
    windows = list(_WINDOW_RE.finditer(text))
    for index, window in enumerate(windows):
        end = windows[index + 1].start() if index + 1 < len(windows) else len(text)
        body = text[window.end():end]
        window_id, texture, normal = _ID_RE.search(window.group()), _TEXTURE_RE.search(body), _NORMAL_RE.search(body)
        if window_id is None or texture is None or normal is None or texture[1].lower().startswith("slot"):
            continue
        values = {name: int(value) for name, value in _NUMBER_RE.findall(normal[1])}
        rect = tuple(values.get(name, 0) for name in ("Left", "Top", "Width", "Height"))
        if rect[2] > 1 and rect[3] > 1:
            found[window_id[1]] = (texture[1].lower(), rect)
    return found


def _same(mine: dict, reference: dict) -> tuple[int, int]:
    shared = [key for key in mine if key in reference and mine[key][0] == reference[key][0]]
    return sum(mine[key][1] == reference[key][1] for key in shared), len(shared)


def detect(game_dir: Path, ui_dir: Path | Callable[[str], Path]) -> Family:
    """Diz a família da UI comparando os recortes de textura, que não dependem das cores."""
    folder = base_folder()
    # Cópia da Padrão pela metade (jogo com uma UI customizada aplicada): só os arquivos que a UI
    # tem iguais sobram, e a comparação diria "Padrão" para qualquer uma.
    official_ready = game_updates.reference_ready(game_dir)
    base_same = base_total = official_same = official_total = 0
    for entry in game_updates.official_entries(game_dir).values():
        path = ui_dir(entry.relative) if callable(ui_dir) else ui_dir / entry.relative
        try:
            mine = texture_rects(path.read_bytes().decode(UIDocument.encoding, "replace"))
        except (OSError, ValueError):
            continue
        if not mine:
            continue
        for text, is_base in (
            (base_text(folder, entry.relative), True),
            (game_updates.official_text_for(game_dir, entry.relative) if official_ready else None, False),
        ):
            if text is None:
                continue
            same, total = _same(mine, texture_rects(text))
            if is_base:
                base_same, base_total = base_same + same, base_total + total
            else:
                official_same, official_total = official_same + same, official_total + total
    match = base_same / base_total if base_total else 0.0
    official = official_same / official_total if official_total else 0.0
    if base_total >= MIN_SAMPLES and match >= MIN_MATCH and match - official >= MIN_LEAD:
        return Family("violet", match, folder, True)
    if official_total >= MIN_SAMPLES and official >= MIN_MATCH:
        return Family("official", match, None, folder is not None)
    return Family("unknown", match, None, folder is not None)
