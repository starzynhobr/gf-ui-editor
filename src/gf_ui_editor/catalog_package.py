"""Pacote do catálogo (`.zip` com `manifest.json`, `ui/` e `texts.json`), sem Qt.

Uma UI sai no formato que o launcher importa, o mesmo do Exportar UI: tudo numa pasta com o nome
dela, XML e DDS soltos ali (`folder` no manifesto). O manifesto continua listando `ui/…`; só o
lugar dentro do zip muda, e os pacotes antigos, com a pasta `ui/`, seguem valendo.

Contrato em vault/catalogo-api.md; checklist de segurança em vault/catalogo.md
("No PC de quem instala"). O pacote é **dado de terceiros**: nada do zip é usado como
caminho, nada é extraído com `extractall`, e só sai daqui o que o editor entende:

- nomes conferidos um a um (sem caminho absoluto, `..`, `\\`, `:`, links, nomes
  reservados do Windows, nomes longos) e destino recalculado dentro da pasta;
- só `manifest.json`, `texts.json`, `ui/*.xml` e `ui/*.dds`, todos listados no manifesto
  com sha256 e tamanho; num pacote de ícones (`type=icons`), só `ui/skillicon/*.dds`
  (DDS pequenos, até 128×128), e ícone não entra em pacote de outro tipo;
- imagens do jogo fora da pasta UI (`extras/…`): só os nomes de `game_extras.TEXTURES`, em
  pacote de UI; ao instalar, só entram com o tamanho da original;
- limites de quantidade, tamanho descompactado e razão de compressão (zip bomb),
  lidos em pedaços, sem confiar no tamanho declarado no cabeçalho do zip;
- XML sem `<!DOCTYPE>`/`<!ENTITY>`, lido pelo `UIDocument` (Big5 que volta byte a
  byte, estrutura que o editor relaciona), atributos curtos, sem texto solto;
- DDS com cabeçalho coerente, lado ≤ 4096 e tamanho do arquivo batendo com o formato;
- textos em cp1252, sem `|` e sem linha `dígitos|` (criaria outro registro nos T_*.ini).

Exportar usa a mesma regra do F5 e das versões: só o que difere do oficial
(`Project.shipped_files`), e o pacote gerado passa pela mesma validação antes de sair.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import struct
import tempfile
import zipfile
import zlib

from . import __version__, game_extras, multi_resolution, text_data
from .layout_paths import is_layout_path
from .project import Progress, Project

FORMAT = 1
MANIFEST = "manifest.json"
TEXTS = "texts.json"
UI_FOLDER = "ui"
ICON_FOLDER = "skillicon"  # UI/skillicon do jogo: ícones de habilidade (DDS 32×32)
ICON_PREFIX = f"{UI_FOLDER}/{ICON_FOLDER}/"
EXTRA_FILES = frozenset(f"{game_extras.FOLDER}/{key}" for key in game_extras.TEXTURES)
MAX_EXTRA_SIZE = 1024 * 1024  # a maior do jogo tem 192 KB
TYPES = ("ui", "texts", "partial", "icons", "component")
COMPONENTS = {"plate": "BasicChar", "target": "Target", "character": "SelfEquipment"}  # a peça e a janela dela
LANGUAGES = ("pt", "en", "es", "fr")

MAX_FILES = 900  # uma UI inteira (~400) mais as pastas de resolução (~90 a 250)
MAX_ICON_FILES = 5000  # o jogo tem 4.715 ícones de skill
MAX_ICON_SIDE = 128
MAX_TOTAL_SIZE = 300 * 1024 * 1024  # até a 0.9.8 eram 200 MB: o servidor avisa esses editores
MAX_FILE_SIZE = 80 * 1024 * 1024  # um DDS 4096×4096 RGBA sem compressão tem 64 MB
MAX_JSON_SIZE = 16 * 1024 * 1024
MAX_RATIO = 1000  # DDS com áreas transparentes comprime muito; o teto de tamanho é a trava principal
MAX_NAME = 100
MAX_DDS_SIDE = 4096
MAX_XML_ELEMENTS = 5000
MAX_ATTRIBUTE = 2048
MAX_TEXT_FIELD = 8000
MAX_TEXT_RECORDS = 20000
MAX_TEXT_FIELDS = 64

NAME_MAX = 60
SUMMARY_MAX = 200
DESCRIPTION_MAX = 4000
_FORBIDDEN_NAME = re.compile(r'[/\\:*?"<>|\x00-\x1f]')
_SEMVER = re.compile(r"^(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})(?:-[0-9A-Za-z.-]{1,20})?$")
_PACKAGE_ID = re.compile(r"^pkg_[0-9A-Za-z_-]{1,40}$")
_UI_MEMBER = re.compile(r"^ui/([^/]+)$")
# Versão de uma janela para uma tela (`ui/1600x900/BasicChar.xml`): só XML, como o jogo lê.
_LAYOUT_MEMBER = re.compile(r"^ui/\d{3,5}x\d{3,5}/([^/]+)$")
_LAYOUT_FOLDER = re.compile(r"^ui/\d{3,5}x\d{3,5}/$")
_ICON_MEMBER = re.compile(r"^ui/skillicon/([^/]+)$")
_TEXT_FILE = re.compile(r"^T_[A-Za-z0-9_]{1,60}\.ini$")
_RECORD_ID = re.compile(r"^\d{1,10}$")
_SAMPLE_FILE = re.compile(r"^T_[A-Za-z0-9_]{1,40}\.ini$")
_SAMPLE_ID = re.compile(r"^\d{1,12}$")
_COLOR_CODE = re.compile(r"\$\d+\$")
SAMPLE_MAX = 300  # caracteres de cada lado de um exemplo "antes → depois"
SAMPLES_MAX = 5
_RECORD_LINE = re.compile(r"(?m)^\s*\d+\s*\|")
_DOCTYPE = re.compile(r"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {f"{p}{n}" for p in ("COM", "LPT") for n in "123456789¹²³"}


class PackageError(ValueError):
    """Pacote recusado. `code` é estável (o front traduz); `detail` diz onde."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass
