"""Pacotes de ícones de skill do catálogo (`type=icons`): ajuste por cima da pasta UI, sem Qt.

Decisão (vault/decisions.md, D-catálogo-ícones): um pacote de ícones **não vira projeto**.
Instalar grava só os ícones do pacote em `UI/skillicon` do jogo, sem restaurar a UI oficial e
sem mexer na UI escolhida no launcher. Isso convive com a UI em uso porque:

- o launcher copia a UI escolhida por cima da pasta UI sem restaurar nada (vault/launcher.md),
  e as UIs de UICustom só levam o que difere do oficial: nenhuma traz `skillicon`, a não ser
  que o projeto tenha mudado aquele ícone;
- o F5 de um projeto comum não toca em `skillicon` (a pasta fica fora da lista do projeto);
  num projeto com "incluir ícones", `Project.publish` pula os ícones que um pacote instalado
  cobre e que o projeto não mudou (`overlay_keys`). Ícone que o próprio projeto mudou vence,
  como venceria no launcher.

Cada pacote fica guardado em `<projetos>/.catalog-icons/<jogo>/packs/<id>/` (ícones validados
e `origin.json`); o que estava no jogo antes do primeiro pacote cobrir um ícone fica em
`originals/`, para remover devolver. Vários pacotes podem cobrir o mesmo ícone: vale o
instalado por último; remover um devolve o do outro pacote, ou o original.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

from . import gamedata
from .catalog_package import ICON_FOLDER, PackageContents

STORE = ".catalog-icons"
ORIGIN = "origin.json"
_PACKAGE_ID = re.compile(r"^pkg_[0-9A-Za-z_-]{1,40}$")


class IconsError(ValueError):
    def __init__(self, code: str, **details: object):
        super().__init__(code)
        self.code = code
        self.details = details


# ---- onde fica ------------------------------------------------------------------------
def _projects_root(root: Path | None) -> Path:
    if root is not None:
        return root
    from . import project

    return project.PROJECTS_ROOT


def _game_key(game_dir: Path) -> str:
    return hashlib.sha1(os.path.normcase(os.path.abspath(game_dir)).encode("utf-8")).hexdigest()[:12]


def game_store(game_dir: Path, root: Path | None = None) -> Path:
    return _projects_root(root) / STORE / _game_key(game_dir)


def _pack_folder(game_dir: Path, package_id: str, root: Path | None) -> Path:
    if not _PACKAGE_ID.match(package_id or ""):
        raise IconsError("bad_package_id")
    return game_store(game_dir, root) / "packs" / package_id


def game_icon_folder(game_dir: Path, *, create: bool = False) -> Path:
    """`UI/skillicon` do jogo (o nome pode vir com outras maiúsculas)."""
    ui = game_dir / "UI"
    try:
        for entry in os.scandir(ui):
            if entry.is_dir() and entry.name.lower() == ICON_FOLDER:
                return Path(entry.path)
    except OSError:
        pass
    folder = ui / ICON_FOLDER
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    return folder


# ---- registro dos pacotes instalados -----------------------------------------------------
def installed(game_dir: Path, root: Path | None = None) -> list[dict]:
    """Pacotes de ícones instalados neste jogo, do mais antigo ao mais novo (o último vence)."""
    packs = game_store(game_dir, root) / "packs"
    rows = []
    try:
        entries = list(os.scandir(packs))
    except OSError:
        return []
    for entry in entries:
        if not entry.is_dir() or not _PACKAGE_ID.match(entry.name):
            continue
        try:
            data = json.loads((Path(entry.path) / ORIGIN).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("package_id") == entry.name:
            data["folder"] = entry.path
            rows.append(data)
    rows.sort(key=lambda row: str(row.get("installed_at") or ""))
    return rows


def overlay(game_dir: Path, root: Path | None = None) -> dict[str, Path]:
    """Nome do ícone em minúsculas -> arquivo do pacote que vale (o instalado por último)."""
    result: dict[str, Path] = {}
    for row in installed(game_dir, root):
        folder = Path(row["folder"]) / "icons"
        for name in row.get("files") or []:
            if isinstance(name, str):
                result[name.lower()] = folder / name
    return result


def overlay_keys(game_dir: Path, root: Path | None = None) -> set[str]:
    """Chaves relativas a UI/ (`skillicon/<nome>` em minúsculas) cobertas por pacotes de ícones."""
    return {f"{ICON_FOLDER}/{name}" for name in overlay(game_dir, root)}


# ---- gravar no jogo ---------------------------------------------------------------------
def _write(target: Path, data: bytes) -> bool:
    try:
        if target.is_file() and target.read_bytes() == data:
            return False
    except OSError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = target.with_name(f".{target.name}.gf-ui-editor.tmp")
    staged.write_bytes(data)
    os.replace(staged, target)
    return True


def _remember(game_dir: Path, written: dict[str, Path]) -> None:
    """O editor escreveu estes ícones: o "Puxar" e o F5 não os tratam como edição de fora."""
    from . import game_sync

    entries = {}
    for name, path in written.items():
        try:
            entries[f"{ICON_FOLDER}/{name}".lower()] = gamedata.file_crc(path)
        except OSError:
            continue
    game_sync.remember_sent(game_dir, entries)


def _restore(game_dir: Path, name: str, root: Path | None, folder: Path) -> None:
    """Devolve um ícone que nenhum pacote cobre mais: o de outro pacote, senão o original."""
    other = overlay(game_dir, root).get(name.lower())
    target = folder / name
    if other is not None and other.is_file():
        _write(target, other.read_bytes())
        _remember(game_dir, {name: target})
        return
    originals = game_store(game_dir, root) / "originals"
    original = originals / name
    if original.is_file():
        _write(target, original.read_bytes())
        _remember(game_dir, {name: target})
        original.unlink()
    elif original.with_name(f"{name}.none").is_file():
        # O ícone não existia no jogo antes: sai de novo.
        target.unlink(missing_ok=True)
        original.with_name(f"{name}.none").unlink()


def _apply(game_dir: Path, names: list[str], source: Path, root: Path | None) -> int:
    from .skill_icons import pin_official

    folder = game_icon_folder(game_dir, create=True)
    pin_official(game_dir, names, root)  # o "antes" continua visível depois de trocar
    covered = overlay(game_dir, root)
    originals = game_store(game_dir, root) / "originals"
    written: dict[str, Path] = {}
    for name in names:
        target = folder / name
        saved = (originals / name).is_file() or (originals / f"{name}.none").is_file()
        if name.lower() not in covered and not saved:
            # Primeiro pacote a cobrir este ícone: guarda o que o jogo tinha.
            originals.mkdir(parents=True, exist_ok=True)
            if target.is_file():
                shutil.copyfile(target, originals / name)
            else:
                (originals / f"{name}.none").write_bytes(b"")
        if _write(target, (source / name).read_bytes()):
            written[name] = target
    _remember(game_dir, written)
    return len(written)


def _origin(contents: PackageContents, package: dict) -> dict:
    return {
        "package_id": package.get("id"),
        "name": contents.manifest["name"],
        "type": "icons",
        "version": contents.manifest["version"],
        "sha256": package.get("sha256"),
        "author": package.get("author"),
        "installed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "files": list(contents.icon_files),
    }


def install(contents: PackageContents, package: dict, *, game_dir: Path, root: Path | None = None) -> dict:
    """Instala (ou atualiza) um pacote de ícones por cima da pasta UI. Devolve a origem gravada
    com `copied` (ícones regravados no jogo) e `removed` (os da versão anterior que saíram)."""
    if contents.manifest.get("type") != "icons" or not contents.icon_files:
        raise IconsError("not_icons")
    package_id = str(package.get("id") or "")
    pack = _pack_folder(game_dir, package_id, root)
    previous = next((row for row in installed(game_dir, root) if row.get("package_id") == package_id), None)
    staged = pack.with_name(f".{pack.name}.new")
    shutil.rmtree(staged, ignore_errors=True)
    (staged / "icons").mkdir(parents=True)
    for name in contents.icon_files:
        shutil.copyfile(contents.folder / "ui" / ICON_FOLDER / name, staged / "icons" / name)
    origin = _origin(contents, package)
    (staged / ORIGIN).write_text(json.dumps(origin, ensure_ascii=False, indent=1), encoding="utf-8")
    old_files = [name for name in (previous or {}).get("files") or [] if isinstance(name, str)]
    # O pacote antigo sai do registro antes de aplicar: os ícones dele que o novo não traz voltam.
    if pack.exists():
        shutil.rmtree(pack)
    gone = [name for name in old_files if name.lower() not in {item.lower() for item in contents.icon_files}]
    folder = game_icon_folder(game_dir, create=True)
    for name in gone:
        _restore(game_dir, name, root, folder)
    copied = _apply(game_dir, list(contents.icon_files), staged / "icons", root)
    os.replace(staged, pack)
    return {**origin, "copied": copied, "removed": len(gone), "updated": previous is not None}


def remove(package_id: str, *, game_dir: Path, root: Path | None = None) -> int:
    """Tira o pacote: cada ícone dele que ainda está no jogo volta ao de outro pacote ou ao original."""
    pack = _pack_folder(game_dir, package_id, root)
    row = next((item for item in installed(game_dir, root) if item.get("package_id") == package_id), None)
    if row is None:
        raise IconsError("not_installed_here")
    files = [name for name in row.get("files") or [] if isinstance(name, str)]
    icons = pack / "icons"
    folder = game_icon_folder(game_dir)
    # Ícones que alguém mudou depois (outro pacote, F5 de um projeto) ficam como estão.
    mine = []
    for name in files:
        try:
            if (folder / name).read_bytes() == (icons / name).read_bytes():
                mine.append(name)
        except OSError:
            continue
    shutil.rmtree(pack)
    for name in mine:
        _restore(game_dir, name, root, folder)
    # Original de um ícone que nenhum pacote cobre mais e que não estava mais no jogo como nosso.
    covered = overlay(game_dir, root)
    originals = game_store(game_dir, root) / "originals"
    for name in files:
        if name.lower() not in covered and name not in mine:
            (originals / name).unlink(missing_ok=True)
            (originals / f"{name}.none").unlink(missing_ok=True)
    return len(mine)


__all__ = [
    "IconsError", "game_icon_folder", "game_store", "install", "installed", "overlay", "overlay_keys", "remove",
]
