"""Atualização automática pela release mais recente do GitHub.

O instalador (Inno Setup) é baixado, conferido pelo SHA-256 que o GitHub
publica para cada arquivo da release e executado em modo silencioso; ele
fecha o editor se ainda estiver aberto e o reabre ao terminar.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
import email.message
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from . import __version__
from .release_notes import ReleaseNotes, parse as parse_release_notes

REPOSITORY = "starzynhobr/gf-ui-editor"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
# Lista com as pre-releases (betas): `releases/latest` nunca as devolve.
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
# Sem login, a API do GitHub aceita 60 consultas por hora por IP (compartilhado em
# redes/lan houses). O download direto da release não tem esse limite.
LATEST_NOTES_DOWNLOAD = f"https://github.com/{REPOSITORY}/releases/latest/download/release-notes.json"
# Lista pública das releases, betas inclusive, também sem o limite da API.
RELEASES_FEED = f"https://github.com/{REPOSITORY}/releases.atom"
TIMEOUT_SECONDS = 15
NOTES_ASSET = "release-notes.json"
NOTES_SIZE_LIMIT = 2_000_000  # até a 0.9.9-beta.1 eram 200 mil: ver packaging/release_notes_asset.py


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    notes: str
    page_url: str
    asset_name: str
    asset_url: str
    sha256: str | None
    notes_url: str | None = None
    structured_notes: ReleaseNotes | None = None


_VERSION_RE = re.compile(r"(\d+(?:\.\d+){0,3})(?:[-.]?(alpha|beta|rc)\.?(\d*))?", re.IGNORECASE)
_STAGES = {"alpha": 0, "beta": 1, "rc": 2}
_FINAL = 3


def parse_version(text: str) -> tuple[int, ...]:
    """Chave de comparação: 0.6.0-beta.1 < 0.6.0-beta.2 < 0.6.0-rc.1 < 0.6.0 < 0.6.1.

    Os números são completados até quatro partes (0.6 == 0.6.0) e seguidos pelo estágio:
    uma pre-release vem antes da versão final com os mesmos números.
    """
    match = _VERSION_RE.search(text)
    if match is None:
        return (0, 0, 0, 0, _FINAL, 0)
    numbers = [int(part) for part in match.group(1).split(".")]
    numbers += [0] * (4 - len(numbers))
    stage = match.group(2)
    if stage is None:
        return (*numbers, _FINAL, 0)
    return (*numbers, _STAGES[stage.lower()], int(match.group(3) or 0))


def is_prerelease(version: str) -> bool:
    return parse_version(version)[4] != _FINAL


def is_newer(candidate: str, current: str = __version__) -> bool:
    return parse_version(candidate) > parse_version(current)


CHECK_INTERVAL = 24 * 3600  # verificação automática: no máximo uma por dia (segundos)


def due_for_check(last: float, now: float) -> bool:
    """Já passou um dia desde a última verificação automática?"""
    return not now - last < CHECK_INTERVAL


def beta_default(version: str = __version__) -> bool:
    """Uma versão beta instalada (ex.: baixada à mão) já fica no canal beta."""
    return is_prerelease(version)


def should_offer(version: str, skipped: str, manual: bool) -> bool:
    """Mostrar a atualização encontrada? A pulada pelo usuário só reaparece na verificação manual."""
    return manual or skipped != version


def is_installed_build() -> bool:
    """Só o executável instalado se atualiza; rodando pelo código, apenas avisa."""
    return bool(getattr(sys, "frozen", False))


def _request(url: str):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": f"gf-ui-editor/{__version__}", "Accept": "application/vnd.github+json"},
    )
    try:
        return urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS)  # noqa: S310 - URL fixa em https
    except urllib.error.HTTPError:
        raise
    except urllib.error.URLError as error:
        # O Python só conhece os certificados que o Windows já guardou, e um vencido ali derruba a
        # conexão; o curl do sistema também confere o certificado, mas como o navegador.
        curl = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"
        if not isinstance(error.reason, ssl.SSLError) or not curl.is_file():
            raise
        try:
            return _CurlResponse(curl, url)
        except urllib.error.HTTPError:
            raise
        except OSError as second:
            raise urllib.error.URLError(f"{error.reason} / {getattr(second, 'reason', second)}") from error


class _CurlResponse:
    """Resposta lida do curl do Windows, com o que o atualizador usa da do urllib."""

    def __init__(self, curl: Path, url: str) -> None:
        self._folder = tempfile.TemporaryDirectory(prefix="gf-ui-editor-curl-", ignore_cleanup_errors=True)
        dump = Path(self._folder.name) / "headers"
        self._process = None
        try:
            self._process = subprocess.Popen(  # noqa: S603 - programa do Windows e URL fixa em https
                [
                    str(curl), "--disable", "--fail", "--silent", "--show-error", "--location", "--max-redirs", "5",
                    "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", str(TIMEOUT_SECONDS),
                    "--speed-limit", "1", "--speed-time", str(TIMEOUT_SECONDS),
                    "--user-agent", f"gf-ui-editor/{__version__}", "--header", "Accept: application/vnd.github+json",
                    "--dump-header", str(dump), url,
                ],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._start = self._process.stdout.read(1)  # só depois do primeiro byte os cabeçalhos estão completos
            text = dump.read_text("latin-1") if dump.is_file() else ""
            # Cada redirecionamento deixa o próprio bloco; vale o último.
            lines = re.split(r"\r?\n\r?\n", text.strip())[-1].splitlines()
            self.headers = email.message.Message()
            for line in lines[1:]:
                name, _, value = line.partition(":")
                self.headers[name.strip()] = value.strip()
            status = re.match(r"HTTP/\S+ (\d+)", lines[0]) if lines else None
            if status is not None and int(status[1]) >= 400:
                raise urllib.error.HTTPError(url, int(status[1]), "curl", self.headers, None)
            if not self._start:
                self._finish()
        except BaseException:
            self.close()
            raise

    def _finish(self) -> None:
        """No fim da leitura: um download cortado não pode passar por completo."""
        problem = self._process.stderr.read().decode("utf-8", "replace").strip()
        if self._process.wait() != 0:
            raise urllib.error.URLError(problem or f"curl {self._process.returncode}")

    def read(self, size: int = -1) -> bytes:
        if size == 0:
            return b""
        start, self._start = self._start, b""
        data = start + self._process.stdout.read(size - len(start) if size > 0 else -1)
        if size < 0 or len(data) < size:
            self._finish()
        return data

    def close(self) -> None:
        if self._process is not None:
            if self._process.poll() is None:
                self._process.kill()
            self._process.wait()
            self._process.stdout.close()
            self._process.stderr.close()
        self._folder.cleanup()

    def __enter__(self) -> _CurlResponse:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


def release_from_json(data: dict) -> UpdateInfo | None:
    version = str(data.get("tag_name", "")).lstrip("vV")
    if not version:
        return None
    assets = {asset.get("name", ""): asset for asset in data.get("assets", [])}
    asset = assets.get(f"GF-UI-Editor-Setup-{version}.exe") or assets.get("GF-UI-Editor-Setup.exe")
    if asset is None:
        return None
    digest = str(asset.get("digest") or "")
    return UpdateInfo(
        version=version,
        notes=str(data.get("body") or ""),
        page_url=str(data.get("html_url") or f"https://github.com/{REPOSITORY}/releases/latest"),
        asset_name=str(asset["name"]),
        asset_url=str(asset["browser_download_url"]),
        sha256=digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None,
        notes_url=(assets.get(NOTES_ASSET) or {}).get("browser_download_url"),
    )


def fetch_structured_notes(info: UpdateInfo) -> ReleaseNotes | None:
    """Notas traduzidas anexadas à release; None se não houver ou vierem inválidas."""
    url = info.notes_url
    if not url or not url.startswith(f"https://github.com/{REPOSITORY}/releases/download/"):
        return None
    try:
        with _request(url) as response:
            payload = response.read(NOTES_SIZE_LIMIT + 1)
    except OSError:
        return None
    if len(payload) > NOTES_SIZE_LIMIT:
        return None
    return parse_release_notes(payload)


def _newest_release(releases: list) -> dict | None:
    """Release publicada com instalador e a maior versão, betas inclusive."""
    candidates = [
        data for data in releases
        if isinstance(data, dict) and not data.get("draft") and release_from_json(data) is not None
    ]
    return max(candidates, key=lambda data: parse_version(str(data.get("tag_name", ""))), default=None)


def check_for_update(current: str = __version__, include_prereleases: bool = False) -> UpdateInfo | None:
    """Release mais nova que `current`, ou None. Levanta UpdateError se falhar.

    Com `include_prereleases` (opção "Receber versões beta"), considera também as betas;
    sem ela, só a última estável. Quem está numa beta recebe a estável correspondente,
    que é mais nova que qualquer beta com os mesmos números.
    """
    try:
        with _request(RELEASES_API if include_prereleases else LATEST_RELEASE_API) as response:
            data = json.load(response)
        if include_prereleases:
            data = _newest_release(data if isinstance(data, list) else [])
            if data is None:
                return None
    except urllib.error.HTTPError as exc:
        if exc.code not in (403, 429):
            raise UpdateError(str(exc)) from exc
        return _check_without_api(current, include_prereleases)
    except (OSError, ValueError) as exc:
        raise UpdateError(str(exc)) from exc
    info = release_from_json(data)
    if info is None or not is_newer(info.version, current):
        return None
    return replace(info, structured_notes=fetch_structured_notes(info))


def _newest_beta_without_api(current: str) -> UpdateInfo | None:
    """A maior versão da lista pública, se for uma beta mais nova que `current` e já tiver as notas anexadas."""
    try:
        with _request(RELEASES_FEED) as response:
            feed = response.read(NOTES_SIZE_LIMIT).decode("utf-8", "replace")
    except OSError:
        return None
    versions = re.findall(r"<id>tag:github\.com,2008:Repository/\d+/v(\d+(?:\.\d+){1,3}(?:-[0-9A-Za-z.]+)?)</id>", feed)
    version = max(versions, key=parse_version, default="")
    if "-" not in version or not is_newer(version, current):
        return None  # a mais nova é estável: o caminho de sempre cuida
    info = _info_without_api(version, None)
    notes = fetch_structured_notes(info)
    # As notas sobem junto com o instalador: sem elas, a release ainda está sendo montada.
    return replace(info, structured_notes=notes) if notes is not None else None


def _info_without_api(version: str, notes: ReleaseNotes | None) -> UpdateInfo:
    base = f"https://github.com/{REPOSITORY}/releases/download/v{version}"
    return UpdateInfo(
        version=version,
        notes="",
        page_url=f"https://github.com/{REPOSITORY}/releases/tag/v{version}",
        asset_name=f"GF-UI-Editor-Setup-{version}.exe",
        asset_url=f"{base}/GF-UI-Editor-Setup-{version}.exe",
        # Sem a API não há o digest do GitHub; o download continua só por HTTPS do próprio GitHub.
        sha256=None,
        notes_url=f"{base}/{NOTES_ASSET}",
        structured_notes=notes,
    )


def _check_without_api(current: str, include_prereleases: bool = False) -> UpdateInfo | None:
    """Plano B quando a API recusa: lê a versão do release-notes.json da última release."""
    if include_prereleases and (beta := _newest_beta_without_api(current)) is not None:
        return beta
    try:
        with _request(LATEST_NOTES_DOWNLOAD) as response:
            payload = response.read(NOTES_SIZE_LIMIT + 1)
        version = str(json.loads(payload).get("version", "")).lstrip("vV")
    except (OSError, ValueError, AttributeError) as exc:
        raise UpdateError(str(exc)) from exc
    if not re.fullmatch(r"\d+(\.\d+){1,3}", version) or not is_newer(version, current):
        return None
    return _info_without_api(version, parse_release_notes(payload))


def download_installer(
    info: UpdateInfo,
    destination_dir: Path | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> Path:
    if not info.asset_url.startswith(f"https://github.com/{REPOSITORY}/releases/download/"):
        raise UpdateError(f"Endereço de download inesperado: {info.asset_url}")
    folder = destination_dir or Path(tempfile.mkdtemp(prefix="gf-ui-editor-update-"))
    target = folder / info.asset_name
    digest = hashlib.sha256()
    try:
        with _request(info.asset_url) as response, open(target, "wb") as output:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while chunk := response.read(256 * 1024):
                output.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
    except OSError as exc:
        raise UpdateError(str(exc)) from exc
    if info.sha256 is not None and digest.hexdigest() != info.sha256:
        target.unlink(missing_ok=True)
        raise UpdateError("O arquivo baixado não confere com o SHA-256 publicado na release.")
    return target


def launch_installer(installer: Path) -> None:
    """Instala sem perguntas; o Inno fecha o editor se preciso e o reabre no fim."""
    subprocess.Popen(  # noqa: S603 - instalador baixado e conferido acima
        [str(installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
        close_fds=True,
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