class PackageContents:
    """Pacote validado e extraído em `folder` (`ui/…`, `texts.json`)."""

    manifest: dict
    folder: Path
    ui_files: list[str] = field(default_factory=list)  # nomes dentro de ui/, como no manifesto
    icon_files: list[str] = field(default_factory=list)  # nomes dentro de ui/skillicon/ (type=icons)
    extra_files: list[str] = field(default_factory=list)  # imagens fora da pasta UI: `extras/…`
    texts: dict | None = None  # texts.json validado

    @property
    def language(self) -> str | None:
        if self.texts is not None:
            return self.texts["language"]
        return self.manifest.get("language")


# ---- nomes ----------------------------------------------------------------------
def is_reserved_windows_name(name: str) -> bool:
    stem = name.split(".", 1)[0].rstrip(" ").upper()
    return stem in _RESERVED


def check_member_name(name: str) -> None:
    """Recusa nomes perigosos de entrada do zip (antes de qualquer uso como caminho)."""
    if not name or len(name) > MAX_NAME + len(ICON_PREFIX):
        raise PackageError("bad_path", name[:200])
    if "\\" in name or ":" in name or name.startswith("/") or "\x00" in name:
        raise PackageError("bad_path", name)
    if any(ord(char) < 32 for char in name):
        raise PackageError("bad_path", name)
    parts = name.split("/")
    for part in parts:
        if part in ("", ".", ".."):
            raise PackageError("bad_path", name)
        if part != part.strip() or part.endswith("."):
            raise PackageError("bad_path", name)
        if is_reserved_windows_name(part):
            raise PackageError("reserved_name", name)


def _allowed(name: str) -> str:
    """Tipo da entrada permitida ("manifest", "texts", "xml", "dds", "icon", "extra") ou recusa."""
    if name == MANIFEST:
        return "manifest"
    if name == TEXTS:
        return "texts"
    if name in EXTRA_FILES:
        return "extra"
    icon = _ICON_MEMBER.match(name)
    if icon is not None:
        if Path(icon[1]).suffix.lower() != ".dds":
            raise PackageError("not_allowed", name)
        return "icon"
    layout = _LAYOUT_MEMBER.match(name)
    if layout is not None:
        if Path(layout[1]).suffix.lower() != ".xml":
            raise PackageError("not_allowed", name)
        return "xml"
    match = _UI_MEMBER.match(name)
    if match is None:
        raise PackageError("bad_path" if name.count("/") > 1 else "not_allowed", name)
    suffix = Path(match[1]).suffix.lower()
    if suffix == ".xml":
        return "xml"
    if suffix == ".dds":
        return "dds"
    raise PackageError("not_allowed", name)


def folder_name(name: str) -> str:
    """Pasta segura para o nome do pacote (projeto, UICustom). Nunca o nome cru do manifesto."""
    from .project import safe_name

    cleaned = safe_name(name)[:NAME_MAX].strip("-. ") or "UI-Projeto"
    return f"UI-{cleaned}" if is_reserved_windows_name(cleaned) else cleaned


# ---- manifesto ------------------------------------------------------------------
def _text(value: object, limit: int, what: str, *, required: bool = False) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise PackageError("bad_manifest", what)
    if "\x00" in value:
        raise PackageError("bad_manifest", what)
    return value


LAYOUTS = ("bottom",)  # a outra disposição de uma UI: HP e MP embaixo


