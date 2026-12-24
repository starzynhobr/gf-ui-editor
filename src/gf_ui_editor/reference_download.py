"""UIs de referência do editor: uma cópia embutida e as atualizações do site do jogo.

A cópia embutida (`assets/ui-violet.zip` e `assets/ui-default.zip`, feitas por
`scripts/pack_references.py`) é a que foi testada com o conserto: ele funciona sem internet e não
depende de a UI Violet continuar igual no site. O download só atualiza, e uma UI Violet nova só
substitui a guardada se a planta dela continuar compatível com a embutida.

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
import subprocess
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
_seed_lock = threading.Lock()
_problem = ""
BUNDLED = Path(__file__).with_name("assets")
MIN_SAME_CROPS = 0.9  # abaixo disso a UI Violet do site virou outra UI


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
        # O Python só aceita certificados que o Windows já tem guardados; o curl do sistema busca os
        # que faltam e usa o proxy da máquina, como o navegador.
        data = _get_with_curl(url, limit)
        if data is None:
            raise DownloadError(str(getattr(error, "reason", None) or error)) from error
        return data, ""


def _get_with_curl(url: str, limit: int) -> bytes | None:
    curl = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"
    if not curl.is_file():
        return None
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "download"
        command = [
            str(curl), "--disable", "--fail", "--silent", "--proto", "=https", "--max-redirs", "0",
            "--connect-timeout", str(TIMEOUT_SECONDS), "--max-time", "90", "--max-filesize", str(limit),
            "--user-agent", f"gf-ui-editor/{__version__}", "--output", str(target), url,
        ]
        try:
            done = subprocess.run(  # noqa: S603 - programa do Windows e endereço fixo em https
                command, capture_output=True, timeout=100, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if done.returncode != 0 or target.stat().st_size > limit:
                return None
            return target.read_bytes()
        except (OSError, subprocess.SubprocessError):
            return None


def problem() -> str:
    """Motivo técnico da última falha, para a pessoa poder mandar; "" se a última deu certo."""
    return _problem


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
        stored |= _store_official(_members(package[0], (".xml", ".dds")) if package else {}, game_dir)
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


def seed(game_dir: Path | None) -> bool:
    """Completa as referências com a cópia embutida, sem internet. True se guardou algo."""
    with _seed_lock:
        stored = False
        try:
            if not (theme_engine.modern_base_ready() and theme_engine._dir_has_xmls(theme_engine.modern_base_dir())):
                _install_violet(_members((BUNDLED / "ui-violet.zip").read_bytes(), (".xml", ".dds")))
                stored = True
            if game_dir is not None and game_updates.official_entries(game_dir) and not game_updates.reference_ready(game_dir):
                stored |= _store_official(_members((BUNDLED / "ui-default.zip").read_bytes(), (".xml",)), game_dir)
        except (OSError, DownloadError):
            pass  # sem a cópia embutida ou sem espaço: ainda resta o download
        return stored


def _store_official(members: dict[str, tuple[zipfile.ZipFile, zipfile.ZipInfo]], game_dir: Path) -> bool:
    """Guarda só o que confere com a lista do launcher deste jogo."""
    stored, official = False, gamedata.official_ui_files(game_dir)
    for name, (archive, info) in members.items():
        entry = official.get(name.lower())
        if entry is None or info.file_size != entry[0] or f"{info.CRC:08X}" != entry[1].upper().zfill(8):
            continue  # de outra versão do jogo
        stored |= _store(archive.read(info), entry)
    return stored


def _same_plan(members: dict[str, tuple[zipfile.ZipFile, zipfile.ZipInfo]]) -> bool:
    """A UI Violet do site ainda recorta as texturas como a embutida, que é a testada."""
    try:
        known = _members((BUNDLED / "ui-violet.zip").read_bytes(), (".xml",))
    except (OSError, DownloadError):
        return True
    same = total = 0
    for name, (archive, info) in known.items():
        other = members.get(name)
        texts = [source.read(item).decode("cp950", "replace") for source, item in ((archive, info), other)] if other else None
        mine = family_base.texture_rects(texts[0] if texts else archive.read(info).decode("cp950", "replace"))
        theirs = family_base.texture_rects(texts[1]) if texts else {}
        total += len(mine)
        same += sum(theirs.get(key) == value for key, value in mine.items())
    return not total or same / total >= MIN_SAME_CROPS


def _install_violet(members: dict[str, tuple[zipfile.ZipFile, zipfile.ZipInfo]]) -> None:
    """Troca a UI Violet guardada por esta, depois de conferir que é mesmo ela."""
    base = theme_engine.modern_base_dir()
    base.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=".ui-violet-", dir=base.parent))
    try:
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


def fetch_violet(*, force: bool = False) -> bool:
    """Guarda ou atualiza a UI Violet. True se a cópia mudou."""
    state, ready = _state(), theme_engine.modern_base_ready() and theme_engine._dir_has_xmls(theme_engine.modern_base_dir())
    if ready and not force and time.time() - float(state.get("violet_checked") or 0) < CHECK_EVERY:
        return False
    answer = _get(f"{SITE}/UIs/ui-violet.zip", _MAX_PACKAGE, str(state.get("violet_etag") or "") if ready else "")
    if answer is None:
        _save_state(violet_checked=time.time())
        return False
    members = _members(answer[0], (".xml", ".dds"))
    if not _same_plan(members):
        # O site mudou a UI de um jeito que o conserto não conhece: fica a guardada, e só pergunta de novo se mudar.
        _save_state(violet_etag=answer[1], violet_checked=time.time())
        return False
    _install_violet(members)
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
    global _problem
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
        _problem = f"{type(error).__name__}: {error}"[:300] if error is not None else ""
        if error is not None and not changed:
            raise error if isinstance(error, DownloadError) else DownloadError(str(error))
        return changed
    finally:
        _lock.release()
