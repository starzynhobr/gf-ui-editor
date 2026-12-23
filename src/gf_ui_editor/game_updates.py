"""Controles que a UI oficial do jogo tem e uma UI custom não.

O launcher guarda em `GameDataFileList.txt` o tamanho e o CRC32 de cada arquivo
oficial (`UI\\BasicChar.xml|31651|E01700FF|…`). Sempre que um XML em `<jogo>/UI`
bate com essa lista ele é a versão oficial atual, e uma cópia vai para o cache
por CRC (`<projetos>/.official-ui/`), junto com a ordem em que cada versão foi
vista. O launcher sobrescreve `UI/` com a UI custom escolhida.

Faltar um controle do oficial não quer dizer que algo quebrou: quem redesenha a
UI remove controles de propósito. Só são "novos" (e só esses geram aviso) os
WindowIDs que surgiram de uma versão oficial para a seguinte, seja no histórico
do cache, seja comparando com a versão oficial de onde o projeto partiu. Os
demais aparecem como "outros que o oficial tem", sem nada marcado.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Callable
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zlib

from . import gamedata, project as project_module, storage
from .xml_document import ANY_TAG_RE, UIDocument, _kind_for


FILE_LIST = "GameDataFileList.txt"
CACHE_FOLDER = ".official-ui"
VERSIONS = "versions.json"
_NAME_RE = re.compile(r"<\s*/?\s*([A-Za-z_][\w.-]*)")
_WINDOW_ID_RE = re.compile(r'\bWindowID\s*=\s*"([^"]*)"')
_CHILD_CNT_RE = re.compile(r'(\bChild_Cnt\s*=\s*")(\d+)(")')
_CPP_RE = re.compile(r"([A-Za-z_]\w*\.cpp)\b", re.IGNORECASE)
_ID_RE = re.compile(r"\bID\s*=\s*(\d+)", re.IGNORECASE)


# Controles que o jogo passou a exigir em atualizações anteriores ao histórico de
# versões oficiais do editor (sem a versão antiga guardada, não dá para deduzi-los).
# Atualização de 24/10/2026: o MiniInfo procura 5130, 5131 e 5132 no BasicChar.
KNOWN_UPDATE_IDS: dict[str, frozenset[str]] = {
    "basicchar.xml": frozenset({"5130", "5131", "5132"}),
    "beaststowerregister.xml": frozenset({"1100", "1200", "1300"}),
    "channelgroup.xml": frozenset({"1015", "2015"}),
    "collection.xml": frozenset({"1000", "1001", "1100", "1101"}),
    "combine.xml": frozenset({"3260", "3270"}),
    "commoninvite.xml": frozenset({"6005"}),
    "cook.xml": frozenset({"50000", "50001", "50002", "50003", "50004", "50005"}),
    "elfattack.xml": frozenset({"11005", "11006", "11007"}),
    # Violet.dll limita a mochila do sprite a 15 linhas e usa este TrackNode
    # para alcançar as linhas restantes. UIs antigas não têm a rolagem.
    "elfinventory.xml": frozenset({"9547"}),
    "elflotterylist.xml": frozenset({"3070"}),
    "elfui.xml": frozenset({"2020", "2021", "10310", "10800", "10801"}),
    "equipment.xml": frozenset({"5002"}),
    "inventory.xml": frozenset({"8000"}),
    "itemexchange.xml": frozenset({"503", "504", "4003", "4004", "20004", "20005", "20006", "20007"}),
    "itemmallhot.xml": frozenset({"204"}),
    "itemmallnewdetail.xml": frozenset({"10002", "21004", "21005", "33004", "34004", "35001", "35002", "35003", "35004"}),
    "loginwnd.xml": frozenset({"30000", "40000"}),
    # FunctionWnd.cpp fecha o jogo ao carregar a UI sem estes três.
    "menu.xml": frozenset({"3004", "5081", "5091"}),
    "option_case.xml": frozenset({"10003"}),
    "option_ui.xml": frozenset({"3028", "3029", "3030", "3031", "4025", "4026", "4027", "4028", "8113", "8114"}),
    # VideoSetWnd.cpp avisa "Child control can not found" sem as linhas novas das opções de vídeo.
    "option_video.xml": frozenset(
        {"39", "40", "41", "42", "43", "44", "45", "2800", "2900", "3000", "3100", "3200", "3300"}
    ),
    "radar.xml": frozenset({"4080", "4090"}),
    "rainbowroadgamewnd.xml": frozenset(str(i) for i in range(2040, 2064)),
    "rainbowroadtypewnd.xml": frozenset({"3005", "3006", "9002"}),
    "rankinfo.xml": frozenset({"8021", "8022"}),
    "recommendedeventsnew.xml": frozenset({"2006", "8011"}),
    "spellaa.xml": frozenset({"2091"}),
    "strengthen.xml": frozenset({"4040"}),
    "systemwnd.xml": frozenset({"2050"}),
    "territory.xml": frozenset({"1303", "1304", "1305", "1306", "2310", "2311", "2312", "2313"}),
    "transport.xml": frozenset({"4059", "4060"}),
    "worldmap4.xml": frozenset({"4059", "4060"}),
}

# Controles que, quando inseridos em uma UI que não os tinha, entram ocultos
# (Visible="0" e dimensões/recortes 0×0) para não desenhar elementos flutuando
# fora do layout da UI custom (ex.: barra de rolagem do ElfInventory).
# UIs que já têm o controle nunca passam por insert_controls e ficam intactas.
# O jogo usa o 8112 do Option_ui (UISetingWnd.cpp) sem testar se existe: sem ele,
# fecha ao carregar a UI. Os demais são fundos e molduras que as UIs antigas que
# funcionam trazem como marcadores 0×0.
HIDDEN_ON_INSERT_IDS: dict[str, frozenset[str]] = {
    "elfinventory.xml": frozenset({"9547"}),
    "elflotterylist.xml": frozenset({"300"}),
    "itemexchange.xml": frozenset({"28", "29", "31"}),
    "itemmallnewdetail.xml": frozenset({"1008", "2001", "2002", "2003", "2004"}),
    "lotterygo.xml": frozenset({"3007"}),
    "option_ui.xml": frozenset({"8013", *(str(i) for i in range(8100, 8115))}),
    "rainbowroadgamewnd.xml": frozenset(str(i) for i in range(3040, 3064)),
    "rainbowroadtypewnd.xml": frozenset({"1008", "1009"}),
    "worldmap4.xml": frozenset({"20059", "20060"}),
}
for _name, _ids in HIDDEN_ON_INSERT_IDS.items():
    KNOWN_UPDATE_IDS[_name] = KNOWN_UPDATE_IDS.get(_name, frozenset()) | _ids

# O mesmo, vindo do app-manifest.json do repositório: vale sem lançar versão (remote_manifest.py).
_remote_required: dict[str, frozenset[str]] = {}
_remote_hidden: dict[str, frozenset[str]] = {}


def set_remote_ids(required: dict[str, frozenset[str]], hidden: dict[str, frozenset[str]]) -> bool:
    """Troca a lista remota; True se ela mudou."""
    global _remote_required, _remote_hidden
    if required == _remote_required and hidden == _remote_hidden:
        return False
    _remote_required, _remote_hidden = dict(required), dict(hidden)  # troca inteira: outra thread pode estar lendo
    return True


def load_remote_ids(prefs) -> None:
    """A última lista baixada, para valer também sem internet."""
    from .remote_manifest import clean_controls

    try:
        saved = json.loads(prefs.get("required_controls") or "{}")
    except ValueError:
        saved = {}
    saved = saved if isinstance(saved, dict) else {}
    set_remote_ids(clean_controls(saved.get("required")), clean_controls(saved.get("hidden")))


def store_remote_ids(prefs, required: dict[str, frozenset[str]], hidden: dict[str, frozenset[str]]) -> bool:
    """Guarda e passa a usar a lista do manifesto; True se ela mudou."""
    if not set_remote_ids(required, hidden):
        return False
    plain = [{name: sorted(ids) for name, ids in sorted(group.items())} for group in (required, hidden)]
    prefs.set("required_controls", json.dumps({"required": plain[0], "hidden": plain[1]}))
    return True


def hidden_ids(name: str) -> frozenset[str]:
    return HIDDEN_ON_INSERT_IDS.get(name.lower(), frozenset()) | _remote_hidden.get(name.lower(), frozenset())


def required_ids(name: str) -> frozenset[str]:
    """Controles deste XML que o jogo procura: a lista do programa mais a do repositório."""
    return KNOWN_UPDATE_IDS.get(name.lower(), frozenset()) | _remote_required.get(name.lower(), frozenset()) | hidden_ids(name)


# Controle da base da família (UI Violet/Black) que UIs testadas no jogo não têm e
# funcionam sem. As imagens nem entram aqui: ver `_family_required`.
FAMILY_OPTIONAL_IDS: dict[str, frozenset[str]] = {
    "equipment.xml": frozenset({"20001"}),
}

_HIDE_ATTR_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r'\bVisible\s*=\s*"1"'), 'Visible="0"'),
    (re.compile(r'\bWindowWidth\s*=\s*"\d+"'), 'WindowWidth="0"'),
    (re.compile(r'\bWindowHeight\s*=\s*"\d+"'), 'WindowHeight="0"'),
    (re.compile(r'\b(\w+UV(?:Width|Height))\s*=\s*"\d+"'), r'\1="0"'),
)


def _hide_control_block(block: str) -> str:
    for pattern, replacement in _HIDE_ATTR_PATTERNS:
        block = pattern.sub(replacement, block)
    return block


@dataclass(frozen=True)
class OfficialEntry:
    relative: str  # "BasicChar.xml" ou "sub/arquivo.xml", relativo a UI/
    size: int
    crc: str


@dataclass(frozen=True)
class ControlInfo:
    window_id: str
    kind: str
    texture: str
    position: tuple[int, int]
    size: tuple[int, int]


@dataclass
class FileDiff:
    relative: str
    new_ids: list[str] = field(default_factory=list)  # vieram de uma atualização: certeza
    other_ids: list[str] = field(default_factory=list)  # o oficial tem; podem ter sido removidos
    missing_file: bool = False


def _crc(data: bytes) -> str:
    return f"{zlib.crc32(data) & 0xFFFFFFFF:08X}"


# ---- UI oficial ---------------------------------------------------------------
# Caches por arquivo, valendo enquanto data e tamanho não mudam: a comparação com a
# UI oficial consultava estes arquivos uma vez por XML e travava o começo do editor.
_entries_cache: dict[str, tuple[tuple[int, int], dict[str, "OfficialEntry"]]] = {}
_versions_cache: tuple[Path, dict[str, list[str]]] | None = None
_cached_names: tuple[Path, int, frozenset[str]] | None = None


def _signature(path: Path) -> tuple[int, int] | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def official_entries(game_dir: Path) -> dict[str, OfficialEntry]:
    """XMLs oficiais da UI segundo o launcher, por nome relativo em minúsculas."""
    path = game_dir / FILE_LIST
    signature = _signature(path)
    if signature is None:
        return {}
    cached = _entries_cache.get(str(path))
    if cached is not None and cached[0] == signature:
        return cached[1]
    try:
        lines = path.read_text(encoding="latin-1").splitlines()
    except OSError:
        return {}
    entries: dict[str, OfficialEntry] = {}
    for line in lines:
        parts = line.split("|")
        if len(parts) < 3:
            continue
        name = parts[0].replace("\\", "/")
        if not name.lower().startswith("ui/") or not name.lower().endswith(".xml"):
            continue
        try:
            size = int(parts[1])
        except ValueError:
            continue
        entries[name[3:].lower()] = OfficialEntry(name[3:], size, parts[2].strip().upper())
    _entries_cache[str(path)] = (signature, entries)
    return entries


def cache_dir() -> Path:
    return project_module.PROJECTS_ROOT / CACHE_FOLDER


def cache_ui_file(source: Path, entry: tuple[int, str], projects_root: Path) -> str:
    """Pin a verified official file in the shared cache and return its blob name."""
    size, crc = entry
    data = source.read_bytes()
    if len(data) != size or _crc(data) != crc:
        raise ValueError(f"O arquivo mudou durante a leitura: {source}")
    return _cache_blob(data, crc, projects_root / CACHE_FOLDER).name


def _cache_blob(data: bytes, crc: str, folder: Path) -> Path:
    legacy = folder / f"{crc}.xml"
    target = legacy if legacy.is_file() else folder / f"{crc}.bin"
    if target.is_file():
        if target.read_bytes() != data:
            raise ValueError(f"Conteúdo incompatível no cache oficial: {target}")
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent)
    staged = Path(name)
    try:
        with os.fdopen(fd, "wb") as temporary:
            temporary.write(data)
        # Publish an immutable file without overwriting a concurrent writer.
        try:
            project_module._install_new_file(staged, target)
        except FileExistsError:
            if target.read_bytes() != data:
                raise ValueError(f"Conteúdo incompatível no cache oficial: {target}")
    finally:
        staged.unlink(missing_ok=True)
    return target


def _versions() -> dict[str, list[str]]:
    """CRCs já vistos de cada XML oficial (banco compartilhado), lidos uma vez por sessão."""
    global _versions_cache
    root = project_module.PROJECTS_ROOT
    if _versions_cache is None or _versions_cache[0] != root:
        store = storage.SharedStore(root)
        legacy = cache_dir() / VERSIONS
        if legacy.is_file():
            # versions.json de versões anteriores do editor: importa uma vez e guarda o original.
            try:
                data = json.loads(legacy.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    store.import_official_versions(data)
            except (OSError, ValueError):
                pass
            legacy.replace(legacy.with_name(legacy.name + ".migrated"))
        _versions_cache = (root, store.official_versions())
    return _versions_cache[1]


def _record_version(relative: str, crc: str) -> None:
    global _versions_cache
    versions = _versions()
    key = relative.lower()
    if crc in versions.get(key, []):
        return
    storage.SharedStore(project_module.PROJECTS_ROOT).add_official_version(key, crc)
    _versions_cache = (project_module.PROJECTS_ROOT, {**versions, key: [*versions.get(key, []), crc]})


def _cached_crc_names() -> frozenset[str]:
    """Nomes (em maiúsculas) dos arquivos no cache oficial.

    A pasta muda de data quando ganha um arquivo: lista uma vez em vez de um stat por CRC.
    """
    global _cached_names
    folder = cache_dir()
    try:
        modified = os.stat(folder).st_mtime_ns
    except OSError:
        return frozenset()
    if _cached_names is None or _cached_names[:2] != (folder, modified):
        with os.scandir(folder) as entries:
            _cached_names = (folder, modified, frozenset(entry.name.upper() for entry in entries))
    return _cached_names[2]


def cached_version(crc: str) -> Path | None:
    names = _cached_crc_names()
    return next((cache_dir() / f"{crc}.{ext}" for ext in ("xml", "bin") if f"{crc}.{ext}".upper() in names), None)


def official_xml(game_dir: Path, entry: OfficialEntry) -> Path | None:
    """Cópia da versão oficial atual; guarda no cache quando `UI/` ainda a tem."""
    cached = cached_version(entry.crc)
    if cached is not None:
        try:
            _record_version(entry.relative, entry.crc)
        except OSError:
            pass
        return cached
    source = game_dir / "UI" / entry.relative
    try:
        if source.stat().st_size != entry.size:
            return None
        data = source.read_bytes()
    except OSError:
        return None
    if _crc(data) != entry.crc:
        return None
    try:
        target = _cache_blob(data, entry.crc, cache_dir())
        _record_version(entry.relative, entry.crc)
    except (OSError, ValueError):
        return source
    return target


def snapshot_official_ui(game_dir: Path, *, textures: bool = True) -> tuple[int, int]:
    """Guarda XMLs e texturas oficiais disponíveis. Os totais são dos XMLs de referência.

    Na primeira vez as texturas (milhares de ícones e mapas) levam mais de um minuto: quem só vai
    comparar controles passa `textures=False` e as guarda depois.
    """
    entries = official_entries(game_dir)
    available = sum(1 for entry in entries.values() if official_xml(game_dir, entry) is not None)
    if not textures:
        return available, len(entries)
    official = gamedata.official_ui_files(game_dir)
    names = set(_cached_crc_names())
    ui = game_dir / "UI"
    for folder, _, files in os.walk(ui):
        directory = Path(folder)
        for name in files:
            path = directory / name
            if path.suffix.lower() not in (".dds", ".tga"):
                continue
            key = path.relative_to(ui).as_posix().lower()
            entry = official.get(key)
            if entry is None or any(f"{entry[1]}.{ext}" in names for ext in ("XML", "BIN")):
                continue
            if gamedata.is_official(path, key, official):
                try:
                    names.add(cache_ui_file(path, entry, project_module.PROJECTS_ROOT).upper())
                except (OSError, ValueError):
                    continue  # The installed UI can change while the launcher is running.
    return available, len(entries)


def cached_count(game_dir: Path) -> tuple[int, int]:
    """(XMLs oficiais atuais já guardados no cache, total na lista do launcher). Não lê a pasta UI."""
    entries = official_entries(game_dir)
    names = _cached_crc_names()
    return sum(1 for entry in entries.values() if {f"{entry.crc}.XML", f"{entry.crc}.BIN"} & names), len(entries)


def reference_ready(game_dir: Path) -> bool:
    """A cópia oficial serve de referência: a lista do launcher às vezes cita arquivos que
    nem a UI Padrão traz iguais (ex.: Team.bckp.xml), então não se exige 100%."""
    cached, total = cached_count(game_dir)
    return total > 0 and cached >= total * 0.9


def previous_official(entry: OfficialEntry) -> Path | None:
    """Versão oficial vista antes da atual (a de antes da última atualização)."""
    seen = _versions().get(entry.relative.lower(), [])
    if entry.crc not in seen:
        return None
    for crc in reversed(seen[: seen.index(entry.crc)]):
        path = cached_version(crc)
        if path is not None:
            return path
    return None


def official_version_of(data: bytes) -> Path | None:
    """O arquivo do cache igual a `data`, se `data` for uma versão oficial já vista."""
    return cached_version(_crc(data))


# ---- estrutura do XML por texto (preserva bytes) -------------------------------
@dataclass
class _Node:
    name: str
    start: int
    open_end: int
    end: int = -1
    window_id: str | None = None
    children: list["_Node"] | None = None


def _parse(text: str) -> _Node:
    root = _Node("#document", 0, 0, len(text), children=[])
    stack = [root]
    for match in ANY_TAG_RE.finditer(text):
        tag = match.group(0)
        if tag.startswith(("<?", "<!")):
            continue
        name_match = _NAME_RE.match(tag)
        if name_match is None:
            continue
        name = name_match.group(1)
        if tag.startswith("</"):
            while len(stack) > 1:
                node = stack.pop()
                node.end = match.end()
                if node.name == name:
                    break
            continue
        id_match = _WINDOW_ID_RE.search(tag)
        node = _Node(name, match.start(), match.end(), window_id=id_match.group(1) if id_match else None, children=[])
        stack[-1].children.append(node)
        if tag.rstrip().endswith("/>"):
            node.end = match.end()
        else:
            stack.append(node)
    for node in stack[1:]:
        node.end = len(text)
    return root


def _containers(node: _Node, owner: str | None = None) -> list[tuple[str | None, _Node]]:
    """(WindowID do BaseWndProperty dono, Container_Node) em ordem de documento."""
    found = []
    for child in node.children or []:
        if child.name == "Container_Node":
            found.append((owner, child))
        found.extend(_containers(child, child.window_id if child.name == "BaseWndProperty" else owner))
    return found


def _blocks(container: _Node) -> list[tuple[str, int, int]]:
    """(WindowID, início, fim) de cada controle; o início inclui o <Style> que o precede."""
    blocks = []
    children = container.children or []
    for index, child in enumerate(children):
        if child.name != "BaseWndProperty" or child.window_id is None:
            continue
        start = child.start
        if index > 0 and children[index - 1].name == "Style":
            start = children[index - 1].start
        blocks.append((child.window_id, start, child.end))
    return blocks


def _line_indent(text: str, position: int) -> str:
    line_start = text.rfind("\n", 0, position) + 1
    indent = text[line_start:position]
    return indent if not indent.strip() else ""


def window_ids(text: str) -> set[str]:
    return {window_id for _owner, node in _containers(_parse(text)) for window_id, _s, _e in _blocks(node)}


def missing_controls(project_text: str, official_text: str) -> list[str]:
    """WindowIDs que o oficial tem e o projeto não, contêiner por contêiner, em ordem."""
    return _plan(project_text, official_text, None)[1]


_LEADING_STYLE_RE = re.compile(r"^(\s*<Style\b[^>]*>)")
_PARENT_NODE_ATTR_RE = re.compile(r'\s*\bParentNode\s*=\s*"([^"]*)"')


def _defined_window_ids(node: _Node, before: int | None = None) -> set[str]:
    found: set[str] = set()
    for child in node.children or []:
        if child.name == "BaseWndProperty" and child.window_id is not None:
            if before is None or child.start <= before:
                found.add(child.window_id)
        found.update(_defined_window_ids(child, before))
    return found


def _strip_dangling_parent(block: str, available_ids: set[str]) -> str:
    """Remove ParentNode do <Style> inicial quando o controle pai não existe (ou vem depois)."""
    match = _LEADING_STYLE_RE.match(block)
    if match is None:
        return block
    style_tag = match.group(1)
    parent = _PARENT_NODE_ATTR_RE.search(style_tag)
    if parent is None or parent.group(1) in available_ids:
        return block
    new_tag = _PARENT_NODE_ATTR_RE.sub("", style_tag, count=1)
    return new_tag + block[match.end(1):]


def encodable(block: str) -> str:
    """Bloco que dá para gravar: XMLs do servidor trazem acentos fora do Big5, lidos como U+FFFD."""
    return block.replace("\ufffd", "?")


def _plan(
    project_text: str,
    official_text: str,
    wanted: set[str] | None,
    hidden_ids: frozenset[str] = frozenset(),
) -> tuple[list[tuple[int, int, str]], list[str]]:
    project_root = _parse(project_text)
    found = _containers(project_root)
    project_containers = {owner: node for owner, node in found}
    nl = "\r\n" if "\r\n" in project_text else "\n"
    edits: list[tuple[int, int, str]] = []
    missing: list[str] = []
    for index, (owner, official) in enumerate(_containers(_parse(official_text))):
        mine = project_containers.get(owner)
        if mine is None and index == 0 and found:
            # A janela principal é a mesma ainda que o número mude (Option_video: 8000 na oficial, 1 nas antigas).
            owner, mine = found[0]
        if mine is None:
            continue
        my_blocks = {window_id: (start, end) for window_id, start, end in _blocks(mine)}
        available_ids = _defined_window_ids(project_root, before=mine.open_end)
        if owner is not None:
            available_ids.add(owner)
        anchor_end = mine.open_end
        anchor_indent = None
        pending: list[str] = []
        added = 0
        for window_id, start, end in _blocks(official):
            if window_id in my_blocks:
                if pending:
                    edits.append((anchor_end, anchor_end, "".join(pending)))
                    pending = []
                my_start, anchor_end = my_blocks[window_id]
                available_ids.add(window_id)
                anchor_indent = _line_indent(project_text, my_start)
                continue
            missing.append(window_id)
            if wanted is not None and window_id not in wanted:
                continue
            block = encodable(official_text[start:end]).replace("\r\n", "\n").replace("\n", nl)
            block = _strip_dangling_parent(block, available_ids)
            if window_id in hidden_ids:
                block = _hide_control_block(block)
            indent = anchor_indent if anchor_indent is not None else _line_indent(official_text, start)
            pending.append(nl + indent + block)
            if window_id not in hidden_ids:  # filho de pai oculto sumiria junto
                available_ids.add(window_id)
            added += 1
        if pending:
            edits.append((anchor_end, anchor_end, "".join(pending)))
        if added:
            open_tag = project_text[mine.start:mine.open_end]
            count = _CHILD_CNT_RE.search(open_tag)
            if count is not None:
                new_tag = open_tag[:count.start(2)] + str(int(count.group(2)) + added) + open_tag[count.end(2):]
                edits.append((mine.start, mine.open_end, new_tag))
    return edits, missing


def insert_controls(
    project_text: str,
    official_text: str,
    ids: set[str] | None = None,
    *,
    relative: str | None = None,
) -> tuple[str, list[str]]:
    """Texto com os controles do oficial que faltam (só `ids`, se dado) na mesma posição.

    O Child_Cnt de cada contêiner cresce na mesma medida; o resto não muda.
    Controles listados em `HIDDEN_ON_INSERT_IDS` entram ocultos apenas quando faltavam.
    """
    hidden = hidden_ids(Path(relative.replace("\\", "/")).name) if relative else frozenset()
    edits, missing = _plan(project_text, official_text, ids, hidden)
    text = project_text
    for start, end, replacement in sorted(edits, key=lambda edit: (edit[0], edit[1]), reverse=True):
        text = text[:start] + replacement + text[end:]
    inserted = [window_id for window_id in missing if ids is None or window_id in ids]
    return text, inserted


def reference_text(family_dir: Path | None, relative: str) -> str | None:
    """O XML da base da família (UI Violet/Black) correspondente, se houver."""
    if family_dir is None:
        return None
    try:
        return (family_dir / relative).read_bytes().decode(UIDocument.encoding, "replace")
    except OSError:
        return None


def missing_with_family(project_text: str, official_text: str, family_text: str | None) -> tuple[list[str], list[str]]:
    """(faltam em relação à base da família, faltam só em relação ao oficial)."""
    family = missing_controls(project_text, family_text) if family_text is not None else []
    seen = set(family)
    return family, [window_id for window_id in missing_controls(project_text, official_text) if window_id not in seen]


def _family_required(relative: str, family_text: str | None, ids: list[str]) -> list[str]:
    """Dos `ids` que a base da família tem, os que valem como falta de verdade.

    Imagem é fundo ou moldura: as UIs antigas a desenham na própria janela, e inserir a da
    base cobriria a arte delas. As que o jogo exige estão em `KNOWN_UPDATE_IDS`.
    """
    if family_text is None or not ids:
        return []
    optional = FAMILY_OPTIONAL_IDS.get(relative.lower(), frozenset())
    infos = control_info(family_text, ids)
    return [
        window_id for window_id in ids
        if window_id not in optional and window_id in infos and infos[window_id].kind not in ("image", "panel")
    ]


def insert_with_family(
    project_text: str,
    official_text: str,
    family_text: str | None,
    ids: set[str] | None,
    *,
    relative: str,
) -> tuple[str, list[str]]:
    """Insere os controles tirando da base da família o que ela tem e do oficial o resto.

    A base da família tem a mesma planta de textura da UI, então os controles dela entram
    como são; só os que vêm do oficial seguem `HIDDEN_ON_INSERT_IDS`.
    """
    inserted: list[str] = []
    if family_text is not None:
        project_text, inserted = insert_controls(project_text, family_text, ids)
    text, rest = insert_controls(project_text, official_text, ids, relative=relative)
    return text, inserted + rest


def control_info(official_text: str, ids: list[str]) -> dict[str, ControlInfo]:
    """Tipo, textura e posição dos controles `ids` no XML oficial."""
    infos: dict[str, ControlInfo] = {}
    wanted = set(ids)
    for _owner, node in _containers(_parse(official_text)):
        children = node.children or []
        for index, child in enumerate(children):
            if child.name != "BaseWndProperty" or child.window_id not in wanted:
                continue
            try:
                base = ET.fromstring(official_text[child.start:child.end])
                style = (
                    ET.fromstring(official_text[children[index - 1].start:children[index - 1].end])
                    if index > 0 and children[index - 1].name == "Style"
                    else None
                )
            except ET.ParseError:
                continue
            background = base.find("BackGroundMap")

            def number(name: str) -> int:
                try:
                    return int(base.get(name, "0"))
                except ValueError:
                    return 0

            infos[child.window_id] = ControlInfo(
                child.window_id,
                _kind_for(base, style.get("CtrlType") if style is not None else None),
                background.get("BGmap", "") if background is not None else "",
                (number("WindowLeft"), number("WindowTop")),
                (number("WindowHeight"), number("WindowWidth")),  # largura/altura visuais trocadas no jogo
            )
    return infos


# ---- comparação com um projeto ------------------------------------------------
def _read_text(path: Path) -> str | None:
    try:
        return path.read_bytes().decode(UIDocument.encoding)
    except (OSError, UnicodeDecodeError):
        return None


def file_diff(
    game_dir: Path,
    ui_dir: Path | Callable[[str], Path],
    relative: str,
    base_bytes: Callable[[str], bytes | None] | None = None,
    family_dir: Path | None = None,
) -> FileDiff | None:
    """Controles do oficial atual que `ui_dir/relative` não tem; None se nada a mostrar.

    `base_bytes(relative)` devolve o arquivo como era quando o projeto foi criado:
    se for uma versão oficial já vista, o que surgiu desde então também é "novo".
    `family_dir` é a base das UIs com a planta da UI Violet: ela já não tem o que essas UIs
    dispensam, então o que falta em relação a ela é "novo", menos imagens e opcionais.
    """
    entry = official_entries(game_dir).get(relative.replace("\\", "/").lower())
    if entry is None:
        return None
    official_path = official_xml(game_dir, entry)
    if official_path is None:
        return None
    mine_path = ui_dir(entry.relative) if callable(ui_dir) else ui_dir / entry.relative
    if not mine_path.is_file():
        return FileDiff(entry.relative, missing_file=True)
    official_raw = official_path.read_bytes()
    mine_raw = mine_path.read_bytes()
    if mine_raw == official_raw:
        return None
    mine_text, official_text = _read_text(mine_path), official_raw.decode(UIDocument.encoding, "replace")
    if mine_text is None:
        return None
    family_text = reference_text(family_dir, entry.relative)
    family, missing = missing_with_family(mine_text, official_text, family_text)
    if not missing and not family:
        return None
    references = [previous_official(entry)]
    base = base_bytes(entry.relative) if base_bytes is not None else None
    if base is not None and _crc(base) != entry.crc:
        references.append(official_version_of(base))
    # Controles que atualizações já conhecidas acrescentaram e que o jogo procura.
    new: set[str] = set(required_ids(entry.relative))
    for reference in references:
        old_text = _read_text(reference) if reference is not None else None
        if old_text is not None:
            new |= window_ids(official_text) - window_ids(old_text)
    new.update(_family_required(entry.relative, family_text, family))
    absent = family + missing
    return FileDiff(
        entry.relative,
        [window_id for window_id in absent if window_id in new],
        [window_id for window_id in absent if window_id not in new],
    )


def scan(
    game_dir: Path,
    ui_dir: Path | Callable[[str], Path],
    base_bytes: Callable[[str], bytes | None] | None = None,
    family_dir: Path | None = None,
) -> tuple[dict[str, FileDiff], int]:
    """Diferenças por arquivo (chave em minúsculas) e quantos oficiais não têm cópia."""
    diffs: dict[str, FileDiff] = {}
    unavailable = 0
    for key, entry in official_entries(game_dir).items():
        if official_xml(game_dir, entry) is None:
            unavailable += 1
            continue
        diff = file_diff(game_dir, ui_dir, entry.relative, base_bytes, family_dir)
        if diff is not None:
            diffs[key] = diff
    return diffs, unavailable


def official_text_for(game_dir: Path, relative: str) -> str | None:
    entry = official_entries(game_dir).get(relative.replace("\\", "/").lower())
    path = official_xml(game_dir, entry) if entry is not None else None
    return path.read_bytes().decode(UIDocument.encoding, "replace") if path is not None else None


def copy_official_file(game_dir: Path, ui_dir: Path | project_module.Project, relative: str) -> Path:
    """Copia para o projeto um XML oficial que ele não tem."""
    entry = official_entries(game_dir)[relative.lower()]
    source = official_xml(game_dir, entry)
    if source is None:
        raise FileNotFoundError(relative)
    if isinstance(ui_dir, project_module.Project):
        ui_dir.write_from(entry.relative, source)
        return ui_dir.ui_dir / entry.relative
    target = ui_dir / entry.relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return target


# ---- erro do jogo ---------------------------------------------------------------
def parse_game_error(text: str) -> tuple[str, str] | None:
    """("MiniInfo.cpp", "8301") de "..\\MiniInfo.cpp ERROR: ID=8301 Child control can not found!"."""
    id_match = _ID_RE.search(text)
    if id_match is None:
        return None
    # O .cpp que interessa é o da linha do ID; "FrameWnd.cpp" antes é só onde o erro é exibido.
    sources = _CPP_RE.findall(text[: id_match.start()])
    return (sources[-1], id_match.group(1)) if sources else None


def files_missing_id(game_dir: Path, ui_dir: Path | Callable[[str], Path], window_id: str) -> list[str]:
    """XMLs cuja versão oficial tem o controle e a UI do projeto não tem."""
    pattern = re.compile(r'\bWindowID\s*=\s*"%s"' % re.escape(window_id))
    found = []
    for entry in official_entries(game_dir).values():
        official = official_xml(game_dir, entry)
        mine = ui_dir(entry.relative) if callable(ui_dir) else ui_dir / entry.relative
        if official is None or not mine.is_file():
            continue
        if pattern.search(official.read_bytes().decode(UIDocument.encoding, "replace")) and not pattern.search(
            mine.read_bytes().decode(UIDocument.encoding, "replace")
        ):
            found.append(entry.relative)
    return sorted(found, key=str.lower)


def error_candidates(game_dir: Path, cpp: str, window_id: str) -> list[str]:
    """XMLs oficiais carregados por `cpp` que têm o controle `window_id`."""
    from .error_sources import CPP_TO_XML

    names = next((xmls for name, xmls in CPP_TO_XML.items() if name.lower() == cpp.lower()), ())
    found, unknown = [], []
    pattern = re.compile(r'\bWindowID\s*=\s*"%s"' % re.escape(window_id))
    for name in names:
        text = official_text_for(game_dir, name)
        if text is None:
            unknown.append(name)
        elif pattern.search(text):
            found.append(name)
    return found or unknown  # sem cópia oficial para conferir, oferece todos os do .cpp


def locate_error(
    game_dir: Path | Callable[[], Path | None] | None,
    project_ui_dir: Path | Callable[[str], Path] | None,
    text: str,
) -> tuple[str, str, list[str]] | None:
    """Devolve o .cpp, o ID e os XMLs candidatos, ou None se a mensagem for inválida.

    Quando a pasta do jogo é fornecida como função, só a consulta após reconhecer o erro.
    """
    parsed = parse_game_error(text)
    if parsed is None:
        return None
    cpp, window_id = parsed
    if callable(game_dir):
        game_dir = game_dir()
    candidates = error_candidates(game_dir, cpp, window_id) if game_dir is not None else []
    if not candidates and game_dir is not None and project_ui_dir is not None:
        candidates = files_missing_id(game_dir, project_ui_dir, window_id)
    return cpp, window_id, candidates
