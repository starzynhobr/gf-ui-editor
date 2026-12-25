"""Instalar, abrir para editar e atualizar pacotes do catálogo, sem Qt.

Instalar = projeto novo a partir da **UI oficial** + arquivos do pacote por cima + F5
normal (UICustom, pasta UI, Launcher.ini). Partir do oficial é obrigatório: o launcher
copia a UI por cima da pasta UI sem restaurar (vault/launcher.md), e o F5 de um projeto
manda o projeto inteiro (só o que difere do que está lá) para a pasta UI, então o que
outra UI tinha mudado volta ao oficial.

O projeto é **leve**: os arquivos oficiais ficam fixados pelo CRC no cache `.official-ui`
(como `convert_to_light`), e só os arquivos do pacote ficam em `ui/`. A origem (id,
versão, hash, arquivos aplicados) fica no `project.db` (chave `catalog` das configurações).

Kits de textos viram edições do projeto, com `original` = o registro atual do jogo. O
idioma do kit tem que ser o do jogo (`text_data.game_language`); o idioma fica guardado
por `remember_texts_language`, isolada para juntar com a branch `feat/text-language`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import shutil

from . import game_extras, gamedata, storage, text_data
from .catalog_package import PackageContents, PackageError, folder_name
from .project import GAME_ASSET_FOLDERS, MAP_FOLDER, Progress, Project, is_backup_file, replace_file

CATALOG_KEY = "catalog"  # configurações do project.db
TEXTS_LANGUAGE_KEY = "texts_language"


class InstallError(ValueError):
    """Instalação recusada. `code` estável para o front traduzir."""

    def __init__(self, code: str, **details: object):
        super().__init__(code)
        self.code = code
        self.details = details


@dataclass
class InstallResult:
    project: Project
    missing_official: list[str] = field(default_factory=list)  # oficiais sem cópia para restaurar
    text_warnings: list[str] = field(default_factory=list)  # registros do kit que o jogo não tem
    published: bool = False
    copied: int = 0
    texts_changed: int = 0
    select_in_launcher: bool = False
    version_backup: Path | None = None


# ---- idioma dos textos (ponto único para juntar com feat/text-language) -------------
def check_texts_language(kit_language: str | None, game_dir: Path) -> str:
    """Recusa aplicar um kit de outro idioma por cima do idioma atual do jogo."""
    if kit_language is None:
        raise InstallError("language_required")
    # O mesmo idioma que o F5 usa para escolher as edições (Launcher.ini, senão o T_TextIndex).
    game = text_data.current_language(game_dir)
    if game != kit_language:
        raise InstallError("language_mismatch", kit=kit_language, game=game)
    return game


def remember_texts_language(project_root: Path, language: str) -> None:
    """Guarda o idioma em que as edições do kit foram feitas.

    Cada edição já guarda o próprio idioma (D13); esta configuração só registra o idioma
    do kit instalado, para a interface mostrar.
    """
    storage.ProjectStore(project_root).save_settings_values({TEXTS_LANGUAGE_KEY: language})


def texts_language(project_root: Path) -> str | None:
    value = storage.ProjectStore(project_root).settings().get(TEXTS_LANGUAGE_KEY)
    return value if isinstance(value, str) else None


# ---- UI oficial como base -----------------------------------------------------------
def _skip_official(key: str) -> bool:
    parts = key.split("/")
    if len(parts) > 1 and (parts[0] in GAME_ASSET_FOLDERS or parts[0] == MAP_FOLDER):
        return True
    return is_backup_file(parts[-1])


def _official_blob(project: Project, key: str, entry: tuple[int, str]) -> str | None:
    """Blob do cache oficial para `key`: da pasta UI se ela ainda tem o oficial, senão do cache."""
    from . import game_updates

    assert project.game_dir is not None
    installed = project.game_dir / "UI" / key
    official = {key: entry}
    if gamedata.is_official(installed, key, official):
        try:
            return game_updates.cache_ui_file(installed, entry, project.root.parent)
        except (OSError, ValueError):
            pass
    cache = project.root.parent / game_updates.CACHE_FOLDER
    for extension in ("xml", "bin"):
        candidate = cache / f"{entry[1]}.{extension}"
        try:
            if candidate.stat().st_size == entry[0] and gamedata.file_crc(candidate) == entry[1]:
                return candidate.name
        except OSError:
            continue
    return None


def create_official_project(
    name: str, game_dir: Path, projects_root: Path, progress: Progress = None
) -> tuple[Project, list[str]]:
    """Projeto leve com a UI oficial inteira (sem ícones nem mapas). Devolve também os
    arquivos oficiais sem cópia disponível (nem na pasta UI nem no cache)."""
    official = gamedata.official_ui_files(game_dir)
    if not official:
        raise InstallError("official_list_missing")
    root = projects_root / folder_name(name)
    if root.exists():
        raise FileExistsError(root)
    project = Project(root, name, game_dir, {}, light=True)
    (root / "ui").mkdir(parents=True)
    keys = sorted((key for key in official if not _skip_official(key)), key=str.lower)
    missing: list[str] = []
    try:
        for done, key in enumerate(keys, 1):
            blob = _official_blob(project, key, official[key])
            if blob is None:
                missing.append(key)
            else:
                path = project.base_path(blob)
                project.base_files[key] = blob
                stat = path.stat()
                digest = project.base_hashes[key] = hashlib.sha1(path.read_bytes()).hexdigest()
                project._hash_cache[key] = (stat.st_size, stat.st_mtime_ns, digest)
            if progress is not None:
                progress(done, len(keys))
        if not project.base_files:
            raise InstallError("official_unavailable")
        project.save_manifest()
        store = storage.ProjectStore(root)
        store.save_base_hashes(project.base_hashes)
        store.save_file_hashes(project._hash_cache)
    except BaseException:
        storage.close_all()
        shutil.rmtree(root, ignore_errors=True)
        raise
    return project, missing


BOTTOM_SUFFIX = " HP embaixo"  # nome do pacote irmão, que no PC é a mesma UI


def ui_name(manifest: dict) -> str:
    """O nome da UI, sem dizer qual das duas versões de HP e MP é."""
    name = manifest["name"]
    if manifest.get("layout") and name.endswith(BOTTOM_SUFFIX):
        return name[:-len(BOTTOM_SUFFIX)].rstrip() or name
    return name


def unique_project_name(name: str, projects_root: Path) -> str:
    """Nome livre: "STZ-UI", "STZ-UI 2"… (pasta do projeto e do UICustom)."""
    from .project import projects_publishing_to

    candidate, number = name, 2
    while (projects_root / folder_name(candidate)).exists() or projects_publishing_to(
        folder_name(candidate), projects_root=projects_root
    ):
        candidate = f"{name} {number}"
        number += 1
    return candidate


# ---- aplicar o pacote ---------------------------------------------------------------
def _apply_ui(project: Project, contents: PackageContents, previous: list[str]) -> list[str]:
    """Copia os arquivos do pacote para ui/ e volta ao oficial os que a versão anterior trazia."""
    wanted = {name.lower() for name in contents.ui_files}
    for name in previous:
        if name.lower() not in wanted:
            # Volta a valer a cópia oficial fixada (projeto leve); arquivo novo do pacote some.
            (project.ui_dir / name).unlink(missing_ok=True)
            if name.lower() not in project._base_by_key():
                project.base_hashes.pop(name, None)
    applied: list[str] = []
    for name in contents.ui_files:
        source = contents.folder / "ui" / name
        target = project.ui_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        staged = target.with_name(f".{target.name}.gf-ui-editor.tmp")
        shutil.copyfile(source, staged)
        replace_file(staged, target)
        applied.append(name)
    project.files(refresh=True)
    return applied


def _apply_extras(project: Project, contents: PackageContents, previous: dict[str, str]) -> dict[str, str]:
    """Troca as imagens de fora da pasta UI da versão anterior pelas do pacote; devolve {nome: CRC}.

    A que a pessoa mudou vai antes para `.history/`: as Versões só guardam a pasta `ui/`.
    """
    from .versions import _backup_project_file

    for name in {*previous, *contents.extra_files}:
        mine = game_extras.files(project).get(name)
        if mine is None:
            continue
        if gamedata.file_crc(mine) != previous.get(name):
            _backup_project_file(project, mine)
        mine.unlink()
    game_extras.adopt(project, contents.folder)
    current = game_extras.files(project)
    return {name: gamedata.file_crc(current[name]) for name in contents.extra_files if name in current}


def _kit_edits(contents: PackageContents, game_dir: Path, language: str) -> tuple[dict[str, dict[str, text_data.TextEdit]], list[str]]:
    """Edições do kit sobre o jogo atual: mesmo número de colunas do registro do jogo."""
    edits: dict[str, dict[str, text_data.TextEdit]] = {}
    warnings: list[str] = []
    assert contents.texts is not None
    for file_name, records in contents.texts["files"].items():
        path = game_dir / text_data.TRANSLATE_DIR / file_name
        if not path.is_file():
            warnings.append(file_name)
            continue
        game_file = text_data.TextFile.load(path)
        for record_id, record in records.items():
            current = game_file.by_id.get(record_id)
            if current is None:
                warnings.append(f"{file_name} #{record_id}")
                continue
            if len(current.fields) != len(record["fields"]):
                raise InstallError("text_columns", file=file_name, record=record_id)
            edits.setdefault(file_name, {})[record_id] = text_data.TextEdit(list(record["fields"]), list(current.fields), language)
    return edits, warnings


def _apply_texts(project: Project, contents: PackageContents, previous: dict | None) -> list[str]:
    """Troca as edições do kit anterior pelas do novo, sem mexer nas que a pessoa fez à mão."""
    assert project.game_dir is not None
    language = text_data.current_language(project.game_dir)
    if contents.texts is not None:
        language = check_texts_language(contents.texts["language"], project.game_dir)
    current = text_data.load_edits(project.root, language)
    for file_name, ids in (previous or {}).items():
        for record_id in ids:
            current.get(file_name, {}).pop(record_id, None)
    warnings: list[str] = []
    if contents.texts is not None:
        edits, warnings = _kit_edits(contents, project.game_dir, language)
        for file_name, records in edits.items():
            current.setdefault(file_name, {}).update(records)
        remember_texts_language(project.root, language)
    text_data.save_edits(project.root, current, language=language)
    return warnings


def _origin(contents: PackageContents, package: dict, applied: list[str], extras: dict[str, str]) -> dict:
    texts = contents.texts or {"files": {}}
    return {
        "package_id": package.get("id"),
        "family": package.get("family") or package.get("id"),  # a UI: a mesma nas duas versões de HP e MP
        "name": ui_name(contents.manifest),
        "type": contents.manifest["type"],
        "version": contents.manifest["version"],
        "sha256": package.get("sha256"),
        "language": contents.language,
        "author": package.get("author"),
        "installed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": applied,
        "extras": extras,
        "texts": {name: sorted(records) for name, records in texts["files"].items()},
        "sent": bool(package.get("sent")),
    }


def settle(project: Project, applied: list[str]) -> None:
    """Os arquivos do pacote passam a ser a base: "alterado" = mexido depois de instalar."""
    for name in applied:
        path = project.ui_dir / name
        digest = hashlib.sha1(path.read_bytes()).hexdigest()
        stat = path.stat()
        project.base_hashes[name] = digest
        project._hash_cache[name] = (stat.st_size, stat.st_mtime_ns, digest)
    store = storage.ProjectStore(project.root)
    store.save_base_hashes(project.base_hashes)
    store.save_file_hashes({name: project._hash_cache[name] for name in applied})
    project.invalidate_changes()


def origin(project_root: Path) -> dict | None:
    """De onde o projeto veio no catálogo (None = projeto comum)."""
    if not storage.is_project(project_root):
        return None
    value = storage.ProjectStore(project_root).settings().get(CATALOG_KEY)
    return value if isinstance(value, dict) else None


def _publish(project: Project, texts_disabled: bool, result: InstallResult, progress: Progress) -> None:
    from . import publishing

    outcome = publishing.publish_project(project, texts_disabled, progress)
    result.published = True
    result.copied = outcome.result.copied_to_ui
    result.texts_changed = outcome.texts.changed
    result.text_warnings += outcome.texts.warnings
    result.select_in_launcher = publishing.needs_launcher_selection(outcome.result, project.custom_name)


def install(
    contents: PackageContents,
    package: dict,
    *,
    game_dir: Path,
    projects_root: Path,
    send_to_game: bool,
    texts_disabled: bool = False,
    progress: Progress = None,
) -> InstallResult:
    """Cria o projeto (UI oficial + pacote) e, com `send_to_game`, faz o F5.

    `package`: id e sha256 do índice do catálogo, autor (para a origem).
    """
    if contents.texts is not None:
        check_texts_language(contents.texts["language"], game_dir)  # antes de criar qualquer coisa
    name = unique_project_name(ui_name(contents.manifest), projects_root)
    project, missing = create_official_project(name, game_dir, projects_root, progress)
    try:
        applied = _apply_ui(project, contents, [])
        extras = _apply_extras(project, contents, {})
        applied_lower = {item.lower() for item in applied}
        missing = [item for item in missing if item.lower() not in applied_lower]
        warnings = _apply_texts(project, contents, None)
        settle(project, applied)
        storage.ProjectStore(project.root).save_settings_values(
            {CATALOG_KEY: _origin(contents, {**package, "sent": send_to_game}, applied, extras)}
        )
    except BaseException:
        storage.close_all()
        shutil.rmtree(project.root, ignore_errors=True)
        raise
    result = InstallResult(project, missing, warnings)
    if send_to_game:
        _publish(project, texts_disabled, result, progress)
    return result


def local_changes(project: Project) -> list[str]:
    """O que a pessoa mudou depois de instalar (arquivos e textos), para avisar antes de atualizar."""
    project.invalidate_changes()
    changed = sorted(project.modified_files())
    data = origin(project.root) or {}
    installed = {(name, record_id) for name, ids in (data.get("texts") or {}).items() for record_id in ids}
    for name, records in text_data.load_edits(project.root).items():
        changed += [f"{name} #{record_id}" for record_id in records if (name, record_id) not in installed]
    ours = data.get("extras") or {}
    now = {name: gamedata.file_crc(path) for name, path in game_extras.files(project).items()}
    return changed + sorted(name for name in {*ours, *now} if ours.get(name) != now.get(name))


def update(
    project: Project,
    contents: PackageContents,
    package: dict,
    *,
    force: bool = False,
    send_to_game: bool | None = None,
    texts_disabled: bool = False,
    progress: Progress = None,
) -> InstallResult:
    """Aplica a versão nova no projeto instalado. Com mudanças locais, só com `force`;
    antes de mexer, guarda uma versão do projeto (Versões) para dar para voltar."""
    from .versions import save_version

    data = origin(project.root)
    if data is None:
        raise InstallError("not_from_catalog")
    package = {"family": data.get("family"), **{key: value for key, value in package.items() if value is not None}}
    if package.get("id") and data.get("package_id") and package["id"] != data["package_id"]:
        raise InstallError("other_package")
    changes = local_changes(project)
    if changes and not force:
        raise InstallError("local_changes", files=changes[:50], count=len(changes))
    if contents.texts is not None:
        assert project.game_dir is not None
        check_texts_language(contents.texts["language"], project.game_dir)
    backup = save_version(project, f"antes de atualizar para {contents.manifest['version']}")
    applied = _apply_ui(project, contents, list(data.get("files") or []))
    extras = _apply_extras(project, contents, data.get("extras") or {})
    warnings = _apply_texts(project, contents, data.get("texts"))
    settle(project, applied)
    sent = data.get("sent") if send_to_game is None else send_to_game
    storage.ProjectStore(project.root).save_settings_values(
        {CATALOG_KEY: _origin(contents, {**package, "sent": sent}, applied, extras)}
    )
    result = InstallResult(project, [], warnings, version_backup=backup)
    if sent:
        _publish(project, texts_disabled, result, progress)
    return result


def installed_packages(projects_root: Path) -> list[dict]:
    """Projetos que vieram do catálogo: raiz, nome do projeto e a origem."""
    from .project import list_projects

    rows = []
    for root in list_projects(projects_root):
        settings = storage.peek_settings(root) or {}
        data = settings.get(CATALOG_KEY)
        if isinstance(data, dict) and isinstance(data.get("package_id"), str):
            rows.append({"root": str(root), "project": str(settings.get("name") or root.name), **data})
    return rows


def package_digest(path: Path) -> str:
    from .catalog_package import sha256_file

    return sha256_file(path)


__all__ = [
    "CATALOG_KEY", "InstallError", "InstallResult", "PackageError", "check_texts_language",
    "create_official_project", "install", "installed_packages", "local_changes", "origin", "settle", "ui_name",
    "package_digest", "remember_texts_language", "texts_language", "unique_project_name", "update",
]
