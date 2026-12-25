from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import difflib
import os
from pathlib import Path
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET


START_TAG_RE = re.compile(r"<BaseWndProperty\b[^>]*>")
XML_ENCODING_RE = re.compile(rb'''<\?xml\s+[^?]*?encoding\s*=\s*['"]([\w.-]+)['"]''', re.I)
NOR_UV_TAG_RE = re.compile(r"<NorUV\b[^>]*>")
# Deslocamento do estado preenchido de barras (ProgressNode/OffSetUV).
SOFFSET_TAG_RE = re.compile(r"<SOffset-0\b[^>]*>")
CONTAINER_TAG_RE = re.compile(r"<Container_Node\b[^>]*>")
BACKGROUND_TAG_RE = re.compile(r"<BackGroundMap\b[^>]*>")
# Atributos de fonte editáveis e a tag (filha direta do controle) onde cada um fica.
FONT_FIELDS = {
    "FontColor": "BaseCtrlProperty",
    "FontStyle": "BaseCtrlProperty",
    "TextAlign": "TextNode",
    "FontSize": "TextNode",
}
FONT_TAG_RES = {tag: re.compile(rf"<{tag}\b[^>]*>") for tag in set(FONT_FIELDS.values())}
# Qualquer tag (aspas podem conter ">"); o que sobra entre duas tags deveria ser só espaço.
ANY_TAG_RE = re.compile(r"""<(?:[^"'>]|"[^"]*"|'[^']*')*>""")
BUTTON_UV_STATES = ("FocusUV", "DownUV", "DisableUV")
# O cursor do slider segue o mesmo caminho dos estados de botão.
TRACK_UV_STATES = ("ThumbUV",)
BUTTON_TAG_RE = re.compile(
    r"<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|"
    r"</?(?:BaseWndProperty|ButtonNode|TrackNode|FocusUV|DownUV|DisableUV|ThumbUV)\b[^>]*>"
)


def _button_uv_matches(text: str) -> dict[tuple[int, str], re.Match[str]]:
    """Relaciona os estados ao botão dono, inclusive dentro de containers."""
    bases: list[int] = []
    buttons: list[int] = []
    index = -1
    matches = {}
    for match in BUTTON_TAG_RE.finditer(text):
        token = match.group()
        if token.startswith("<!"):
            continue
        tag = token.lstrip("</").split(None, 1)[0].rstrip("/>")
        closing = token.startswith("</")
        if tag == "BaseWndProperty":
            if closing:
                bases.pop()
            else:
                index += 1
                if not token.rstrip().endswith("/>"):
                    bases.append(index)
        elif tag in ("ButtonNode", "TrackNode"):
            if closing:
                buttons.pop()
            elif bases and not token.rstrip().endswith("/>"):
                buttons.append(bases[-1])
        elif not closing and bases and buttons and buttons[-1] == bases[-1]:
            key = (bases[-1], tag)
            if key in matches:
                raise ValueError("Estado de botão duplicado")
            matches[key] = match
    return matches


_CROP_TAG = re.compile(r"<(\w+UV)\b[^>]*>")


def order_crops(text: str) -> str:
    """Left antes de Width e Top antes de Height em todo recorte.

    O jogo calcula Right = Left + Width no momento em que lê Width: com Left depois, o recorte
    sai de um lado ao outro da textura (visto no jogo em 25/12/2026).
    """
    return _CROP_TAG.sub(
        lambda match: UIDocument._replace_uv_attributes(match[0], match[1], {}, repair_order=True), text
    )


def _uv_attributes(state: str, uv: UVRect) -> dict[str, int]:
    return dict(zip(
        (state + suffix for suffix in ("Left", "Top", "Width", "Height")),
        (uv.left, uv.top, uv.width, uv.height), strict=True,
    ))


