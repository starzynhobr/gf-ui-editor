"""Pastas de resolução dentro da UI (`1600x900/BasicChar.xml`): só o caminho, sem Qt.

O jogo procura cada XML nelas antes da raiz (a regra está em `multi_resolution.layout_files`).
No projeto, são as versões que a pessoa criou para uma tela; as texturas continuam na raiz.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .project import Project

_FOLDER = re.compile(r"(\d{3,5})[xX](\d{3,5})")


def split(relative: str) -> tuple[tuple[int, int] | None, str]:
    """((1600, 900), "BasicChar.xml"), ou (None, o próprio caminho) fora de uma pasta de resolução."""
    folder, separator, name = relative.replace("\\", "/").partition("/")
    match = _FOLDER.fullmatch(folder) if separator else None
    return ((int(match[1]), int(match[2])), name) if match else (None, relative)


def is_layout_path(relative: str) -> bool:
    return split(relative)[0] is not None


def screen_of(project: "Project | None", path: Path) -> tuple[int, int] | None:
    """A tela da versão aberta; None para um XML comum."""
    if project is None or not project.contains(path):
        return None
    return split(project.relative_key(path))[0]


def texture_folder(project: "Project | None", path: Path) -> Path:
    """Onde ficam as texturas de um XML: ao lado dele ou, numa versão, na raiz da UI."""
    return project.ui_dir if project is not None and screen_of(project, path) is not None else path.parent


__all__ = ["split", "is_layout_path", "screen_of", "texture_folder"]