def check_manifest(manifest: object) -> dict:
    """Confere campos e tipos do manifest.json (vault/catalogo-api.md)."""
    if not isinstance(manifest, dict):
        raise PackageError("bad_manifest", "manifest")
    if manifest.get("format") != FORMAT:
        raise PackageError("bad_format", str(manifest.get("format")))
    name = _text(manifest.get("name"), NAME_MAX, "name", required=True)
    if _FORBIDDEN_NAME.search(name) or name != name.strip():
        raise PackageError("bad_manifest", "name")
    if manifest.get("type") not in TYPES:
        raise PackageError("bad_manifest", "type")
    if not isinstance(manifest.get("version"), str) or not _SEMVER.match(manifest["version"]):
        raise PackageError("bad_manifest", "version")
    _text(manifest.get("summary"), SUMMARY_MAX, "summary")
    _text(manifest.get("description"), DESCRIPTION_MAX, "description")
    language = manifest.get("language")
    if language is not None and language not in LANGUAGES:
        raise PackageError("bad_manifest", "language")
    if manifest["type"] == "texts" and language is None:
        raise PackageError("language_required", "language")
    if manifest.get("layout") is not None and (manifest["layout"] not in LAYOUTS or manifest["type"] != "ui"):
        raise PackageError("bad_manifest", "layout")
    piece = manifest.get("component")
    if (manifest["type"] == "component") != (isinstance(piece, str) and piece in COMPONENTS):
        raise PackageError("bad_manifest", "component")
    based_on = manifest.get("based_on")
    if based_on is not None and (not isinstance(based_on, str) or not _PACKAGE_ID.match(based_on)):
        raise PackageError("bad_manifest", "based_on")
    if not isinstance(manifest.get("allows_derivatives", True), bool):
        raise PackageError("bad_manifest", "allows_derivatives")
    game = manifest.get("game", {})
    if not isinstance(game, dict) or any(not isinstance(value, (str, type(None))) or (value and len(value) > 16) for value in game.values()):
        raise PackageError("bad_manifest", "game")
    _text(manifest.get("editor_version"), 40, "editor_version")
    counts = manifest.get("texts")
    if counts is not None and (
        not isinstance(counts, dict)
        or any(
            not isinstance(name, str) or not _SAMPLE_FILE.match(name)
            or not isinstance(count, int) or isinstance(count, bool) or not 0 <= count <= 100_000
            for name, count in counts.items()
        )
    ):
        raise PackageError("bad_manifest", "texts")
    samples = manifest.get("samples")
    if samples is not None:
        if not isinstance(samples, list) or len(samples) > SAMPLES_MAX:
            raise PackageError("bad_manifest", "samples")
        for sample in samples:
            if (
                not isinstance(sample, dict) or set(sample) - {"file", "id", "before", "after"}
                or not isinstance(sample.get("file"), str) or not _SAMPLE_FILE.match(sample["file"])
                or not isinstance(sample.get("id"), str) or not _SAMPLE_ID.match(sample["id"])
            ):
                raise PackageError("bad_manifest", "samples")
            _text(sample.get("before"), SAMPLE_MAX, "samples")
            _text(sample.get("after"), SAMPLE_MAX, "samples", required=True)
    folder = manifest.get("folder")
    if folder is not None and (
        manifest["type"] not in ("ui", "partial") or not isinstance(folder, str) or folder != folder_name(folder)
    ):
        raise PackageError("bad_manifest", "folder")
    files = manifest.get("files")
    if not isinstance(files, list) or len(files) > max_files(manifest["type"]):
        raise PackageError("bad_manifest", "files")
    seen: set[str] = set()
    for entry in files:
        if not isinstance(entry, dict) or set(entry) - {"path", "sha256", "size"}:
            raise PackageError("bad_manifest", "files")
        path, digest, size = entry.get("path"), entry.get("sha256"), entry.get("size")
        if not isinstance(path, str) or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise PackageError("bad_manifest", f"files: {path!r}")
        if not isinstance(size, int) or isinstance(size, bool) or not 0 <= size <= MAX_FILE_SIZE:
            raise PackageError("bad_manifest", f"files: {path}")
        check_member_name(path)
        kind = _allowed(path)
        if kind == "manifest":
            raise PackageError("bad_manifest", path)
        if (kind == "icon") != (manifest["type"] == "icons"):
            # Pacote de ícones só leva ícones; ícone não vai em pacote de outro tipo (servidor igual).
            raise PackageError("bad_type", path)
        if kind == "extra" and manifest["type"] not in ("ui", "partial"):
            raise PackageError("bad_type", path)
        if path.lower() in seen:
            raise PackageError("duplicate", path)
        seen.add(path.lower())
    return manifest


def max_files(kind: object) -> int:
    return MAX_ICON_FILES if kind == "icons" else MAX_FILES


# ---- conteúdo -------------------------------------------------------------------
def check_xml(name: str, raw: bytes) -> bytes:
    """XML que o editor entende, regravado pelo escritor dele (Big5 byte a byte)."""
    from .xml_document import DocumentError, UIDocument

    # Antes de qualquer parser: sem DTD não há entidade (billion laughs, XXE).
    probe = raw.decode("latin-1")
    if _DOCTYPE.search(probe) or "<!" in probe.replace("<!--", ""):
        raise PackageError("xml_doctype", name)
    try:
        document = UIDocument.from_bytes(Path(name), raw)
    except DocumentError as exc:
        raise PackageError("bad_xml", f"{name}: {exc.code or exc}") from exc
    if len(document.elements) > MAX_XML_ELEMENTS:
        raise PackageError("bad_xml", f"{name}: elements")
    for node in document.root.iter():
        if any(len(value) > MAX_ATTRIBUTE for value in node.attrib.values()) or len(node.attrib) > 200:
            raise PackageError("bad_xml", f"{name}: attribute")
    if document.stray_texts():
        raise PackageError("bad_xml", f"{name}: stray_text")
    rewritten = document.text.encode(document.encoding)
    if rewritten != raw:  # o UIDocument já garante; fica explícito o que vai para o jogo
        raise PackageError("bad_xml", f"{name}: roundtrip")
    return rewritten


_DESCRIPTION = re.compile(rb'\bDescription\s*=\s*"[^"<>]*"')
_LOOSE_BRACKET = re.compile(rb">(\s*)>(?=\s*<)")


