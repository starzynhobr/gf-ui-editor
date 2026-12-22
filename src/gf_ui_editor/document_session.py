"""Editable XML session shared by web document and canvas operations."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from threading import RLock

from . import atlas, game_layout, game_updates, window_geometry
from .canvas_document import PreviewContext, describe_scene, project_ui_root
from .project import Project
from . import standalone_document
from .xml_document import DocumentError, ExternalModificationError, UIDocument, UVRect, unified_xml_diff
from .xml_source import SourceError, replace_source, source_view
from .xml_watch import XmlWatch, read_revision


def _rect(value, *, dimensions: bool = True) -> window_geometry.Rect:
    if (
        not isinstance(value, (list, tuple)) or len(value) != 4
        or any(type(number) is not int for number in value)
        or (dimensions and min(value[2:]) < 0)
    ):
        raise ValueError("Geometria inválida.")
    return tuple(value)


def _index(document: UIDocument, value) -> int:
    if type(value) is not int or not 0 <= value < len(document.elements):
        raise ValueError("Elemento inválido.")
    return value


def save_document(document: UIDocument, project: Project | None, *, expected_raw: bytes | None = None) -> Path | None:
    """Save with the same original, backup, and change-cache handling as Qt."""
    if not document.is_dirty:
        return
    in_project = project is not None and project.contains(document.path)
    if in_project:
        try:
            project.materialize(document.path)
        except OSError as exc:
            raise DocumentError(f"Falha ao copiar o XML para o projeto: {exc}", code="write", details={"error": exc}) from exc
        try:
            project.remember_original(document.path)
        except OSError:
            pass
    backup = document.save(project.history_path_for(document.path) if in_project else None, expected_raw=expected_raw)
    if project is not None:
        project.invalidate_changes()
    if in_project:
        project.prune_history(document.path)
    return backup


def _apply_edits(document: UIDocument, edits: list[dict]) -> None:
    """Validate against the current values and roll back the entire batch on failure."""
    originals = {}
    try:
        for edit in edits:
            index = _index(document, edit["index"])
            if index not in originals:
                originals[index] = document.elements[index]
                document.elements[index] = deepcopy(originals[index])
            element = document.elements[index]
            field, before, after = edit["field"], edit["before"], edit["after"]
            if field == "geometry":
                current = element.geometry
                before, after = _rect(before, dimensions=False), _rect(after)
                update = document.set_geometry
                args = (after,)
            elif field == "uv" and element.uv is not None:
                name = edit.get("name", atlas.NORMAL)
                current = atlas.atlas_states(document, index).get(name)
                before, after = UVRect(*_rect(before, dimensions=False)), UVRect(*_rect(after))
                if name == atlas.NORMAL:
                    update, args = document.set_uv, (after,)
                else:
                    update, args = document.set_button_uv, (name, after)
            elif field == "texture" and (after is None or isinstance(after, str)):
                current = element.texture_name
                update = document.set_texture
                args = (after,)
            elif field == "font" and isinstance(after, str):
                name = edit["name"]
                current = element.text_props.get(name)
                update = document.set_font
                args = (name, after)
            else:
                raise ValueError("Campo inválido para este elemento.")
            if before != current:
                raise ValueError("O elemento mudou desde o início da edição.")
            if before != after:
                update(index, *args)
    except Exception:
        for index, element in originals.items():
            document.elements[index] = element
        raise


def canvas_geometry_edits(
    document: UIDocument,
    context: PreviewContext,
    edits: list[dict],
    locked: set[int],
    *,
    preview: bool,
    root_background: bool,
) -> tuple[list[dict], bool]:
    """Turn scene-space canvas changes into reversible XML edits."""
    geometries = {element.index: element.geometry for element in document.elements}
    changes: dict[int, window_geometry.Change] = {}
    for edit in edits:
        index = _index(document, edit["index"])
        if index in locked:
            continue
        before = _rect(edit["before"], dimensions=False)
        if before != geometries[index]:
            raise ValueError("O elemento mudou desde o início da edição.")
        after = _rect(edit["after"])
        if after != before:
            changes[index] = (before, after)

    show_saved = True
    if 0 in changes:
        offsets = context.offsets(document)
        bounds = window_geometry.content_bounds(
            (geometry, offsets[index]) for index, geometry in geometries.items() if index
        ) if preview and context.anchored else None

        def without_ghost_area(rect):
            if bounds is not None and window_geometry.ghost_area(rect, bounds, lambda: root_background):
                return window_geometry.collapsed_root(rect, context.screen_for)
            return rect

        def preview_default_position():
            nonlocal show_saved
            root = geometries[0]
            if (
                preview and game_layout.rule_for(context.name) is None
                and game_layout.saved_position_applies(context.resolution, root, context.saved)
            ):
                show_saved = False
                return context.screen_for(root)
            return None

        changes = window_geometry.root_move_as_screen_move(
            changes, geometries, locked,
            set_by_game=lambda: context.anchored,
            resize_root=lambda rect, w, h: window_geometry.resized_root(rect, w, h, context.screen_for),
            frame_on_screen=lambda: context.screen_for(geometries[0]) if bounds is not None else None,
            without_ghost_area=without_ghost_area,
            preview_default_position=preview_default_position,
        )
    return [
        {"index": index, "field": "geometry", "before": before, "after": after}
        for index, (before, after) in changes.items() if before != after
    ], show_saved


class DocumentSession:
    def __init__(self) -> None:
        self._lock = RLock()
        self._document: UIDocument | None = None
        self._context: PreviewContext | None = None
        self._resolution: tuple[int, int] | None = None
        self._saved_positions = True
        self._project: Project | None = None
        self._standalone = False
        self._xml_encoding = False
        self._watch = XmlWatch()
        self._external: dict | None = None
        self._external_document: UIDocument | None = None
        self._published_raw: bytes | None = None
        self._source_past: list[UIDocument] = []
        self._source_future: list[UIDocument] = []

    def _reset_source_history(self) -> None:
        self._source_past.clear()
        self._source_future.clear()

    def _require(self) -> tuple[UIDocument, PreviewContext]:
        if self._document is None or self._context is None:
            raise ValueError("Nenhum XML aberto.")
        return self._document, self._context

    def open(
        self, path: str | Path | None, resolution: tuple[int, int] | None = None, *,
        saved_positions: bool = True, project: Project | None = None, standalone: bool = False,
        xml_encoding: bool = False,
    ) -> dict | None:
        with self._lock:
            if path is None:
                self._document = self._context = self._resolution = None
                self._project = None
                self._standalone = False
                self._reset_source_history()
                self._reset_watch()
                return None
            document = project.load_document(Path(path)) if project is not None else UIDocument.load(Path(path), xml_encoding=xml_encoding)
            context = PreviewContext.load(document.path, resolution, saved_positions=saved_positions)
            scene = describe_scene(document, context)
            self._document, self._context, self._resolution = document, context, resolution
            self._saved_positions = saved_positions
            self._project = project
            self._standalone = standalone
            self._xml_encoding = xml_encoding and project is None
            self._reset_source_history()
            self._reset_watch()
            return scene

    def configure_preview(
        self, path: str, resolution: tuple[int, int] | None, saved_positions: bool, *, keep_position_override: bool = False,
    ) -> dict | None:
        with self._lock:
            if self._document is None or self._document.path != Path(path).resolve():
                return None
            document, previous = self._require()
            effective = saved_positions and (previous.saved_positions if keep_position_override else True)
            context = PreviewContext.load(document.path, resolution, saved_positions=effective)
            scene = describe_scene(document, context)
            self._context, self._resolution, self._saved_positions = context, resolution, saved_positions
            return scene

    def edit(self, edits: list[dict]) -> dict:
        with self._lock:
            document, context = self._require()
            _apply_edits(document, edits)
            return describe_scene(document, context)

    def source(self) -> dict | None:
        with self._lock:
            return source_view(self._document) if self._document is not None else None

    def apply_source(self, path: str, text: str, expected: str) -> dict:
        with self._lock:
            document, context = self._require()
            if document.path != Path(path).resolve() or document.render_text() != expected:
                raise ValueError("O XML mudou desde o início da edição. Cancele e reabra a edição do código.")
            return self._replace_source(document, context, text, expected)

    def _replace_source(self, document: UIDocument, context: PreviewContext, text: str, current: str) -> dict:
        if text == current:
            return {"changed": False}
        try:
            replacement = replace_source(document, text)
        except SourceError as exc:
            return {"issue": {"message": str(exc), "line": exc.line, "column": exc.column}}
        scene = describe_scene(replacement, context)
        self._source_past.append(document)
        self._source_future.clear()
        self._document = replacement
        return {"changed": True, "doc": scene}

    def insert_controls(self, path: Path, official: str, ids: list[str], family: str | None = None) -> dict:
        with self._lock:
            document, context = self._require()
            if document.path != path:
                raise ValueError("O XML aberto mudou.")
            current = document.render_text()
            text, _ = game_updates.insert_with_family(current, official, family, set(ids), relative=path.name)
            return self._replace_source(document, context, text, current)

    def move_source_history(self, redo: bool) -> dict:
        with self._lock:
            document, context = self._require()
            source, target = (self._source_future, self._source_past) if redo else (self._source_past, self._source_future)
            if not source:
                raise ValueError("Sem edição de código no histórico.")
            scene = describe_scene(source[-1], context)
            self._document = source.pop()
            target.append(document)
            return scene

    def edit_canvas(self, edits: list[dict], locked: list[int], preview: bool, root_background: bool) -> dict:
        with self._lock:
            document, context = self._require()
            edits, show_saved = canvas_geometry_edits(
                document, context, edits, set(locked), preview=preview, root_background=root_background,
            )
            _apply_edits(document, edits)
            if not show_saved:
                context.saved = None
                context.saved_positions = False
            return {"doc": describe_scene(document, context), "edits": edits}

    def diff(self) -> str:
        with self._lock:
            document, _ = self._require()
            return document.unified_diff()

    def _require_standalone(self, path: Path) -> UIDocument:
        document, _ = self._require()
        if not self._standalone or path != document.path:
            raise ValueError("O arquivo avulso ativo mudou.")
        return document

    def compare_standalone(self, path: Path, project: Project | None, game: Path | None, source: str) -> str | None:
        with self._lock:
            document = self._require_standalone(path)
            return standalone_document.compare(document, standalone_document.StandaloneTextures(path.parent, project, game), source)

    def import_standalone(self, path: Path, project: Project, game: Path | None, **options) -> dict:
        with self._lock:
            result = standalone_document.import_document(self._require_standalone(path), project, game, **options)
            if not result["conflict"]:
                result["doc"] = self.open(result["path"], self._resolution, saved_positions=self._saved_positions, project=project)
            return result

    def plan_atlas(self, path: str, index: int, before: dict, after: dict, resize: bool) -> list[dict]:
        with self._lock:
            document, _ = self._require()
            index = _index(document, index)
            current = atlas.atlas_states(document, index)
            if (
                document.path != Path(path).resolve()
                or {name: UVRect(*_rect(rect, dimensions=False)) for name, rect in before.items()} != current
            ):
                raise ValueError("O elemento mudou desde o início da edição.")
            return atlas.atlas_edits(
                document, index, {name: UVRect(*_rect(rect)) for name, rect in after.items()}, resize,
            )

    def refresh_texts(self, project: str) -> dict | None:
        with self._lock:
            if self._document is None:
                return None
            document, context = self._require()
            ui = project_ui_root(document.path)
            if ui is None or ui.parent.resolve() != Path(project).resolve():
                return None
            context.refresh_labels(document.path)
            return describe_scene(document, context)

    def save(self, project: Project | None, *, expected_raw: bytes | None = None) -> dict:
        with self._lock:
            document, context = self._require()
            save_document(document, None if self._standalone else project, expected_raw=expected_raw)
            self._reset_source_history()
            self._reset_watch()
            return describe_scene(document, context)

    def revert(self) -> dict:
        with self._lock:
            document, _ = self._require()
            scene = self.open(document.path, self._resolution, saved_positions=self._saved_positions,
                              project=self._project, standalone=self._standalone, xml_encoding=self._xml_encoding)
            assert scene is not None
            return scene

    def _reset_watch(self) -> None:
        self._watch = XmlWatch()
        self._external = self._external_document = self._published_raw = None

    def _disk_path(self, document: UIDocument) -> Path:
        return self._project.read_path(document.path) if self._project is not None else document.path

    @staticmethod
    def _token(raw: bytes | None) -> str:
        return sha256(raw).hexdigest() if raw is not None else "missing"

    def watch(self, path: Path) -> dict | None:
        with self._lock:
            document = self._document
            if document is None or document.path != path:
                return None
            revision = self._watch.poll(self._disk_path(document))
            if revision is None:
                return self._external
            raw, = revision
            if raw is not None and raw in (document.raw, self._published_raw):
                self._external = self._external_document = None
                return None
            token = self._token(raw)
            if self._external is not None and self._external["token"] == token:
                return self._external
            self._external_document = None
            error = None
            if raw is None:
                error = "O XML aberto não está mais no disco."
            else:
                try:
                    self._external_document = UIDocument.from_bytes(path, raw, xml_encoding=self._xml_encoding)
                except DocumentError as exc:
                    error = str(exc)
            self._external = {"token": token, "error": error}
            return self._external

    def _checked_external(self, path: Path, token: str) -> UIDocument | None:
        document, _ = self._require()
        candidate, change = self._external_document, self._external
        if path != document.path or candidate is None or change is None or change["token"] != token:
            return None
        try:
            return candidate if read_revision(self._disk_path(document)) == candidate.raw else None
        except OSError:
            return None

    def reload_external(self, path: Path, token: str) -> dict | None:
        with self._lock:
            candidate = self._checked_external(path, token)
            if candidate is None:
                return None
            _, context = self._require()
            scene = describe_scene(candidate, context)
            self._document = candidate
            self._reset_source_history()
            self._reset_watch()
            return scene

    def compare_external(self, path: Path, token: str, draft: str | None = None) -> str | None:
        with self._lock:
            candidate = self._checked_external(path, token)
            if candidate is None:
                return None
            document, _ = self._require()
            return unified_xml_diff(candidate.text, document.render_text() if draft is None else draft,
                                    f"{path.name} (disco)", f"{path.name} (editor)")

    def save_checked(self, path: Path, token: str | None) -> dict:
        with self._lock:
            document, _ = self._require()
            if document.path != path:
                raise ValueError("O XML aberto mudou.")
            current = read_revision(self._disk_path(document))
            if current is None:
                raise ValueError("O XML aberto não está mais no disco.")
            if current != document.raw and self._token(current) != token:
                return {"conflict": self._token(current)}
            try:
                return {"doc": self.save(self._project, expected_raw=current)}
            except ExternalModificationError:
                return {"conflict": self._token(read_revision(self._disk_path(document)))}

    def note_published(self, target: Path, source: Path) -> None:
        with self._lock:
            if self._document is not None and self._document.path == target:
                try:
                    self._published_raw = source.read_bytes()
                except OSError:
                    pass
