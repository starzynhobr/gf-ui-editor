"""Importar componentes no projeto aberto (ver gf_ui_editor/components.py).

`spec`: {"kind": "plate" | "target" | "character"} mais
- modelo pronto: {"place": "top" | "bottom" | "target" | "character", "model": id}
- peça de outro projeto: {"source": pasta do projeto, "recolor": bool}
- peça de uma UI em .zip: {"zip": caminho, "recolor": bool}
- do catálogo, um componente ou uma UI que deixe: {"package": id, "recolor": bool}
"""
from __future__ import annotations

import base64
from pathlib import Path
import tempfile
import time

from .. import plates, project as project_module
from ..project import Project


CATALOG_PAGES = 8  # de 24 pacotes
PACKAGE_TTL = 600.0  # segundos até baixar de novo o mesmo pacote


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
        saved = plates.other(plates.current(project)) if kind == "plate" else None
        return {
            "models": [{"place": place, "items": items} for place, items in models.items()], "sources": sources,
            "saved": saved if saved and plates.stored(project, saved) is not None else None,
        }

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

    def components_catalog(self, kind: str) -> dict:
        """O que o catálogo tem desta peça: os componentes e as UIs que deixam usar as delas."""
        from .. import components
        from .catalog import _KNOWN, _error

        if kind not in components.WINDOWS or not self._catalog_enabled():
            return {"items": []}
        found, cursor = [], None
        try:
            client = self._catalog()
            for _page in range(CATALOG_PAGES):
                page = client.list_packages(cursor=cursor)
                found += [item for item in page["items"] if isinstance(item, dict) and kind in (item.get("pieces") or [])]
                cursor = page.get("next")
                if not cursor:
                    break
        except _KNOWN as exc:
            return _error(exc)
        found.sort(key=lambda item: item.get("type") != "component")  # as peças próprias primeiro
        return {"items": [{
            "id": item.get("id"), "name": item.get("name"), "type": item.get("type"),
            "author": (item.get("author") or {}).get("name") or "",
            "cover_url": item.get("cover_url") if client.is_catalog_file(item.get("cover_url")) else None,
        } for item in found]}

    def _package_source(self, package_id: str, kind: str) -> Project:
        """O último pacote fica extraído, como o .zip. Baixar para ver não conta como download."""
        from .. import catalog_package

        cached = getattr(self, "_component_package", None)
        if cached is None or cached[0] != package_id or time.monotonic() - cached[1] > PACKAGE_TTL:
            if cached is not None:
                self._component_package = None
                cached[2].cleanup()
            folder = tempfile.TemporaryDirectory(prefix="gf-ui-peca-", ignore_cleanup_errors=True)
            try:
                contents, _package = self._download_validated(package_id, Path(folder.name), preview=True)
            except BaseException:
                folder.cleanup()
                raise
            cached = self._component_package = (package_id, time.monotonic(), folder, contents)
        manifest = cached[3].manifest
        if manifest["type"] == "component":
            if manifest["component"] != kind:
                raise catalog_package.PackageError("bad_type", "component")
        elif not manifest.get("allows_derivatives", True):
            raise ValueError("O autor não permite usar peças desta UI.")
        return Project(cached[3].folder, manifest["name"], None, {})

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
        if spec.get("package"):
            source = self._package_source(str(spec["package"]), kind)
            return components.from_project(project, source, components.WINDOWS[kind], recolor=bool(spec.get("recolor", True)))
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
        from .catalog import _KNOWN, _error

        project = self._component_project()
        try:
            component = self._component(project, spec)
        except _KNOWN as exc:
            return _error(exc)
        images = components.preview(project, component)
        return {name: "data:image/png;base64," + base64.b64encode(data).decode("ascii") for name, data in images.items()}

    def components_import(self, spec: dict) -> dict:
        from .. import components
        from .catalog import _KNOWN, _error

        project = self._component_project()
        try:
            component = self._component(project, spec)
        except _KNOWN as exc:
            return _error(exc)
        files, backup = components.apply(project, component)
        if spec.get("package"):
            try:
                self._catalog().record_use(str(spec["package"]))
            except _KNOWN:
                pass  # a peça já está no projeto; só a contagem ficou sem
        path, open_path = project.ui_dir / f"{component.window}.xml", getattr(self, "_open_path", None)
        return {
            "files": files, "backup": str(backup), "path": str(path), "everywhere": component.everywhere,
            "open_affected": open_path is not None and Path(open_path).resolve() == path.resolve(),
        }