def tidy_xml(raw: bytes) -> bytes:
    """Põe os recortes na ordem que o jogo lê (`order_crops`) e limpa três defeitos que a própria UI Violet traz e o jogo aceita, para toda UI feita sobre ela
    poder ser publicada: `&` solto na descrição interna, `>` sobrando entre as tags e arquivo salvo
    em UTF-8 no lugar de Big5 (4 janelas da referência).

    O `&` vira `+`, não `&amp;`: nenhum XML do jogo usa entidades.
    """
    from .xml_document import UIDocument, order_crops, utf8_text_convertible_to_big5

    try:
        raw.decode(UIDocument.encoding)
    except UnicodeError:
        text = utf8_text_convertible_to_big5(raw)
        if text is not None:
            raw = text.encode(UIDocument.encoding)
    raw = _DESCRIPTION.sub(lambda match: match[0].replace(b"&", b"+"), raw)
    return order_crops(_LOOSE_BRACKET.sub(rb">\1", raw).decode("latin-1")).encode("latin-1")


_DDPF_FOURCC = 0x4
_DDPF_RGB = 0x40
_DDPF_LUMINANCE = 0x20000
_DDPF_ALPHA = 0x2


def dds_expected_sizes(width: int, height: int, fourcc: bytes, bits: int, mipmaps: int) -> tuple[int, int]:
    """(tamanho do primeiro nível, tamanho da cadeia declarada) em bytes."""
    block = {b"DXT1": 8, b"DXT2": 16, b"DXT3": 16, b"DXT4": 16, b"DXT5": 16}.get(fourcc)

    def level(w: int, h: int) -> int:
        if block is not None:
            return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * block
        return w * h * bits // 8

    first = level(width, height)
    total, w, h = 0, width, height
    for _ in range(max(1, mipmaps)):
        total += level(w, h)
        if w == 1 and h == 1:
            break
        w, h = max(1, w // 2), max(1, h // 2)
    return first, total


def check_dds(name: str, raw: bytes, *, max_side: int = MAX_DDS_SIDE) -> bytes:
    """Cabeçalho DDS coerente com o tamanho; formatos que o editor/jogo usam. Ícones: `max_side` 128."""
    if len(raw) < 128 or raw[:4] != b"DDS ":
        raise PackageError("bad_dds", f"{name}: header")
    (size, flags, height, width, _pitch, _depth, mipmaps) = struct.unpack_from("<7I", raw, 4)
    pf_size, pf_flags, fourcc, bits = struct.unpack_from("<II4sI", raw, 76)
    if size != 124 or pf_size != 32:
        raise PackageError("bad_dds", f"{name}: header")
    if not (0 < width <= MAX_DDS_SIDE and 0 < height <= MAX_DDS_SIDE) or mipmaps > 16:
        raise PackageError("dds_too_large", f"{name}: {width}x{height}")
    if width > max_side or height > max_side:
        raise PackageError("icon_too_large", f"{name}: {width}x{height}")
    if pf_flags & _DDPF_FOURCC:
        if fourcc not in (b"DXT1", b"DXT2", b"DXT3", b"DXT4", b"DXT5"):
            raise PackageError("bad_dds", f"{name}: format")  # DX10 e outros: o editor não lê
    elif pf_flags & (_DDPF_RGB | _DDPF_LUMINANCE | _DDPF_ALPHA):
        if bits not in (8, 16, 24, 32):
            raise PackageError("bad_dds", f"{name}: bits")
    else:
        raise PackageError("bad_dds", f"{name}: format")
    first, chain = dds_expected_sizes(width, height, fourcc if pf_flags & _DDPF_FOURCC else b"", bits, mipmaps or 1)
    data = len(raw) - 128
    # Alguns DDS do jogo não declaram mipmaps e trazem a cadeia inteira: aceita do 1º nível até a cadeia completa.
    _, full = dds_expected_sizes(width, height, fourcc if pf_flags & _DDPF_FOURCC else b"", bits, 32)
    if data < first or data > max(chain, full):
        raise PackageError("bad_dds", f"{name}: size")
    return raw


def check_extra(name: str, raw: bytes) -> bytes:
    if len(raw) > MAX_EXTRA_SIZE:
        raise PackageError("too_large", name)
    return check_dds(name, raw)


def check_text_value(value: object, where: str) -> str:
    """Um campo de texto do kit: cp1252, sem `|`, sem linha que comece um registro."""
    if not isinstance(value, str) or len(value) > MAX_TEXT_FIELD:
        raise PackageError("bad_texts", where)
    if "|" in value or _RECORD_LINE.search(value) or "\x00" in value:
        raise PackageError("text_injection", where)
    try:
        value.encode(text_data.GAME_ENCODING)
    except UnicodeEncodeError as exc:
        raise PackageError("bad_texts", f"{where}: cp1252") from exc
    return value


def check_texts(data: object, manifest_language: str | None) -> dict:
    """texts.json: {"language", "files": {T_*.ini: {id: {"fields", "original"}}}}."""
    if not isinstance(data, dict) or set(data) - {"language", "files"}:
        raise PackageError("bad_texts", "texts.json")
    language = data.get("language")
    if language not in LANGUAGES:
        raise PackageError("language_required", "texts.json")
    if manifest_language is not None and manifest_language != language:
        raise PackageError("bad_texts", "language")
    files = data.get("files")
    if not isinstance(files, dict) or not files:
        raise PackageError("bad_texts", "files")
    count = 0
    for file_name, records in files.items():
        if not isinstance(file_name, str) or not _TEXT_FILE.match(file_name) or is_reserved_windows_name(file_name):
            raise PackageError("bad_texts", str(file_name)[:80])
        if not isinstance(records, dict):
            raise PackageError("bad_texts", file_name)
        for record_id, record in records.items():
            count += 1
            where = f"{file_name} #{record_id}"
            if count > MAX_TEXT_RECORDS or not isinstance(record_id, str) or not _RECORD_ID.match(record_id):
                raise PackageError("bad_texts", where[:80])
            if not isinstance(record, dict) or set(record) - {"fields", "original"}:
                raise PackageError("bad_texts", where)
            fields, original = record.get("fields"), record.get("original", [])
            if not isinstance(fields, list) or not isinstance(original, list) or not fields or len(fields) > MAX_TEXT_FIELDS:
                raise PackageError("bad_texts", where)
            for value in fields:
                check_text_value(value, where)
            for value in original:
                check_text_value(value, where)
            if original and len(original) != len(fields):
                raise PackageError("text_columns", where)
    return data


# ---- validar e extrair ----------------------------------------------------------
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _read_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """Lê em pedaços, parando no limite: o tamanho do cabeçalho do zip pode mentir."""
    output = io.BytesIO()
    with archive.open(info) as handle:
        while chunk := handle.read(1 << 20):
            output.write(chunk)
            if output.tell() > limit:
                raise PackageError("too_large", info.filename)
    return output.getvalue()


def _is_link(info: zipfile.ZipInfo) -> bool:
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode) or bool(info.external_attr & 0x400)  # 0x400 = FILE_ATTRIBUTE_REPARSE_POINT


