"""Leitura da UI do projeto para agentes (MCP), sem Qt e sem gravar nada.

Lê o XML salvo no projeto (``Project.read_path``: num projeto leve, o oficial quando o
arquivo não foi alterado). Alterações ainda não salvas no editor não aparecem aqui.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from . import file_list
from .xml_document import UIDocument, UIElement

if TYPE_CHECKING:
    from .project import Project


def xml_files(project: "Project") -> list[dict]:
    """XMLs do projeto (caminho relativo à pasta da UI) e se diferem do oficial."""
    listing = file_list.project_listing(project)
    return [
        {"path": path.as_posix(), "modified": path.as_posix() in listing.modified}
        for path in sorted(listing.xml, key=lambda item: item.as_posix().lower())
    ]


def _load(project: "Project", xml: str) -> UIDocument:
    relative = Path(str(xml).replace("\\", "/"))
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Use o caminho relativo à pasta da UI do projeto (ex.: Bank.xml), não {xml}.")
    target = project.ui_dir / relative
    if not project.read_path(target).is_file():
        raise FileNotFoundError(f"{xml} não existe no projeto.")
    return project.load_document(target)


def _summary(element: UIElement) -> dict:
    x, y, width, height = element.geometry
    return {
        "index": element.index,
        "window_id": element.window_id,
        "parent_id": element.parent_id,
        "ctrl_type": element.ctrl_type,
        "kind": element.kind,
        # Largura e altura como o editor mostra (no XML, WindowHeight é a largura).
        "x": x, "y": y, "width": width, "height": height,
        "visible": element.visible,
        "text": element.window_text,
    }


def elements(project: "Project", xml: str) -> list[dict]:
    """Todos os elementos do XML, em ordem, com o resumo (posição, tamanho, texto)."""
    document = _load(project, xml)
    return [_summary(element) for element in document.elements]


def element(project: "Project", xml: str, window_id: str | None = None, index: int | None = None) -> dict:
    """Todas as propriedades de um elemento (pelo WindowID ou pela posição na lista)."""
    document = _load(project, xml)
    found = None
    if index is not None:
        found = document.elements[int(index)] if 0 <= int(index) < len(document.elements) else None
    elif window_id is not None:
        found = next((item for item in document.elements if item.window_id == str(window_id)), None)
    if found is None:
        raise ValueError(f"Elemento não encontrado em {xml}.")
    uv = found.uv
    return {
        **_summary(found),
        "attributes": dict(found.attrs),
        "texture": found.texture_name,
        "uv": None if uv is None else {"left": uv.left, "top": uv.top, "width": uv.width, "height": uv.height},
        "button_uvs": {
            state: {"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height}
            for state, rect in found.button_uvs.items()
        },
        "text_props": dict(found.text_props),
        "font": dict(found.font_attrs),
        "children": list(found.child_tags),
    }


__all__ = ["element", "elements", "xml_files"]
