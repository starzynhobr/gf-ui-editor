"""Kits de textos do catálogo (`type=texts`): só mexem em `data/Translate`, sem projeto e sem Qt.

Decisão (vault/decisions.md, D-catálogo-textos): um kit de textos **não vira projeto** e não toca
na UI. Instalar grava os registros do kit direto nos `T_*.ini` do jogo, como os pacotes de ícones
fazem com `UI/skillicon` (catalog_icons). A UI escolhida no launcher não muda.

- Cada kit fica em `<projetos>/.catalog-texts/<jogo>/packs/<id>/`: `origin.json` (de onde veio,
  idioma, registros) e `kit.json` (o texto de cada registro como foi gravado). O texto que o jogo
  tinha antes do primeiro kit cobrir um registro fica em `originals.json`, para Remover devolver.
- Só vale no idioma do kit. O launcher trocou de idioma ou uma atualização regravou os arquivos:
  o kit fica "pendente" e volta com Reaplicar, ou sozinho no próximo F5 de qualquer projeto
  (`reapply`, chamado por `publishing.publish_texts`). Registro que o projeto também edita fica
  com o texto do projeto.
- Vários kits podem cobrir o mesmo registro: vale o instalado por último.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re

from . import text_data
from .catalog_icons import _game_key, _projects_root
from .catalog_package import PackageContents

STORE = ".catalog-texts"
ORIGIN = "origin.json"
KIT = "kit.json"
ORIGINALS = "originals.json"
_PACKAGE_ID = re.compile(r"^pkg_[0-9A-Za-z_-]{1,40}$")

Records = dict[str, dict[str, list[str]]]  # arquivo -> id -> colunas


class TextsKitError(ValueError):
    def __init__(self, code: str, **details: object):
        super().__init__(code)
        self.code = code
        self.details = details


# ---- onde fica ------------------------------------------------------------------------
def game_store(game_dir: Path, root: Path | None = None) -> Path:
    return _projects_root(root) / STORE / _game_key(game_dir)


def _pack_folder(game_dir: Path, package_id: str, root: Path | None) -> Path:
    if not _PACKAGE_ID.match(package_id or ""):
        raise TextsKitError("bad_package_id")
    return game_store(game_dir, root) / "packs" / package_id


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(f".{path.name}.tmp")
    staged.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(staged, path)


def _records(data: dict) -> Records:
    result: Records = {}
    for name, records in data.items():
        if not isinstance(name, str) or not isinstance(records, dict):
            continue
        for record_id, fields in records.items():
            if isinstance(record_id, str) and isinstance(fields, list) and all(isinstance(item, str) for item in fields):
                result.setdefault(name, {})[record_id] = list(fields)
    return result


# ---- registro dos kits instalados ------------------------------------------------------
def installed(game_dir: Path, root: Path | None = None) -> list[dict]:
    """Kits instalados neste jogo, do mais antigo ao mais novo (o último vence)."""
    packs = game_store(game_dir, root) / "packs"
    rows = []
    try:
        entries = list(os.scandir(packs))
    except OSError:
        return []
    for entry in entries:
        if not entry.is_dir() or not _PACKAGE_ID.match(entry.name):
            continue
        data = _read_json(Path(entry.path) / ORIGIN)
        if data.get("package_id") == entry.name:
            data["folder"] = entry.path
            rows.append(data)
    rows.sort(key=lambda row: str(row.get("installed_at") or ""))
    return rows


def _kit(row: dict) -> Records:
    return _records(_read_json(Path(row["folder"]) / KIT))


def _overlay(game_dir: Path, language: str, root: Path | None, skip: str | None = None) -> Records:
    """Texto que vale em cada registro, somando os kits do idioma (o instalado por último vence)."""
    result: Records = {}
    for row in installed(game_dir, root):
        if row.get("package_id") == skip or row.get("language") != language:
            continue
        for name, records in _kit(row).items():
            result.setdefault(name, {}).update(records)
    return result


# ---- gravar no jogo ---------------------------------------------------------------------
def _game_records(game_dir: Path, name: str) -> dict[str, list[str]] | None:
    path = game_dir / text_data.TRANSLATE_DIR / name
    if not path.is_file():
        return None
    return {record_id: list(record.fields) for record_id, record in text_data.TextFile.load(path).by_id.items()}


def _write(game_dir: Path, records: Records, language: str, root: Path | None) -> int:
    """Grava os registros no jogo (cópia do arquivo anterior em `history/`). Devolve os arquivos alterados."""
    if not records:
        return 0
    from .publishing import _snapshot_official_texts

    edits = {
        name: {record_id: text_data.TextEdit(fields, fields, language) for record_id, fields in items.items()}
        for name, items in records.items()
    }
    _snapshot_official_texts(game_dir, edits)  # o aviso de atualização continua com o oficial de referência
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    changed, _warnings = text_data.publish_edits(game_dir, edits, game_store(game_dir, root) / "history" / stamp)
    return changed


def _pending(kit: Records, game_dir: Path, skip: set[tuple[str, str]] = frozenset()) -> Records:
    """Registros do kit que o jogo não tem com o texto do kit (atualização, troca de idioma)."""
    result: Records = {}
    for name, records in kit.items():
        current = _game_records(game_dir, name)
        if current is None:
            continue
        for record_id, fields in records.items():
            if (name, record_id) in skip or record_id not in current:
                continue
            if current[record_id] != fields:
                result.setdefault(name, {})[record_id] = fields
    return result


def _save_originals(game_dir: Path, records: Records, root: Path | None, *, refresh: bool = False) -> None:
    """Guarda o texto do jogo dos registros que vão ser trocados (só o primeiro: é o "antes").

    `refresh`: o jogo regravou estes registros (atualização), então o texto atual é o novo "antes"."""
    path = game_store(game_dir, root) / ORIGINALS
    data = _read_json(path)
    language = text_data.current_language(game_dir)
    saved = _records(data.get(language) or {})
    for name, items in records.items():
        current = _game_records(game_dir, name) or {}
        for record_id in items:
            if record_id in current and (refresh or record_id not in saved.get(name, {})):
                saved.setdefault(name, {})[record_id] = current[record_id]
    data[language] = saved
    _write_json(path, data)


# ---- instalar, remover, reaplicar -------------------------------------------------------
def _kit_records(contents: PackageContents, game_dir: Path) -> tuple[Records, list[str]]:
    """Registros do kit que o jogo tem, com o mesmo número de colunas; avisos dos que faltam."""
    assert contents.texts is not None
    records: Records = {}
    warnings: list[str] = []
    for name, items in contents.texts["files"].items():
        current = _game_records(game_dir, name)
        if current is None:
            warnings.append(name)
            continue
        for record_id, record in items.items():
            fields = list(record["fields"])
            if record_id not in current:
                warnings.append(f"{name} #{record_id}")
                continue
            if len(current[record_id]) != len(fields):
                raise TextsKitError("text_columns", file=name, record=record_id)
            records.setdefault(name, {})[record_id] = fields
    return records, warnings


def _origin(contents: PackageContents, package: dict, records: Records) -> dict:
    return {
        "package_id": package.get("id"),
        "name": contents.manifest["name"],
        "type": "texts",
        "version": contents.manifest["version"],
        "sha256": package.get("sha256"),
        "author": package.get("author"),
        "language": contents.texts["language"] if contents.texts else None,
        "installed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "files": {name: sorted(items) for name, items in records.items()},
        "count": sum(len(items) for items in records.values()),
    }


def install(contents: PackageContents, package: dict, *, game_dir: Path, root: Path | None = None) -> dict:
    """Instala (ou atualiza) um kit de textos direto em `data/Translate`. Devolve a origem gravada
    com `changed` (arquivos alterados), `warnings` (registros que o jogo não tem) e `updated`."""
    if contents.manifest.get("type") != "texts" or contents.texts is None:
        raise TextsKitError("not_texts")
    language = text_data.current_language(game_dir)
    kit_language = contents.texts.get("language")
    if kit_language and kit_language != language:
        raise TextsKitError("language_mismatch", kit=kit_language, game=language)
    package_id = str(package.get("id") or "")
    pack = _pack_folder(game_dir, package_id, root)
    previous = next((row for row in installed(game_dir, root) if row.get("package_id") == package_id), None)
    records, warnings = _kit_records(contents, game_dir)
    # Registros da versão anterior que a nova não traz voltam ao de outro kit ou ao original.
    gone = 0
    if previous is not None:
        old = _kit(previous)
        dropped = {
            name: {record_id: fields for record_id, fields in items.items() if record_id not in records.get(name, {})}
            for name, items in old.items()
        }
        gone = _restore(game_dir, {name: items for name, items in dropped.items() if items}, package_id, root)
    _save_originals(game_dir, records, root)
    origin = _origin(contents, {**package, "id": package_id}, records)
    _write_json(pack / KIT, records)
    _write_json(pack / ORIGIN, origin)
    changed = _write(game_dir, records, language, root)
    return {**origin, "changed": changed, "warnings": warnings, "removed": gone, "updated": previous is not None}


def _restore(game_dir: Path, records: Records, package_id: str, root: Path | None) -> int:
    """Devolve registros que este kit não cobre mais, se o jogo ainda tem o texto dele.

    Vale o texto de outro kit instalado; sem nenhum, o que o jogo tinha antes do primeiro kit.
    Registro que alguém mudou depois (outro kit, F5 de um projeto) fica como está.
    """
    if not records:
        return 0
    language = text_data.current_language(game_dir)
    others = _overlay(game_dir, language, root, skip=package_id)
    path = game_store(game_dir, root) / ORIGINALS
    data = _read_json(path)
    originals = _records(data.get(language) or {})
    back: Records = {}
    for name, items in records.items():
        current = _game_records(game_dir, name) or {}
        for record_id, fields in items.items():
            if current.get(record_id) != fields:
                continue
            target = others.get(name, {}).get(record_id) or originals.get(name, {}).get(record_id)
            if target is not None:
                back.setdefault(name, {})[record_id] = target
            if record_id not in others.get(name, {}):
                originals.get(name, {}).pop(record_id, None)
    data[language] = originals
    _write_json(path, data)
    _write(game_dir, back, language, root)
    return sum(len(items) for items in back.values())


def remove(package_id: str, *, game_dir: Path, root: Path | None = None) -> int:
    """Tira o kit: cada registro dele que ainda está no jogo volta ao de outro kit ou ao de antes."""
    pack = _pack_folder(game_dir, package_id, root)
    row = next((item for item in installed(game_dir, root) if item.get("package_id") == package_id), None)
    if row is None:
        raise TextsKitError("not_installed_here")
    kit = _kit(row)
    restored = 0
    if row.get("language") == text_data.current_language(game_dir):
        restored = _restore(game_dir, kit, package_id, root)
    for name in (ORIGIN, KIT):
        (pack / name).unlink(missing_ok=True)
    try:
        pack.rmdir()
    except OSError:
        pass
    return restored


def status(game_dir: Path, root: Path | None = None) -> dict[str, dict]:
    """Por kit: `pending` (registros que o jogo não tem com o texto do kit) e `other_language`."""
    language = text_data.current_language(game_dir)
    result = {}
    for row in installed(game_dir, root):
        other = row.get("language") not in (None, language)
        pending = 0 if other else sum(len(items) for items in _pending(_kit(row), game_dir).values())
        result[str(row["package_id"])] = {"pending": pending, "other_language": other}
    return result


def reapply(game_dir: Path, root: Path | None = None, *, skip: set[tuple[str, str]] = frozenset()) -> int:
    """Grava de novo os kits do idioma atual que o jogo perdeu. `skip` = (arquivo, id) que um
    projeto edita: o texto do projeto vence. Devolve quantos registros foram regravados."""
    language = text_data.current_language(game_dir)
    pending = _pending(_overlay(game_dir, language, root), game_dir, skip)
    if not pending:
        return 0
    _save_originals(game_dir, pending, root, refresh=True)
    _write(game_dir, pending, language, root)
    return sum(len(items) for items in pending.values())


__all__ = ["TextsKitError", "game_store", "install", "installed", "reapply", "remove", "status"]