def _inside(folder: Path, relative: str) -> Path:
    target = (folder / relative).resolve()
    if os.path.commonpath([str(folder), str(target)]) != str(folder) or target == folder:
        raise PackageError("bad_path", relative)
    return target


def _root_folder(names: list[str]) -> str:
    """Pasta que embrulha o pacote no formato do launcher; "" no antigo, com o manifesto na raiz."""
    if MANIFEST in names:
        return ""
    roots = [name.split("/")[0] for name in names if name.count("/") == 1 and name.endswith(f"/{MANIFEST}")]
    if len(roots) != 1:
        raise PackageError("no_manifest")
    return roots[0]


def _logical_name(name: str, root: str) -> str:
    """Nome do manifesto (`ui/…`, `extras/…`) de uma entrada do zip."""
    if not root:
        return name
    if not name.startswith(f"{root}/"):
        raise PackageError("not_allowed", name)
    inner = name[len(root) + 1:]
    return inner if inner in (MANIFEST, TEXTS) or inner.startswith(f"{game_extras.FOLDER}/") else f"{UI_FOLDER}/{inner}"


def _member_name(name: str, root: str) -> str:
    """O contrário de `_logical_name`: onde o arquivo vai no zip."""
    return f"{root}/{name.removeprefix(f'{UI_FOLDER}/')}" if root else name