class DocumentError(RuntimeError):
    """Erro legível ao abrir ou salvar um documento."""

    def __init__(self, message: str, *, code: str = "", details: dict[str, object] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


class ExternalModificationError(DocumentError):
    """O arquivo mudou no disco depois de ser aberto."""


@dataclass(frozen=True)
class UVRect:
    left: int
    top: int
    width: int
    height: int


@dataclass
class UIElement:
    index: int
    window_id: str
    parent_id: str | None
    ctrl_type: str | None
    kind: str
    attrs: dict[str, str]
    original_attrs: dict[str, str]
    texture_name: str | None = None
    original_texture_name: str | None = None
    uv: UVRect | None = None
    original_uv: UVRect | None = None
    button_uvs: dict[str, UVRect] = field(default_factory=dict)
    original_button_uvs: dict[str, UVRect] = field(default_factory=dict)
    progress_offset: tuple[int, int] | None = None
    original_progress_offset: tuple[int, int] | None = None
    child_tags: tuple[str, ...] = field(default_factory=tuple)
    # Como o jogo escreve o texto do controle: FontColor/FontStyle (BaseCtrlProperty)
    # e TextAlign/MultiLine (TextNode). Vazio quando o controle não tem texto.
    text_props: dict[str, str] = field(default_factory=dict)
    # Fonte (FONT_FIELDS) só com os atributos que o controle já tem no XML.
    font_attrs: dict[str, str] = field(default_factory=dict)
    original_font_attrs: dict[str, str] = field(default_factory=dict)

    @property
    def changed_font_attributes(self) -> dict[str, str]:
        return {name: value for name, value in self.font_attrs.items() if self.original_font_attrs.get(name) != value}

    @staticmethod
    def _number(attrs: dict[str, str], name: str, default: int = 0) -> int:
        try:
            return int(attrs.get(name, default))
        except (TypeError, ValueError):
            return default

    @property
    def x(self) -> int:
        return self._number(self.attrs, "WindowLeft")

    @property
    def y(self) -> int:
        return self._number(self.attrs, "WindowTop")

    @property
    def width(self) -> int:
        # Neste formato, WindowHeight representa a extensão horizontal.
        return max(0, self._number(self.attrs, "WindowHeight"))

    @property
    def height(self) -> int:
        # Neste formato, WindowWidth representa a extensão vertical.
        return max(0, self._number(self.attrs, "WindowWidth"))

    @property
    def geometry(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.width, self.height

    @property
    def visible(self) -> bool:
        return self.attrs.get("Visible", "1") != "0"

    @property
    def window_text(self) -> str:
        return self.attrs.get("WindowText", "")

    @property
    def font_color(self) -> str:
        return self.attrs.get("FontColor", "")

    @property
    def font_style(self) -> str:
        return self.attrs.get("FontStyle", "")

    @property
    def changed_attributes(self) -> dict[str, str]:
        return {
            name: value
            for name, value in self.attrs.items()
            if self.original_attrs.get(name) != value
        }

    @property
    def changed_uv_attributes(self) -> dict[str, str]:
        if self.uv is None:
            return {}
        current = {
            "NorUVLeft": self.uv.left,
            "NorUVTop": self.uv.top,
            "NorUVWidth": max(0, self.uv.width),
            "NorUVHeight": max(0, self.uv.height),
        }
        if self.original_uv is None:
            return {name: str(value) for name, value in current.items()}
        original = {
            "NorUVLeft": self.original_uv.left,
            "NorUVTop": self.original_uv.top,
            "NorUVWidth": self.original_uv.width,
            "NorUVHeight": self.original_uv.height,
        }
        return {
            name: str(value)
            for name, value in current.items()
            if value != original[name]
        }

    @property
    def changed_offset_attributes(self) -> dict[str, str]:
        if self.progress_offset is None or self.progress_offset == self.original_progress_offset:
            return {}
        original = self.original_progress_offset or (None, None)
        return {
            name: str(value)
            for name, value, before in zip("xy", self.progress_offset, original)
            if value != before
        }

    @property
    def changed_button_uv_attributes(self) -> dict[str, dict[str, str]]:
        changes = {}
        for state, uv in self.button_uvs.items():
            original = _uv_attributes(state, self.original_button_uvs[state])
            attrs = {
                name: str(value) for name, value in _uv_attributes(state, uv).items()
                if value != original[name]
            }
            if attrs:
                changes[state] = attrs
        return changes

    def set_geometry(self, x: int, y: int, width: int, height: int) -> None:
        values = {
            "WindowLeft": x,
            "WindowTop": y,
            "WindowHeight": max(0, width),
            "WindowWidth": max(0, height),
        }
        for name, value in values.items():
            original = self.original_attrs.get(name)
            try:
                original_value = int(original) if original is not None else 0
            except ValueError:
                original_value = 0
            if value == original_value:
                if original is None:
                    self.attrs.pop(name, None)
                else:
                    self.attrs[name] = original
            else:
                self.attrs[name] = str(value)

    def set_uv(self, left: int, top: int, width: int, height: int) -> None:
        if self.uv is None:
            return
        self.uv = UVRect(left, top, max(0, width), max(0, height))


def _integer(attrs: dict[str, str], name: str, default: int = 0) -> int:
    try:
        return int(attrs.get(name, default))
    except (TypeError, ValueError):
        return default


def _kind_for(base: ET.Element, ctrl_type: str | None) -> str:
    # Somente os atributos diretos descrevem este controle. Descendentes dentro
    # de Container_Node pertencem a outros elementos da interface.
    tags = {child.tag for child in list(base)}
    if "MultiEditNode" in tags:
        return "multiline_text"
    if "SingleEditNode" in tags:
        return "text_field"
    if "ButtonNode" in tags:
        return "button"
    if "TextNode" in tags:
        return "text"
    if "SlotNode" in tags:
        return "slot"
    if "ProgressNode" in tags:
        return "progress"
    if "TrackNode" in tags:
        return "slider"
    if "PictureNode" in tags:
        return "image"
    if ctrl_type == "268435456":
        return "panel"
    return "control" if ctrl_type else "window"


def backup_path_for(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.stem}.before-gf-ui-editor-{stamp}{path.suffix}")
    number = 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}.before-gf-ui-editor-{stamp}-{number}{path.suffix}")
        number += 1
    return candidate


def utf8_text_convertible_to_big5(raw: bytes) -> str | None:
    """Texto do arquivo se ele foi salvo como UTF-8 e cabe inteiro em Big5."""
    try:
        text = raw.decode("utf-8-sig")
        text.encode(UIDocument.encoding)
    except (UnicodeDecodeError, UnicodeEncodeError):
        return None
    return text


def convert_utf8_file_to_big5(path: str | Path, backup_path: Path | None = None) -> Path:
    """Regrava em Big5 um XML salvo como UTF-8, guardando backup. Devolve o backup."""
    xml_path = Path(path).resolve()
    try:
        raw = xml_path.read_bytes()
    except OSError as exc:
        raise DocumentError(f"Não foi possível ler {xml_path}: {exc}", code="read", details={"path": xml_path, "error": exc}) from exc
    text = utf8_text_convertible_to_big5(raw)
    if text is None:
        raise DocumentError("O arquivo não pôde ser decodificado como Big5.", code="decode", details={"error": ""})
    backup = backup_path or backup_path_for(xml_path)
    try:
        shutil.copyfile(xml_path, backup)
        xml_path.write_bytes(text.encode(UIDocument.encoding))
    except OSError as exc:
        raise DocumentError(f"Falha ao criar backup ou gravar o XML: {exc}", code="write", details={"error": exc}) from exc
    return backup


def unified_xml_diff(before: str, after: str, old_label: str, new_label: str) -> str:
    # Keep line endings visible when they are the only change.
    keepends = before != after and before.splitlines() == after.splitlines()
    return "\n".join(difflib.unified_diff(
        [repr(line) for line in before.splitlines(True)] if keepends else before.splitlines(),
        [repr(line) for line in after.splitlines(True)] if keepends else after.splitlines(),
        fromfile=old_label, tofile=new_label, lineterm="",
    ))


class UIDocument:
    encoding = "big5"

    def __init__(self, path: Path, raw: bytes, text: str, root: ET.Element):
        self.path = path
        self.raw = raw
        self.text = text
        self.root = root
        self.elements: list[UIElement] = []
        self._start_tags = list(START_TAG_RE.finditer(text))
        self._uv_start_tags = list(NOR_UV_TAG_RE.finditer(text))
        self._offset_tags = list(SOFFSET_TAG_RE.finditer(text))
        self._fix_child_counts = False
        self._fix_stray_text = False
        self._structure_changed = False
        self._build_elements()
        try:
            self._button_uv_tags = _button_uv_matches(text)
            expected = {(e.index, state) for e in self.elements for state in e.button_uvs}
            self.button_states_editable = self._button_uv_tags.keys() == expected
        except (ValueError, IndexError):
            self._button_uv_tags = {}
            self.button_states_editable = False
        if len(self._start_tags) != len(self.elements):
            raise DocumentError(
                "Não foi possível relacionar todos os elementos ao texto original "
                f"({len(self.elements)} elementos, {len(self._start_tags)} tags).",
                code="element_count",
                details={"elements": len(self.elements), "tags": len(self._start_tags)},
            )
        uv_count = sum(element.uv is not None for element in self.elements)
        if len(self._uv_start_tags) != uv_count:
            raise DocumentError(
                "Não foi possível relacionar todos os recortes NorUV ao texto original "
                f"({uv_count} recortes, {len(self._uv_start_tags)} tags).",
                code="uv_count",
                details={"cuts": uv_count, "tags": len(self._uv_start_tags)},
            )

    @classmethod
    def load(cls, path: str | Path, *, source: Path | None = None, xml_encoding: bool = False) -> "UIDocument":
        xml_path = Path(path).resolve()
        try:
            raw = (source or xml_path).read_bytes()
        except OSError as exc:
            raise DocumentError(f"Não foi possível ler {xml_path}: {exc}", code="read", details={"path": xml_path, "error": exc}) from exc
        return cls.from_bytes(xml_path, raw, xml_encoding=xml_encoding)

    @classmethod
    def from_bytes(cls, xml_path: Path, raw: bytes, *, xml_encoding: bool = False) -> "UIDocument":
        if xml_encoding:
            # Keep the byte order and BOM when an external XML declares Unicode.
            for prefix, encoding in ((b"\xff\xfe\x00\x00", "utf-32-le"), (b"\x00\x00\xfe\xff", "utf-32-be"),
                                     (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"),
                                     (b"<\x00?\x00", "utf-16-le"), (b"\x00<\x00?", "utf-16-be"),
                                     (b"\xef\xbb\xbf", "utf-8")):
                if raw.startswith(prefix):
                    return cls._from_bytes(xml_path, raw, encoding)
            declaration = XML_ENCODING_RE.match(raw)
            if declaration is not None:
                encoding = declaration[1].decode("ascii").lower()
                try:
                    return cls._from_bytes(xml_path, raw, encoding)
                except LookupError as exc:
                    raise DocumentError(f"Codificação XML desconhecida: {encoding}", code="decode") from exc
            try:
                return cls._from_bytes(xml_path, raw, cls.encoding)
            except DocumentError as big5_error:
                if big5_error.code not in ("decode", "roundtrip", "utf8"):
                    raise
                try:
                    return cls._from_bytes(xml_path, raw, "utf-8")
                except DocumentError as utf8_error:
                    if utf8_error.code != "decode":
                        raise
                    raise big5_error from None
        return cls._from_bytes(xml_path, raw, cls.encoding)

    @classmethod
    def _from_bytes(cls, xml_path: Path, raw: bytes, encoding: str) -> "UIDocument":
        try:
            text = raw.decode(encoding)
        except UnicodeError as exc:
            if encoding == cls.encoding and utf8_text_convertible_to_big5(raw) is not None:
                raise DocumentError("O arquivo foi salvo como UTF-8, não Big5.", code="utf8", details={"path": xml_path}) from exc
            raise DocumentError(f"O arquivo não pôde ser decodificado como {encoding}: {exc}", code="decode", details={"error": exc}) from exc
        if text.encode(encoding) != raw:
            if utf8_text_convertible_to_big5(raw) is not None:
                raise DocumentError("O arquivo foi salvo como UTF-8, não Big5.", code="utf8", details={"path": xml_path})
            raise DocumentError("A leitura Big5 não preserva exatamente os bytes do arquivo.", code="roundtrip")
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise DocumentError(f"XML inválido: {exc}", code="invalid_xml", details={"error": exc}) from exc
        document = cls(xml_path, raw, text, root)
        document.encoding = encoding
        return document

    def child_count_mismatches(self) -> list[tuple[int, int]]:
        """(Child_Cnt declarado, controles reais) de cada Container_Node que não bate.

        O cliente lê só Child_Cnt filhos; os excedentes somem e o jogo acusa
        "Child control can not found" ao procurá-los.
        """
        mismatches = []
        for container in self.root.iter("Container_Node"):
            declared = container.get("Child_Cnt")
            actual = len(container.findall("BaseWndProperty"))
            if declared is not None and declared.strip().isdigit() and int(declared) != actual:
                mismatches.append((int(declared), actual))
        return mismatches

    def _stray_text_spans(self) -> list[tuple[int, int]]:
        """Trechos de texto solto entre tags (sobras de edição manual)."""
        spans = []
        previous_end = None
        for match in ANY_TAG_RE.finditer(self.text):
            if previous_end is not None and self.text[previous_end:match.start()].strip():
                spans.append((previous_end, match.start()))
            previous_end = match.end()
        return spans

    def stray_texts(self) -> list[tuple[int, str]]:
        """(linha, texto) de cada sobra solta entre as tags.

        Os XML do jogo não têm texto fora dos atributos; o cliente pode travar
        ao encontrar algo como `/>  Description="" />`.
        """
        return [
            (self.text.count("\n", 0, start) + 1, self.text[start:end].strip())
            for start, end in self._stray_text_spans()
        ]

    def fix_structure(self) -> None:
        """Marca Child_Cnt e texto solto para serem corrigidos no próximo salvamento."""
        self._fix_child_counts = bool(self.child_count_mismatches())
        self._fix_stray_text = bool(self._stray_text_spans())

    def with_text(self, text: str) -> "UIDocument":
        """Mesmo arquivo com outra estrutura (ex.: controles inseridos), ainda não gravada.

        Mantém `raw` do disco, então salvar continua detectando mudança externa.
        """
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise DocumentError(f"XML inválido: {exc}", code="invalid_xml", details={"error": exc}) from exc
        document = UIDocument(self.path, self.raw, text, root)
        document.encoding = self.encoding
        document._structure_changed = text != self.raw.decode(self.encoding)
        return document

    @property
    def is_dirty(self) -> bool:
        return self._structure_changed or self._fix_child_counts or self._fix_stray_text or any(
            element.texture_name != element.original_texture_name for element in self.elements
        ) or any(
            element.changed_attributes or element.changed_uv_attributes or element.changed_offset_attributes
            or element.changed_button_uv_attributes or element.changed_font_attributes
            for element in self.elements
        )

    def _build_elements(self) -> None:
        def walk(parent: ET.Element) -> None:
            last_style: ET.Element | None = None
            for child in list(parent):
                if child.tag == "Style":
                    last_style = child
                    continue
                if child.tag == "BaseWndProperty":
                    style_attrs = last_style.attrib if last_style is not None else {}
                    self.elements.append(self._make_element(child, style_attrs))
                    last_style = None
                walk(child)

        walk(self.root)

    def _make_element(self, base: ET.Element, style_attrs: dict[str, str]) -> UIElement:
        attrs = dict(base.attrib)
        background = base.find("BackGroundMap")
        texture_name = background.attrib.get("BGmap") if background is not None else None
        uv_node = background.find("NorUV") if background is not None else None
        uv = None
        if uv_node is not None:
            uv = UVRect(
                _integer(uv_node.attrib, "NorUVLeft"),
                _integer(uv_node.attrib, "NorUVTop"),
                _integer(uv_node.attrib, "NorUVWidth"),
                _integer(uv_node.attrib, "NorUVHeight"),
            )
        progress_offset = None
        progress_node = base.find("ProgressNode")
        offset_node = (
            progress_node.find("./OffSetUV/SOffset-0")
            if progress_node is not None
            else None
        )
        if offset_node is not None:
            progress_offset = (
                _integer(offset_node.attrib, "x"),
                _integer(offset_node.attrib, "y"),
            )
        ctrl_type = style_attrs.get("CtrlType")
        button_uvs = {}
        button_node = base.find("ButtonNode")
        if button_node is not None:
            for state in BUTTON_UV_STATES:
                node = button_node.find(state)
                if node is not None:
                    button_uvs[state] = UVRect(*(
                        _integer(node.attrib, state + suffix)
                        for suffix in ("Left", "Top", "Width", "Height")
                    ))
        track_node = base.find("TrackNode")
        if track_node is not None:
            for state in TRACK_UV_STATES:
                node = track_node.find(state)
                if node is not None:
                    button_uvs[state] = UVRect(*(
                        _integer(node.attrib, state + suffix)
                        for suffix in ("Left", "Top", "Width", "Height")
                    ))
        text_props: dict[str, str] = {}
        for tag in ("BaseCtrlProperty", "TextNode"):
            node = base.find(tag)
            if node is not None:
                text_props.update(node.attrib)
        font_attrs: dict[str, str] = {}
        for name, tag in FONT_FIELDS.items():
            node = base.find(tag)
            if node is not None and name in node.attrib:
                font_attrs[name] = node.attrib[name]
        return UIElement(
            index=len(self.elements),
            window_id=attrs.get("WindowID", "?"),
            parent_id=style_attrs.get("ParentNode"),
            ctrl_type=ctrl_type,
            kind=_kind_for(base, ctrl_type),
            attrs=attrs,
            original_attrs=dict(attrs),
            texture_name=texture_name,
            original_texture_name=texture_name,
            uv=uv,
            original_uv=uv,
            button_uvs=button_uvs,
            original_button_uvs=dict(button_uvs),
            progress_offset=progress_offset,
            original_progress_offset=progress_offset,
            child_tags=tuple(child.tag for child in base),
            text_props=text_props,
            font_attrs=font_attrs,
            original_font_attrs=dict(font_attrs),
        )

    def set_geometry(self, index: int, geometry: tuple[int, int, int, int]) -> None:
        self.elements[index].set_geometry(*geometry)

    def _background_tag(self, index: int) -> re.Match[str] | None:
        """A tag <BackGroundMap> do próprio controle (vem antes do primeiro filho dele)."""
        if self.elements[index].original_texture_name is None:
            return None
        start = self._start_tags[index].end()
        end = self._start_tags[index + 1].start() if index + 1 < len(self._start_tags) else len(self.text)
        return BACKGROUND_TAG_RE.search(self.text, start, end)

    def _font_tag(self, index: int, tag: str) -> re.Match[str] | None:
        """A tag <BaseCtrlProperty>/<TextNode> do próprio controle (antes do primeiro filho dele)."""
        start = self._start_tags[index].end()
        end = self._start_tags[index + 1].start() if index + 1 < len(self._start_tags) else len(self.text)
        return FONT_TAG_RES[tag].search(self.text, start, end)

    def font_editable(self, index: int, name: str) -> bool:
        """O controle tem o atributo e a tag dele foi achada no texto com o mesmo valor."""
        element = self.elements[index]
        if name not in element.original_font_attrs:
            return False
        match = self._font_tag(index, FONT_FIELDS[name])
        if match is None:
            return False
        found = re.search(rf'\b{name}\s*=\s*"([^"]*)"', match.group(0))
        return found is not None and found.group(1) == element.original_font_attrs[name]

    def set_font(self, index: int, name: str, value: str) -> None:
        if not self.font_editable(index, name):
            raise ValueError(f"Este controle não tem {name} editável.")
        element = self.elements[index]
        element.font_attrs[name] = value
        element.text_props[name] = value

    def texture_editable(self, index: int) -> bool:
        return self._background_tag(index) is not None

    def set_texture(self, index: int, name: str) -> None:
        if not self.texture_editable(index):
            raise ValueError("Este controle não tem BackGroundMap para trocar a textura.")
        self.elements[index].texture_name = name

    def set_uv(self, index: int, uv: UVRect) -> None:
        self.elements[index].set_uv(uv.left, uv.top, uv.width, uv.height)

    def set_button_uv(self, index: int, state: str, uv: UVRect) -> None:
        element = self.elements[index]
        if not self.button_states_editable or state not in element.button_uvs:
            raise ValueError("Este estado de botão não tem recorte editável.")
        element.button_uvs[state] = UVRect(uv.left, uv.top, max(0, uv.width), max(0, uv.height))

    @property
    def offsets_editable(self) -> bool:
        """Só edita SOffset quando cada tag no texto corresponde a um elemento."""
        return len(self._offset_tags) == sum(
            1 for element in self.elements if element.original_progress_offset is not None
        )

    def set_progress_offset(self, index: int, offset: tuple[int, int]) -> None:
        if not self.offsets_editable or self.elements[index].progress_offset is None:
            raise ValueError("Este elemento não tem SOffset editável.")
        self.elements[index].progress_offset = (int(offset[0]), int(offset[1]))

    @staticmethod
    def _replace_attribute(tag: str, name: str, value: str) -> str:
        pattern = re.compile(rf'(\b{re.escape(name)}\s*=\s*")[^"]*(")')
        if pattern.search(tag):
            return pattern.sub(rf"\g<1>{value}\g<2>", tag, count=1)
        closing = re.search(r"\s*/?>$", tag)
        return tag[:closing.start()] + f' {name}="{value}"' + tag[closing.start():]

    @classmethod
    def _replace_uv_attributes(
        cls, tag: str, state: str, changes: dict[str, str], *, repair_order: bool = False
    ) -> str:
        if not changes and not repair_order:
            return tag
        for name, value in changes.items():
            tag = cls._replace_attribute(tag, name, value)
        # O cliente calcula Right = Left + Width ao ler Width (idem Top/Height).
        # Troca apenas os atributos fora de ordem, preservando os demais bytes.
        for position, size in (("Left", "Width"), ("Top", "Height")):
            position_match = re.search(rf'\b{state}{position}\s*=\s*"[^"]*"', tag)
            size_match = re.search(rf'\b{state}{size}\s*=\s*"[^"]*"', tag)
            if position_match is not None and size_match is not None and position_match.start() > size_match.start():
                tag = (
                    tag[:size_match.start()] + position_match.group()
                    + tag[size_match.end():position_match.start()] + size_match.group()
                    + tag[position_match.end():]
                )
        return tag

    def render_text(self) -> str:
        replacements: list[tuple[int, int, str]] = []
        # Qualquer edição salva também repara recortes gravados pela versão antiga.
        # Apenas abrir/reabrir um arquivo continua sem mudar seus bytes.
        repair_uv_order = self.is_dirty
        for element, match in zip(self.elements, self._start_tags, strict=True):
            tag = match.group(0)
            for name, value in element.changed_attributes.items():
                tag = self._replace_attribute(tag, name, value)
            replacements.append((match.start(), match.end(), tag))

        uv_elements = [element for element in self.elements if element.uv is not None]
        for element, match in zip(uv_elements, self._uv_start_tags, strict=True):
            tag = self._replace_uv_attributes(
                match.group(0), "NorUV", element.changed_uv_attributes, repair_order=repair_uv_order
            )
            replacements.append((match.start(), match.end(), tag))

        if self.offsets_editable:
            offset_elements = [element for element in self.elements if element.original_progress_offset is not None]
            for element, match in zip(offset_elements, self._offset_tags, strict=True):
                changes = element.changed_offset_attributes
                if changes:
                    tag = match.group(0)
                    for name, value in changes.items():
                        tag = self._replace_attribute(tag, name, value)
                    replacements.append((match.start(), match.end(), tag))

        for element in self.elements:
            state_changes = element.changed_button_uv_attributes
            if not self.button_states_editable:
                if state_changes:
                    raise DocumentError("Não foi possível relacionar os estados de botão ao XML.")
                continue
            for state in element.button_uvs:
                match = self._button_uv_tags[(element.index, state)]
                tag = self._replace_uv_attributes(
                    match.group(), state, state_changes.get(state, {}), repair_order=repair_uv_order
                )
                replacements.append((match.start(), match.end(), tag))

        if self._fix_child_counts:
            containers = list(self.root.iter("Container_Node"))
            for container, match in zip(containers, CONTAINER_TAG_RE.finditer(self.text)):
                actual = str(len(container.findall("BaseWndProperty")))
                if container.get("Child_Cnt") not in (None, actual):
                    replacements.append(
                        (match.start(), match.end(), self._replace_attribute(match.group(0), "Child_Cnt", actual))
                    )

        for element in self.elements:
            if element.texture_name != element.original_texture_name:
                match = self._background_tag(element.index)
                if match is not None:
                    replacements.append(
                        (match.start(), match.end(), self._replace_attribute(match.group(0), "BGmap", element.texture_name or ""))
                    )

        for element in self.elements:
            changes = element.changed_font_attributes
            for tag in sorted({FONT_FIELDS[name] for name in changes}):
                match = self._font_tag(element.index, tag)
                if match is None:
                    raise DocumentError("Não foi possível achar a fonte do controle no XML.")
                new_tag = match.group(0)
                for name, value in changes.items():
                    if FONT_FIELDS[name] == tag:
                        new_tag = self._replace_attribute(new_tag, name, value)
                replacements.append((match.start(), match.end(), new_tag))

        if self._fix_stray_text:
            for start, end in self._stray_text_spans():
                gap = self.text[start:end]
                replacements.append((start, end, gap[len(gap.rstrip()):]))  # mantém só a quebra de linha

        chunks: list[str] = []
        cursor = 0
        for start, end, tag in sorted(replacements):
            chunks.append(self.text[cursor:start])
            chunks.append(tag)
            cursor = end
        chunks.append(self.text[cursor:])
        return "".join(chunks)

    def unified_diff(self) -> str:
        """Retorna apenas a prévia textual; não grava nem cria backup."""
        return unified_xml_diff(
            self.raw.decode(self.encoding), self.render_text(), self.path.name, f"{self.path.name} (editado)",
        )

    def _backup_path(self) -> Path:
        return backup_path_for(self.path)

    def _require_saved_revision(self, expected: bytes) -> None:
        try:
            current = self.path.read_bytes()
        except OSError as exc:
            raise DocumentError(f"Não foi possível reler o arquivo antes de salvar: {exc}", code="reread", details={"error": exc}) from exc
        if current != expected:
            raise ExternalModificationError(
                "O XML foi alterado por outro programa desde que foi aberto. "
                "Reabra o arquivo para não sobrescrever mudanças externas.",
                code="external_change",
            )

    def save(self, backup_path: Path | None = None, *, expected_raw: bytes | None = None) -> Path:
        self._require_saved_revision(self.raw if expected_raw is None else expected_raw)

        new_text = self.render_text()
        try:
            ET.fromstring(new_text)
            new_raw = new_text.encode(self.encoding)
        except (ET.ParseError, UnicodeEncodeError) as exc:
            raise DocumentError(f"A versão editada não passou pela validação: {exc}", code="validation", details={"error": exc}) from exc

        backup = backup_path or self._backup_path()
        try:
            if expected_raw is None:
                shutil.copyfile(self.path, backup)
            fd, temporary_name = tempfile.mkstemp(
                prefix=f".{self.path.stem}.", suffix=".gf-ui-editor.tmp", dir=self.path.parent
            )
            try:
                with os.fdopen(fd, "wb") as temporary:
                    temporary.write(new_raw)
                    temporary.flush()
                    os.fsync(temporary.fileno())
                if expected_raw is not None:
                    self._require_saved_revision(expected_raw)
                    backup.write_bytes(expected_raw)
                os.replace(temporary_name, self.path)
            except Exception:
                try:
                    os.unlink(temporary_name)
                except OSError:
                    pass
                raise
        except OSError as exc:
            raise DocumentError(f"Falha ao criar backup ou gravar o XML: {exc}", code="write", details={"error": exc}) from exc

        self.raw = new_raw
        self.text = new_text
        self._start_tags = list(START_TAG_RE.finditer(new_text))
        self._uv_start_tags = list(NOR_UV_TAG_RE.finditer(new_text))
        self._offset_tags = list(SOFFSET_TAG_RE.finditer(new_text))
        if self._fix_child_counts:
            for container in self.root.iter("Container_Node"):
                if container.get("Child_Cnt") is not None:
                    container.set("Child_Cnt", str(len(container.findall("BaseWndProperty"))))
            self._fix_child_counts = False
        self._fix_stray_text = False
        self._structure_changed = False
        self._button_uv_tags = _button_uv_matches(new_text) if self.button_states_editable else {}
        for element in self.elements:
            element.original_attrs = dict(element.attrs)
            element.original_uv = element.uv
            element.original_button_uvs = dict(element.button_uvs)
            element.original_progress_offset = element.progress_offset
            element.original_texture_name = element.texture_name
            element.original_font_attrs = dict(element.font_attrs)
        return backup
