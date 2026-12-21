"""Ícones de skill (`UI/skillicon/*.dds`): nome da skill de cada ícone e imagens para o catálogo.

- O nome: `data/db/C_Spell.ini` (Big5) guarda o ícone na coluna 2 (o primeiro campo depois do
  ID, ex.: `50001|e0001|…`); o nome vem do `data/Translate/T_Spell.ini` (primeiro campo), no
  idioma do jogo. Vários registros dividem um ícone (níveis 1, 2, 3… e variantes): fica o
  nome sem o número do nível, e "+N" quando há outras skills.
- O ícone oficial ("antes"): o da pasta UI se ainda for o oficial (CRC do GameDataFileList),
  senão a cópia no cache `.official-ui` (guardada ao instalar um pacote de ícones).
- As imagens voltam como PNG (data URL) de 32×32; quem mostra amplia sem suavizar.
"""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
import re

from . import gamedata, text_data

ICON_FOLDER = "skillicon"
_LEVEL = re.compile(r"\s*(?:Lv\.?\s*)?\d+$", re.IGNORECASE)
_names_cache: dict[str, tuple[tuple, dict[str, str]]] = {}
MAX_PNG_SOURCE = 256 * 1024  # um ícone 128×128 RGBA tem 64 KB


def _signature(*paths: Path) -> tuple:
    result = []
    for path in paths:
        try:
            stat = os.stat(path)
            result.append((stat.st_mtime_ns, stat.st_size))
        except OSError:
            result.append(None)
    return tuple(result)


def skill_names(game_dir: Path | None) -> dict[str, str]:
    """Nome do ícone (sem extensão, minúsculas) -> nome da skill ("Lampejo Real - Silêncio +2")."""
    if game_dir is None:
        return {}
    spells = game_dir / "data" / "db" / "C_Spell.ini"
    texts = game_dir / text_data.TRANSLATE_DIR / "T_Spell.ini"
    signature = _signature(spells, texts)
    key = os.path.normcase(os.path.abspath(game_dir))
    cached = _names_cache.get(key)
    if cached is not None and cached[0] == signature:
        return cached[1]
    result: dict[str, str] = {}
    try:
        table = spells.read_bytes().decode("cp950", "replace")
        translated = text_data.TextFile.load(texts).by_id if texts.is_file() else {}
    except (OSError, ValueError):
        _names_cache[key] = (signature, result)
        return result
    found: dict[str, list[str]] = {}
    for record in text_data.parse_records(table):
        if not record.fields:
            continue
        icon = record.fields[0].strip().lower()
        entry = translated.get(record.record_id)
        if not icon or entry is None or not entry.fields:
            continue
        name = _LEVEL.sub("", str(entry.fields[0])).strip()
        if name and name not in found.setdefault(icon, []):
            found[icon].append(name)
    for icon, names in found.items():
        result[icon] = names[0] if len(names) == 1 else f"{names[0]} +{len(names) - 1}"
    _names_cache[key] = (signature, result)
    return result


def skill_name(names: dict[str, str], file_name: str) -> str | None:
    return names.get(Path(file_name).stem.lower())


def official_icon(game_dir: Path | None, name: str, projects_root: Path | None = None) -> Path | None:
    """O ícone oficial `name`: da pasta UI do jogo se ainda for o oficial, senão do cache."""
    if game_dir is None or "/" in name or "\\" in name or name in ("", ".", ".."):
        return None
    official = gamedata.official_ui_files(game_dir)
    key = f"{ICON_FOLDER}/{name}".lower()
    entry = official.get(key)
    if entry is None:
        return None
    from .catalog_icons import game_icon_folder

    installed = game_icon_folder(game_dir) / name
    if gamedata.is_official(installed, key, official):
        return installed
    from . import game_updates, project

    cache = (projects_root or project.PROJECTS_ROOT) / game_updates.CACHE_FOLDER
    for extension in ("bin", "xml"):
        candidate = cache / f"{entry[1]}.{extension}"
        try:
            if candidate.stat().st_size == entry[0] and gamedata.file_crc(candidate) == entry[1]:
                return candidate
        except OSError:
            continue
    return None


def pin_official(game_dir: Path, names: list[str], projects_root: Path | None = None) -> None:
    """Guarda no cache `.official-ui` os ícones oficiais que um pacote vai cobrir (para o "antes")."""
    from . import game_updates, project
    from .catalog_icons import game_icon_folder

    official = gamedata.official_ui_files(game_dir)
    folder = game_icon_folder(game_dir)
    root = projects_root or project.PROJECTS_ROOT
    for name in names:
        key = f"{ICON_FOLDER}/{name}".lower()
        entry = official.get(key)
        path = folder / name
        if entry is None or not gamedata.is_official(path, key, official):
            continue
        try:
            game_updates.cache_ui_file(path, entry, root)
        except (OSError, ValueError):
            continue


def icon_data_url(path: Path | None) -> str | None:
    """PNG (data URL) do ícone DDS, no tamanho dele. None se não der para ler."""
    if path is None:
        return None
    try:
        from PIL import Image

        if os.stat(path).st_size > MAX_PNG_SOURCE:
            return None
        with Image.open(path) as image:
            if image.width > 128 or image.height > 128:
                return None
            picture = image.convert("RGBA")
        buffer = io.BytesIO()
        picture.save(buffer, "PNG")
    except Exception:  # noqa: BLE001 - DDS que o Pillow não lê: sem miniatura
        return None
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


__all__ = ["icon_data_url", "official_icon", "pin_official", "skill_name", "skill_names"]