def validate_package(archive_path: Path, destination: Path, *, expected_sha256: str | None = None) -> PackageContents:
    """Confere o pacote inteiro e extrai o conteúdo regravado em `destination` (pasta vazia)."""
    if expected_sha256 is not None:
        # O hash que vale é o do índice do catálogo, nunca um que veio junto do arquivo.
        if sha256_file(archive_path) != expected_sha256.lower():
            raise PackageError("hash_mismatch", archive_path.name)
    destination.mkdir(parents=True, exist_ok=True)
    folder = destination.resolve()
    if any(folder.iterdir()):
        raise PackageError("not_empty", str(folder))
    try:
        archive = zipfile.ZipFile(archive_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise PackageError("bad_zip", str(exc)) from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ICON_FILES + 3:  # teto do tipo conferido depois do manifesto
            raise PackageError("too_many_files", str(len(infos)))
        members: dict[str, zipfile.ZipInfo] = {}
        declared_total = 0
        for info in infos:  # antes de procurar a pasta: nome perigoso é recusado como tal
            if not info.is_dir():
                check_member_name(info.filename)
        root = _root_folder([info.filename for info in infos])
        for info in infos:
            if info.is_dir():
                if _LAYOUT_FOLDER.match(_logical_name(info.filename, root) if info.filename != f"{root}/" else ""):
                    continue
                if info.filename in ((f"{root}/",) if root else (f"{UI_FOLDER}/", ICON_PREFIX)):
                    continue
                raise PackageError("bad_path", info.filename)
            name = _logical_name(info.filename, root)
            check_member_name(name)
            if _is_link(info):
                raise PackageError("link", name)
            if info.flag_bits & 0x1:
                raise PackageError("encrypted", name)
            _allowed(name)
            if name.lower() in {key.lower() for key in members}:
                raise PackageError("duplicate", name)
            declared_total += info.file_size
            if info.file_size > MAX_FILE_SIZE or declared_total > MAX_TOTAL_SIZE:
                raise PackageError("too_large", name)
            if info.compress_size and info.file_size / info.compress_size > MAX_RATIO and info.file_size > 1 << 20:
                raise PackageError("compression_ratio", name)
            members[name] = info
        if MANIFEST not in members:
            raise PackageError("no_manifest")
        try:
            manifest = json.loads(_read_member(archive, members[MANIFEST], MAX_JSON_SIZE).decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise PackageError("bad_manifest", str(exc)) from exc
        if len(members) - 1 > max_files(manifest.get("type") if isinstance(manifest, dict) else None):
            raise PackageError("too_many_files", str(len(members)))
        check_manifest(manifest)
        if (manifest.get("folder") or "") != root:
            raise PackageError("bad_manifest", "folder")
        listed = {entry["path"]: entry for entry in manifest["files"]}
        extra = set(members) - set(listed) - {MANIFEST}
        if extra:
            raise PackageError("not_listed", sorted(extra)[0])
        missing = set(listed) - set(members)
        if missing:
            raise PackageError("missing_file", sorted(missing)[0])
        contents = PackageContents(manifest, folder)
        total = 0
        for name, entry in sorted(listed.items()):
            kind = _allowed(name)
            raw = _read_member(archive, members[name], min(MAX_FILE_SIZE, entry["size"]) if kind != "texts" else MAX_JSON_SIZE)
            total += len(raw)
            if total > MAX_TOTAL_SIZE:
                raise PackageError("too_large", name)
            if len(raw) != entry["size"] or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                raise PackageError("file_hash", name)
            if kind == "xml":
                raw = check_xml(name, raw)
                contents.ui_files.append(name.split("/", 1)[1])
            elif kind == "dds":
                raw = check_dds(name, raw)
                contents.ui_files.append(name.split("/", 1)[1])
            elif kind == "icon":
                raw = check_dds(name, raw, max_side=MAX_ICON_SIDE)
                contents.icon_files.append(name[len(ICON_PREFIX):])
            elif kind == "extra":
                raw = check_extra(name, raw)
                contents.extra_files.append(name)
            else:
                try:
                    data = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, ValueError) as exc:
                    raise PackageError("bad_texts", str(exc)) from exc
                contents.texts = check_texts(data, manifest.get("language"))
                raw = json.dumps(contents.texts, ensure_ascii=False, indent=1).encode("utf-8")
            target = _inside(folder, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "xb") as handle:  # "x": nunca grava por cima de algo já extraído
                handle.write(raw)
    _check_type(manifest["type"], contents)
    if manifest["type"] == "component":
        _check_component(manifest["component"], contents)
    return contents


def _check_component(piece: str, contents: PackageContents) -> None:
    """Uma peça: só o XML da janela dela e as texturas."""
    windows = [name.lower() for name in contents.ui_files if name.lower().endswith(".xml")]
    if windows != [f"{COMPONENTS[piece]}.xml".lower()] or contents.texts is not None:
        raise PackageError("bad_type", "component")


def _check_type(kind: str, contents: PackageContents) -> None:
    if kind == "icons":
        if contents.ui_files or contents.texts is not None:
            raise PackageError("bad_type", kind)
        if not contents.icon_files:
            raise PackageError("empty")
        return
    if contents.icon_files:
        raise PackageError("bad_type", kind)
    if kind == "texts" and (contents.ui_files or contents.texts is None):
        raise PackageError("bad_type", kind)
    if kind in ("ui", "partial") and not contents.ui_files and contents.texts is None and not (kind == "partial" and contents.extra_files):
        raise PackageError("empty")
    if kind == "ui" and contents.texts is not None:
        raise PackageError("bad_type", kind)  # UI completa não leva kit de textos; use "partial"


# ---- exportar -------------------------------------------------------------------
def game_crcs(game_dir: Path | None) -> dict[str, str | None]:
    """CRC32 do GameDataFileList.txt e do GameDataFileListT.txt (versão do jogo)."""
    result: dict[str, str | None] = {"ui_list_crc": None, "texts_list_crc": None}
    if game_dir is None:
        return result
    for key, name in (("ui_list_crc", "GameDataFileList.txt"), ("texts_list_crc", "GameDataFileListT.txt")):
        try:
            result[key] = f"{zlib.crc32((game_dir / name).read_bytes()) & 0xFFFFFFFF:08X}"
        except OSError:
            pass
    return result


@dataclass
class ExportResult:
    path: Path
    manifest: dict
    ui_files: list[str]
    texts: int  # registros de texto no pacote
    skipped: list[str]  # arquivos alterados que o formato não leva (subpastas, .tga…)
    icons: list[str] = field(default_factory=list)  # type=icons: nomes dentro de ui/skillicon/
    extras: list[str] = field(default_factory=list)  # imagens fora da pasta UI: `extras/…`


def project_icon_folder(project: Project) -> Path | None:
    """A pasta `ui/skillicon` do projeto (o nome pode vir com outras maiúsculas)."""
    try:
        for entry in os.scandir(project.ui_dir):
            if entry.is_dir() and entry.name.lower() == ICON_FOLDER:
                return Path(entry.path)
    except OSError:
        pass
    return None


def project_icons(project: Project) -> list[tuple[str, Path]]:
    """Ícones de skill do projeto (`ui/skillicon/*.dds`) que diferem do oficial: (nome, caminho).

    Lê a pasta direto, com ou sem "incluir ícones" na criação (a lista de arquivos do projeto
    deixa as pastas de ícones de fora quando o projeto não as inclui). Sem a lista oficial do
    jogo, vão todos (mesma regra do F5).
    """
    from . import gamedata

    folder = project_icon_folder(project)
    if folder is None:
        return []
    official = gamedata.official_ui_files(project.game_dir) if project.game_dir is not None else {}
    result = []
    for entry in sorted(os.scandir(folder), key=lambda item: item.name.lower()):
        if not entry.is_file() or not entry.name.lower().endswith(".dds") or entry.name.startswith("."):
            continue
        path = Path(entry.path)
        if not gamedata.is_official(path, f"{ICON_FOLDER}/{entry.name}", official):
            result.append((entry.name, path))
    return result


def project_texts(project: Project, language: str | None) -> dict | None:
    """Edições de texto do projeto no formato texts.json (só as que diferem do original)."""
    edits = text_data.load_edits(project.root)
    files = {
        name: {
            record_id: {"fields": list(edit.fields), "original": list(edit.original)}
            for record_id, edit in sorted(records.items(), key=lambda item: int(item[0]) if item[0].isdigit() else 0)
            if edit.fields != edit.original
        }
        for name, records in sorted(edits.items())
    }
    files = {name: records for name, records in files.items() if records}
    if not files:
        return None
    return {"language": language, "files": files}


def plain_text(value: str) -> str:
    """Texto do jogo sem os códigos de cor `$NN$`, numa linha só, com até SAMPLE_MAX caracteres."""
    text = " ".join(_COLOR_CODE.sub("", value).split())
    return text if len(text) <= SAMPLE_MAX else text[: SAMPLE_MAX - 1].rstrip() + "…"


def text_counts(texts: dict | None) -> dict[str, int]:
    """Quantos registros cada arquivo do kit muda (o catálogo mostra no detalhe)."""
    if not texts:
        return {}
    return {name: len(records) for name, records in texts["files"].items() if _SAMPLE_FILE.match(name)}


def text_samples(texts: dict | None, limit: int = 40) -> list[dict]:
    """Exemplos "antes → depois" do kit: o primeiro campo que mudou de cada registro, em texto puro.

    Alterna entre os arquivos (um de cada por vez) para os primeiros exemplos não virem todos
    do mesmo arquivo; pula os que ficam vazios ou iguais sem os códigos de cor.
    """
    if not texts:
        return []
    queues: list[list[dict]] = []
    for name, records in texts["files"].items():
        if not _SAMPLE_FILE.match(name):
            continue
        queue = []
        for record_id, record in records.items():
            if not _SAMPLE_ID.match(str(record_id)):
                continue
            fields, original = list(record.get("fields") or []), list(record.get("original") or [])
            for index, value in enumerate(fields):
                before = original[index] if index < len(original) else ""
                after, previous = plain_text(str(value)), plain_text(str(before))
                if after and after != previous:
                    queue.append({"file": name, "id": str(record_id), "before": previous, "after": after})
                    break
        if queue:
            queues.append(queue)
    result: list[dict] = []
    while queues and len(result) < limit:
        for queue in list(queues):
            result.append(queue.pop(0))
            if not queue:
                queues.remove(queue)
            if len(result) >= limit:
                break
    return result


def clean_samples(samples: object) -> list[dict]:
    """Exemplos vindos do formulário, conferidos e cortados para o manifesto (até SAMPLES_MAX)."""
    result = []
    for sample in samples if isinstance(samples, list) else []:
        if not isinstance(sample, dict):
            continue
        name, record_id = sample.get("file"), sample.get("id")
        if not isinstance(name, str) or not _SAMPLE_FILE.match(name) or not isinstance(record_id, str) or not _SAMPLE_ID.match(record_id):
            continue
        after = plain_text(str(sample.get("after") or ""))
        if after:
            result.append({"file": name, "id": record_id, "before": plain_text(str(sample.get("before") or "")), "after": after})
        if len(result) >= SAMPLES_MAX:
            break
    return result


def export_package(
    project: Project,
    destination: Path,
    meta: dict,
    *,
    include_texts: bool = True,
    progress: Progress = None,
) -> ExportResult:
    """Gera o pacote do projeto: só o que difere do oficial, manifesto com sha256 de cada arquivo.

    `meta`: name, type, version, summary, description, language, based_on, allows_derivatives;
    opcionais `files` (num ajuste parcial, só estes arquivos alterados da pasta UI) e `samples`
    (exemplos "antes → depois" dos textos, vão no manifesto).
    """
    kind = meta.get("type")
    if kind == "icons":
        return _export_icons(project, destination, meta)
    if kind == "component":
        return _export_component(project, destination, meta)
    shipped, _official = project.shipped_files(progress)
    ui_files: list[tuple[str, Path]] = []
    skipped: list[str] = []
    # As pastas de resolução, como no Exportar UI (só numa UI completa).
    layout = multi_resolution.project_layout(project) if kind == "ui" else {}
    layout = {key: raw for key, raw in layout.items() if key.lower().endswith(".xml")}
    generated = {key.lower() for key in layout}
    for relative in shipped:
        key = relative.as_posix()
        if len(relative.parts) == 1 and relative.suffix.lower() in (".xml", ".dds"):
            ui_files.append((key, project.resolve(relative)))
        elif kind == "ui" and is_layout_path(key) and relative.suffix.lower() == ".xml":
            if key.lower() not in generated:  # pastas prontas de uma UI importada
                layout[key] = project.resolve(relative).read_bytes()
        else:
            skipped.append(key)
    if kind == "texts":
        ui_files = []  # kit de textos: só texts.json
    extras = game_extras.files(project) if kind in ("ui", "partial") else {}
    chosen = meta.get("files")
    if kind == "partial" and isinstance(chosen, list):
        wanted = {str(name).lower() for name in chosen}
        ui_files = [(key, source) for key, source in ui_files if key.lower() in wanted]
        extras = {name: source for name, source in extras.items() if name.lower() in wanted}
    texts = project_texts(project, meta.get("language")) if include_texts and kind != "ui" else None
    if texts is not None and texts["language"] is None:
        raise PackageError("language_required", "texts")
    entries: list[tuple[str, bytes]] = []
    for key, source in ui_files:
        raw = source.read_bytes()
        name = f"{UI_FOLDER}/{key}"
        check_member_name(name)
        raw = check_xml(name, tidy_xml(raw)) if key.lower().endswith(".xml") else check_dds(name, raw)
        entries.append((name, raw))
    for key, raw in sorted(layout.items()):
        name = f"{UI_FOLDER}/{key.lower().split('/')[0]}/{key.split('/', 1)[1]}"
        check_member_name(name)
        entries.append((name, check_xml(name, tidy_xml(raw))))
    entries += [(name, check_extra(name, source.read_bytes())) for name, source in extras.items()]
    if texts is not None:
        check_texts(texts, meta.get("language"))
        entries.append((TEXTS, json.dumps(texts, ensure_ascii=False, indent=1).encode("utf-8")))
    if not entries:
        raise PackageError("empty")
    manifest = _manifest(project, meta, kind, entries)
    if ui_files:
        manifest["folder"] = folder_name(str(meta.get("name") or ""))
    if texts is not None:
        manifest["texts"] = text_counts(texts)
        if samples := clean_samples(meta.get("samples")):
            manifest["samples"] = samples
    _write_package(destination, manifest, entries)
    count = sum(len(records) for records in texts["files"].values()) if texts else 0
    return ExportResult(destination, manifest, [key for key, _ in ui_files], count, skipped, extras=list(extras))


def _manifest(project: Project, meta: dict, kind: str, entries: list[tuple[str, bytes]]) -> dict:
    return {
        "format": FORMAT,
        "name": meta.get("name"),
        "type": kind,
        "version": meta.get("version") or "1.0.0",
        "summary": meta.get("summary") or "",
        "description": meta.get("description") or "",
        "language": meta.get("language") or None,
        "based_on": meta.get("based_on") or None,
        "allows_derivatives": bool(meta.get("allows_derivatives", True)),
        **({"layout": meta["layout"]} if meta.get("layout") else {}),
        **({"component": meta.get("component")} if kind == "component" else {}),
        "game": game_crcs(project.game_dir),
        "editor_version": __version__,
        "files": [
            {"path": name, "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)} for name, raw in entries
        ],
    }


def _write_package(destination: Path, manifest: dict, entries: list[tuple[str, bytes]]) -> None:
    check_manifest(manifest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staged = destination.with_name(f".{destination.name}.gf-ui-editor.tmp")
    root = manifest.get("folder") or ""
    with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(_member_name(MANIFEST, root), json.dumps(manifest, ensure_ascii=False, indent=1))
        for name, raw in entries:
            archive.writestr(_member_name(name, root), raw)
    os.replace(staged, destination)


def _export_component(project: Project, destination: Path, meta: dict) -> ExportResult:
    """Pacote de uma peça: a janela dela e só os pedaços de textura que a UI desenhou."""
    from . import components, theme_engine

    piece = meta.get("component")
    if piece not in COMPONENTS:
        raise PackageError("bad_manifest", "component")
    component = components.extract(project, piece, str(meta.get("name") or project.name))
    name = f"{UI_FOLDER}/{component.window}.xml"
    entries = [(name, check_xml(name, tidy_xml(component.text.encode("latin-1"))))]
    with tempfile.TemporaryDirectory() as folder:
        for key, pixels in component.textures.items():
            staged = Path(folder) / key
            header = theme_engine.make_bgra32_dds_header(pixels.shape[1], pixels.shape[0])
            theme_engine.write_dds_bgra(staged, header, pixels, compress_large=False)
            entries.append((f"{UI_FOLDER}/{key}", check_dds(key, staged.read_bytes())))
    manifest = _manifest(project, {**meta, "language": None}, "component", entries)
    _write_package(destination, manifest, entries)
    return ExportResult(destination, manifest, [entry.split("/", 1)[1] for entry, _ in entries], 0, [])


def _export_icons(project: Project, destination: Path, meta: dict) -> ExportResult:
    """Pacote de ícones: só os `ui/skillicon/*.dds` que diferem do oficial (sem XML, textura nem texto)."""
    icons = project_icons(project)
    if not icons:
        raise PackageError("empty")
    if len(icons) > MAX_ICON_FILES:
        raise PackageError("too_many_files", str(len(icons)))
    entries: list[tuple[str, bytes]] = []
    for name, path in icons:
        member = f"{ICON_PREFIX}{name}"
        check_member_name(member)
        entries.append((member, check_dds(member, path.read_bytes(), max_side=MAX_ICON_SIDE)))
    manifest = _manifest(project, {**meta, "language": None}, "icons", entries)
    _write_package(destination, manifest, entries)
    return ExportResult(destination, manifest, [], 0, [], [name for name, _ in icons])


__all__ = [
    "ExportResult", "PackageContents", "PackageError", "check_dds", "check_manifest", "check_member_name",
    "check_text_value", "check_texts", "check_xml", "clean_samples", "export_package", "folder_name", "game_crcs",
    "is_reserved_windows_name", "plain_text", "project_icons", "project_texts", "sha256_file", "text_counts", "text_samples",
    "validate_package",
]
