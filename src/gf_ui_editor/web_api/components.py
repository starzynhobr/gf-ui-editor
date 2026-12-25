"""Importar componentes no projeto aberto (ver gf_ui_editor/components.py).

`spec`: {"kind": "plate" | "target" | "character"} mais
- modelo pronto: {"place": "top" | "bottom" | "target" | "character", "model": id}
- peça de outro projeto: {"source": pasta do projeto, "recolor": bool}
- peça de uma UI em .zip: {"zip": caminho, "recolor": bool}
"""
from __future__ import annotations

import base64
from pathlib import Path
import tempfile

from .. import project as project_module
from ..project import Project


class ComponentsApi:
    def _component_project(self) -> Project:
        project = getattr(self, "_project", None)
        if project is None:
            raise ValueError("Abra um projeto para importar componentes.")
        return project

    def components_list(self, kind: str) -> dict:
        """Os modelos prontos, com miniatura nas cores do projeto, e os projetos que têm a janela."""
        from .. import components

        project = self._component_project()
        window = f"{components.WINDOWS[kind]}.xml".lower()
        models = components.model_items(project, kind)
        sources = []
        for root in project_module.list_projects(project_module.PROJECTS_ROOT):
            if root.resolve() == project.root.resolve():
                continue
            try:
                other = Project.load(root)
                if any(path.as_posix().lower() == window for path in other.files()):
                    sources.append({"root": str(root), "name": other.name})
            except (OSError, ValueError, KeyError):
                continue
        return {"models": [{"place": place, "items": items} for place, items in models.items()], "sources": sources}

    def _zip_source(self, path: Path) -> Project:
        """O último .zip fica extraído: a prévia e a importação pedem a mesma UI várias vezes."""
        from .. import components

        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        cached = getattr(self, "_component_zip", None)
        if cached is None or cached[0] != key:
            if cached is not None:
                self._component_zip = None
                cached[1].cleanup()
            folder = tempfile.TemporaryDirectory(prefix="gf-ui-peca-", ignore_cleanup_errors=True)
            try:
                source = components.open_zip(path, Path(folder.name))
            except BaseException:
                folder.cleanup()
                raise
            cached = self._component_zip = (key, folder, source)
        return cached[2]

    def _component(self, project: Project, spec: dict):
        from .. import components

        kind = spec.get("kind")
        if kind not in components.WINDOWS:
            raise ValueError("Componente desconhecido.")
        if spec.get("zip"):
            path = Path(spec["zip"])
            if path.suffix.lower() != ".zip" or not path.is_file():
                raise ValueError("Escolha um arquivo .zip de UI.")
            return components.from_project(project, self._zip_source(path), components.WINDOWS[kind], recolor=bool(spec.get("recolor", True)))
        if spec.get("source"):
            root = Path(spec["source"]).resolve()
            if root.parent != Path(project_module.PROJECTS_ROOT).resolve():
                raise ValueError("Escolha um projeto da lista.")
            return components.from_project(project, Project.load(root), components.WINDOWS[kind], recolor=bool(spec.get("recolor", True)))
        if spec.get("place") not in components.MODEL_KINDS[kind]:
            raise ValueError("Componente desconhecido.")
        return components.from_model(project, spec["place"], str(spec.get("model")))

    def components_preview(self, spec: dict) -> dict:
        from .. import components

        project = self._component_project()
        images = components.preview(project, self._component(project, spec))
        return {name: "data:image/png;base64," + base64.b64encode(data).decode("ascii") for name, data in images.items()}

    def components_import(self, spec: dict) -> dict:
        from .. import components

        project = self._component_project()
        component = self._component(project, spec)
        files, backup = components.apply(project, component)
        path, open_path = project.ui_dir / f"{component.window}.xml", getattr(self, "_open_path", None)
        return {
            "files": files, "backup": str(backup), "path": str(path), "everywhere": component.everywhere,
            "open_affected": open_path is not None and Path(open_path).resolve() == path.resolve(),
        }
