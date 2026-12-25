"""HP e MP em cima ou embaixo no mesmo projeto.

As duas disposições de uma UI só diferem na placa: `BasicChar.xml` (e as cópias dele por resolução) e a textura dela.
A que vale fica em `ui/`; a outra, em `.plates/<top|bottom>/`, com o que a pessoa editou nela. Trocar é copiar uma
no lugar da outra. Quem baixou uma só do catálogo recebe a outra do pacote irmão.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import json
from pathlib import Path
import re
import shutil
import tempfile

from . import hud_layout, multi_resolution, storage, ui_health
from .project import TEMP_PREFIX, Project

FOLDER = ".plates"
TOP, BOTTOM = "top", "bottom"
LAYOUTS = (TOP, BOTTOM)
WINDOW = "BasicChar.xml"
STATE = "state.json"
_SCREENS = "screens"  # as cópias de `resolutions/<LxA>/` dentro do guardado
_OWN_TEXTURE = re.compile(r"^(uiobj-placa-|comp-basicchar-).*\.dds$", re.IGNORECASE)
_TEXTURE = re.compile(r'BGmap="([^"]+\.dds)"', re.IGNORECASE)


def other(layout: str) -> str:
    return BOTTOM if layout == TOP else TOP


def layout_of(text: str) -> str:
    hp = next((c for c in ui_health._controls(text) if c.window_id == "5100"), None)
    return BOTTOM if hp is not None and hp.rect[1] >= 300 else TOP


def layout_at(root: Path) -> str:
    """A disposição que vale numa pasta de projeto. Sem a janela própria vale a oficial, em cima."""
    path = hud_layout.window_path(root / "ui", "BasicChar")
    try:
        return layout_of(path.read_bytes().decode("latin-1")) if path is not None else TOP
    except OSError:
        return TOP


def current(project: Project) -> str:
    return layout_at(project.root)


def _is_plate(relative: Path) -> bool:
    if relative.name.lower() != WINDOW.lower():
        return False
    return len(relative.parts) == 1 or (len(relative.parts) == 2 and multi_resolution.parse_resolution_key(relative.parts[0]) is not None)


def _plate_files(folder: Path) -> dict[str, Path]:
    """`BasicChar.xml` e `<LxA>/BasicChar.xml` de uma pasta."""
    if not folder.is_dir():
        return {}
    found = [*folder.glob("*.xml"), *folder.glob("*/*.xml")]
    return {path.relative_to(folder).as_posix(): path for path in found if _is_plate(path.relative_to(folder))}


def _textures(files: dict[str, Path]) -> set[str]:
    return {name.lower() for path in files.values() for name in _TEXTURE.findall(path.read_bytes().decode("latin-1"))}


def stored(project: Project, layout: str) -> Path | None:
    folder = project.root / FOLDER / layout
    return folder if (folder / STATE).is_file() else None


def stored_package(project: Project, layout: str) -> dict:
    """De que pacote veio a placa guardada ({} = feita no próprio projeto)."""
    folder = stored(project, layout)
    try:
        value = json.loads((folder / STATE).read_text(encoding="utf-8")).get("package") if folder else None
    except (OSError, ValueError):
        value = None
    return value if isinstance(value, dict) else {}


def store(project: Project) -> str:
    """Guarda a placa que vale agora, para voltar a ela. Devolve a disposição dela."""
    from . import catalog_install

    layout = current(project)
    target = project.root / FOLDER / layout
    staged = target.with_name(f"{layout}.tmp")
    shutil.rmtree(staged, ignore_errors=True)
    (staged / "ui").mkdir(parents=True)
    files = _plate_files(project.ui_dir)
    for name, path in files.items():
        (staged / "ui" / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(path, staged / "ui" / name)
    used = _textures(files)
    for path in project.ui_dir.glob("*.dds"):
        if path.name.lower() in used and _OWN_TEXTURE.match(path.name):
            shutil.copyfile(path, staged / "ui" / path.name)
    screens = multi_resolution.ResolutionStore(project.root)
    for name, path in _plate_files(screens.variants_root).items():
        (staged / _SCREENS / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, staged / _SCREENS / name)
    settings = screens.load()
    origin = catalog_install.origin(project.root) or {}
    (staged / STATE).write_text(json.dumps({
        "layout": settings.layout, "base": list(settings.base) if settings.base else None,
        "package": {key: origin.get(key) for key in ("package_id", "version", "sha256")} if origin else None,
    }), encoding="utf-8")
    shutil.rmtree(target, ignore_errors=True)
    staged.rename(target)
    return layout


def forget(project: Project, layout: str) -> None:
    shutil.rmtree(project.root / FOLDER / layout, ignore_errors=True)


def _apply(project: Project, source: Path) -> list[str]:
    """Põe a placa de `source` (um guardado, ou a pasta de um pacote) no lugar da atual."""
    wanted = _plate_files(source / "ui")
    if not project.light and not any("/" not in name for name in wanted):
        raise ValueError("A outra versão não traz a placa de HP e MP.")
    mine = {path.name.lower() for path in project.ui_dir.glob("*.dds")}
    used, changed = _textures(wanted), []
    for path in (source / "ui").glob("*.dds"):
        # O que a UI já tem fica com a arte dela, menos a textura que é só da placa.
        if path.name.lower() in used and (path.name.lower() not in mine or _OWN_TEXTURE.match(path.name)):
            project.write_from(path.name, path)
            changed.append(path.name)
    keep = {name.lower() for name in wanted}
    # A textura que é só da placa antiga sai junto, se nenhuma outra janela a usa.
    left = {name for name in _textures(_plate_files(project.ui_dir)) - used if _OWN_TEXTURE.match(name)}
    if left:
        others = {path.name: path for path in project.ui_dir.glob("*.xml") if path.name.lower() != WINDOW.lower()}
        left -= _textures(others)
        for path in [path for path in project.ui_dir.glob("*.dds") if path.name.lower() in left]:
            path.unlink()
    for name, path in _plate_files(project.ui_dir).items():
        if name.lower() not in keep:
            path.unlink()
    for name, path in wanted.items():
        project.write_from(name, path)
        changed.append(name)
    screens = multi_resolution.ResolutionStore(project.root)
    for path in _plate_files(screens.variants_root).values():
        path.unlink()
    for name, path in _plate_files(source / _SCREENS).items():
        (screens.variants_root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, screens.variants_root / name)
    if (source / STATE).is_file():
        state = json.loads((source / STATE).read_text(encoding="utf-8"))
        settings = screens.load()
        settings.layout, settings.base = bool(state.get("layout")), tuple(state["base"]) if state.get("base") else settings.base
        screens.save(settings)
    project.files(refresh=True)
    return changed


def switch(project: Project, layout: str, source: Path | None = None, package: dict | None = None) -> tuple[list[str], Path]:
    """Troca a disposição do projeto, guardando a atual. `source`: pasta do pacote irmão; sem ela, vale a guardada.

    `package`: id, versão e hash do pacote irmão, para o projeto do catálogo continuar recebendo atualizações.
    """
    from . import catalog_install
    from .versions import save_version

    folder = source or stored(project, layout)
    if folder is None:
        raise ValueError("Este projeto não tem a outra versão de HP e MP.")
    package = package or stored_package(project, layout)
    backup = save_version(project, "antes de trocar HP e MP de lugar")
    before = {path.relative_to(project.ui_dir).as_posix() for path in project.ui_dir.rglob("*") if path.is_file()}
    store(project)
    changed = _apply(project, folder)
    forget(project, layout)  # agora ela é a que vale
    origin = catalog_install.origin(project.root)
    if origin is not None:
        gone = {name.lower() for name in before if not (project.ui_dir / name).is_file()}
        kept = [name for name in origin.get("files") or [] if name.lower() not in gone]
        known = {name.lower() for name in kept}
        catalog_install.settle(project, changed)
        for name in gone:
            if name not in {key.lower() for key in project._base_by_key()}:
                for key in [key for key in project.base_hashes if key.lower() == name]:
                    project.base_hashes.pop(key)
        storage.ProjectStore(project.root).save_settings_values({catalog_install.CATALOG_KEY: {
            **origin, **{key: value for key, value in package.items() if value and key in ("package_id", "version", "sha256")},
            "files": kept + [name for name in changed if name.lower() not in known],
        }})
    return changed, backup


@contextmanager
def with_layout(project: Project, layout: str, source: Path | None = None) -> Iterator[Project]:
    """Uma cópia temporária do projeto na outra disposição; o projeto não muda."""
    folder = source or stored(project, layout)
    if folder is None:
        raise ValueError("Este projeto não tem a outra versão de HP e MP.")
    root = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=project.root.parent))
    try:
        shutil.copytree(project.root, root, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".*"))
        copy = Project.load(root)
        try:
            _apply(copy, folder)
            yield copy
        finally:
            storage.close(copy.root)  # o Windows não apaga um banco aberto
    finally:
        shutil.rmtree(root, ignore_errors=True)


__all__ = ["BOTTOM", "FOLDER", "LAYOUTS", "TOP", "current", "forget", "layout_at", "layout_of", "other", "store", "stored", "stored_package", "switch", "with_layout"]
