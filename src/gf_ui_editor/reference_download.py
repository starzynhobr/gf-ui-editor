"""Busca as UIs de referência no site do jogo, de onde o próprio launcher as baixa.

Antes, a pessoa precisava aplicar a UI Padrão (e a UI Violet) no launcher uma vez para o editor
guardar uma cópia. Aqui o editor pega os mesmos pacotes públicos:

- `UIs/ui-default.zip`: a UI Padrão. Só entra o que confere com o CRC da lista do launcher.
- `launcher_files/full/UI/<arquivo>.zip`: um arquivo oficial, para o que falta ou mudou numa atualização.
- `UIs/ui-violet.zip`: a base das UIs da comunidade e do estúdio de temas.

Nada é gravado na pasta do jogo. Sem internet, continua valendo a cópia pelo launcher.
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from . import __version__, family_base, game_updates, gamedata, project as project_module, theme_engine

SITE = "https://gfviolet.com.br"
STATE = "downloads.json"
TIMEOUT_SECONDS = 20
CHECK_EVERY = 24 * 60 * 60
_MAX_PACKAGE = 80 * 1024 * 1024
_MAX_FILE = 40 * 1024 * 1024
_MAX_TOTAL = 700 * 1024 * 1024
_SINGLE_LIMIT = 60  # faltando mais que isso, o pacote inteiro sai mais barato
_MIN_XMLS = 200
_lock = threading.Lock()


class DownloadError(Exception):
    """Não deu para baixar; a mensagem interna não vai para a tela."""


class NotOnSite(DownloadError):
    """O site respondeu que não tem o arquivo."""


def _get(url: str, limit: int, etag: str = "") -> tuple[bytes, str] | None:
    """Conteúdo e ETag, ou None se não mudou desde `etag`."""
    headers = {"User-Agent": f"gf-ui-editor/{__version__}"}
    if etag:
        headers["If-None-Match"] = etag
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - endereço fixo em https
            if not response.geturl().startswith(f"{SITE}/"):
                raise DownloadError("redirecionado para outro site")
            data = response.read(limit + 1)
            if len(data) > limit:
                raise DownloadError("arquivo grande demais")
            return data, response.headers.get("ETag", "")
    except urllib.error.HTTPError as error:
        if error.code == 304:
            return None
        raise (NotOnSite if error.code == 404 else DownloadError)(f"HTTP {error.code}") from error
    except OSError as error:
        raise DownloadError(str(error)) from error


def _members(data: bytes, wanted: tuple[str, ...]) -> dict[str, tuple[zipfile.ZipFile, zipfile.ZipInfo]]:
    """Arquivos da raiz da UI (`ui-violet/Bank.xml` -> `Bank.xml`); subpastas de ícone e mapa ficam fora."""
    try:
        package = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise DownloadError("pacote inválido") from error
    found, total = {}, 0
    for info in package.infolist():
        parts = info.filename.replace("\\", "/").split("/")
        name = parts[-1]
        if info.is_dir() or len(parts) > 2 or not name.lower().endswith(wanted) or Path(name).name != name or ":" in name:
            continue
        total += info.file_size
        if info.file_size > _MAX_FILE or total > _MAX_TOTAL:
            raise DownloadError("pacote grande demais")
        found[name] = package, info
    return found


def _state_path() -> Path:
    return project_module.PROJECTS_ROOT / family_base.BASE_FOLDER / STATE


def _state() -> dict:
    try:
        data = json.loads(_state_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(**values: object) -> None:
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**_state(), **values}), encoding="utf-8")


def _missing_official(game_dir: Path) -> list[game_updates.OfficialEntry]:
    return [entry for entry in game_updates.official_entries(game_dir).values() if game_updates.official_xml(game_dir, entry) is None]


def fetch_official(game_dir: Path) -> bool:
    """Completa a cópia da UI Padrão desta versão do jogo. True se guardou algum arquivo."""
    # A lista do launcher cita arquivos antigos que o site não tem: perguntar uma vez basta.
    absent = {str(crc) for crc in _state().get("absent") or []}
    missing = [entry for entry in _missing_official(game_dir) if entry.crc not in absent]
    if not missing:
        return False
    stored = False
    if len(missing) > _SINGLE_LIMIT:
        package = _get(f"{SITE}/UIs/ui-default.zip", _MAX_PACKAGE)
        official = gamedata.official_ui_files(game_dir)
        for name, (archive, info) in (_members(package[0], (".xml", ".dds")) if package else {}).items():
            entry = official.get(name.lower())
            if entry is None or info.file_size != entry[0] or f"{info.CRC:08X}" != entry[1].upper().zfill(8):
                continue  # o pacote é de outra versão do jogo
            stored |= _store(archive.read(info), entry)
        missing = [entry for entry in _missing_official(game_dir) if entry.crc not in absent]
        if len(missing) > _SINGLE_LIMIT:
            return stored
    failures, known = 0, set(absent)
    for entry in missing:
        address = urllib.parse.quote(f"UI/{entry.relative}.zip")
        try:
            answer = _get(f"{SITE}/assets/downloads/launcher_files/full/{address}", _MAX_FILE)
            archive = zipfile.ZipFile(io.BytesIO(answer[0] if answer else b""))
            info = next((item for item in archive.infolist() if item.file_size == entry.size), None)
            if info is not None and f"{info.CRC:08X}" == entry.crc.upper().zfill(8):
                stored |= _store(archive.read(info), (entry.size, entry.crc))
        except NotOnSite:
            absent.add(entry.crc)
        except (DownloadError, zipfile.BadZipFile):
            failures += 1
            if failures >= 3:  # site fora do ar: não insiste em cada arquivo
                break
    if absent != known:
        _save_state(absent=sorted(absent))
    return stored


def _store(data: bytes, entry: tuple[int, str]) -> bool:
    with tempfile.TemporaryDirectory() as folder:
        staged = Path(folder) / "oficial"
        staged.write_bytes(data)
        try:
            game_updates.cache_ui_file(staged, entry, project_module.PROJECTS_ROOT)
        except (OSError, ValueError):
            return False
    return True


def fetch_violet(*, force: bool = False) -> bool:
    """Guarda ou atualiza a UI Violet. True se a cópia mudou."""
    state, ready = _state(), theme_engine.modern_base_ready() and theme_engine._dir_has_xmls(theme_engine.modern_base_dir())
    if ready and not force and time.time() - float(state.get("violet_checked") or 0) < CHECK_EVERY:
        return False
    answer = _get(f"{SITE}/UIs/ui-violet.zip", _MAX_PACKAGE, str(state.get("violet_etag") or "") if ready else "")
    if answer is None:
        _save_state(violet_checked=time.time())
        return False
    base = theme_engine.modern_base_dir()
    base.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=".ui-violet-", dir=base.parent))
    try:
        members = _members(answer[0], (".xml", ".dds"))
        for name, (archive, info) in members.items():
            (staged / name).write_bytes(archive.read(info))
        if sum(name.lower().endswith(".xml") for name in members) < _MIN_XMLS or not theme_engine.is_violet_art(staged):
            raise DownloadError("o pacote não parece ser a UI Violet")
        _publish_xmls(staged)
        old = staged.with_name(staged.name + "-antiga")
        if base.exists():
            os.replace(base, old)
        try:
            os.replace(staged, base)
        except OSError:
            if old.exists():
                os.replace(old, base)
            raise
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(staged, ignore_errors=True)
    _save_state(violet_etag=answer[1], violet_checked=time.time())
    return True


def _publish_xmls(source: Path) -> None:
    """Os XMLs também valem como base de comparação; a data só muda quando o conteúdo muda."""
    target = project_module.PROJECTS_ROOT / family_base.BASE_FOLDER / "violet"
    target.mkdir(parents=True, exist_ok=True)
    changed = False
    for path in source.glob("*.xml"):
        data, copy = path.read_bytes(), target / path.name
        if not copy.is_file() or copy.read_bytes() != data:
            copy.write_bytes(data)
            changed = True
    if changed or not (target / ".captured").is_file():
        (target / ".captured").write_text("violet", encoding="ascii")


def busy() -> bool:
    return _lock.locked()


def needed(game_dir: Path) -> bool:
    """Falta alguma referência para trabalhar (sem contar a conferência diária)."""
    has_list = bool(game_updates.official_entries(game_dir))
    return (has_list and not game_updates.reference_ready(game_dir)) or not theme_engine.modern_base_ready()


def ensure(game_dir: Path | None, *, wait: bool = False) -> bool:
    """Deixa as duas referências em dia. True se algo mudou; DownloadError se nada pôde ser baixado.

    Com um download em andamento, volta na hora; `wait` espera por ele (no máximo dois minutos).
    """
    if not (_lock.acquire(timeout=120) if wait else _lock.acquire(blocking=False)):
        return False
    try:
        if wait and game_dir is not None and not needed(game_dir):
            return False  # o que estava em andamento já resolveu
        changed, error = False, None
        for fetch in ((lambda: fetch_official(game_dir)) if game_dir is not None else None, fetch_violet):
            try:
                changed |= bool(fetch and fetch())
            except (DownloadError, OSError) as problem:
                error = problem
        if error is not None and not changed:
            raise error if isinstance(error, DownloadError) else DownloadError(str(error))
        return changed
    finally:
        _lock.release()
