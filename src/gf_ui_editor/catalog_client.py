"""Cliente da API do catálogo (vault/catalogo-api.md), sem Qt e só com `urllib`.

- Base `https://catalog.stzlabs.com`, trocada por `GF_UI_CATALOG_URL` (testes, `wrangler dev`).
  Só HTTPS; `http://` só para `127.0.0.1`/`localhost` (modo dev).
- Toda requisição leva `X-Install-Id` (uuid4 das preferências) e `User-Agent: STZ-GF-UI/<versão>`.
- O token da sessão fica no cofre do Windows (`credentials`), nunca em arquivo.
- O download segue o 302 **à mão**: o link do arquivo (R2) recebe só um GET sem os nossos
  cabeçalhos (nem token, nem ID da instalação). O tamanho é limitado e o sha256 é
  conferido por quem chama, com o hash do índice.
- Respostas são dados de terceiros: o front mostra tudo como texto puro.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import json
import os
from pathlib import Path
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import uuid

from . import __version__

DEFAULT_BASE = "https://catalog.stzlabs.com"
ENV_BASE = "GF_UI_CATALOG_URL"
USER_AGENT = f"STZ-GF-UI/{__version__}"
TIMEOUT = 20
MAX_JSON = 4 * 1024 * 1024
MAX_PACKAGE = 50 * 1024 * 1024  # limite do contrato
DEV_HOSTS = ("127.0.0.1", "localhost")
SORTS = ("recent", "trending", "downloads", "likes")
REPORT_CATEGORIES = ("inappropriate", "mine", "scam", "other")
MOD_PACKAGE_ACTIONS = ("hide", "unhide", "remove")
MOD_BADGES = ("official", "approved", "tested")
RARITIES = ("rare", "epic", "legendary")


class CatalogError(Exception):
    """Erro da API ou da rede. `code`: o do servidor, ou "offline", "bad_response", "too_large"…"""

    def __init__(self, code: str, message: str = "", status: int = 0):
        super().__init__(message or code)
        self.code = code
        self.message = message
        self.status = status


def check_base(url: str) -> str:
    """Base válida (sem barra no fim). HTTPS, ou HTTP só no próprio PC."""
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme == "https" and parsed.hostname:
        pass
    elif parsed.scheme == "http" and parsed.hostname in DEV_HOSTS:
        pass
    else:
        raise CatalogError("bad_base", f"Endereço do catálogo inválido: {url}")
    if parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise CatalogError("bad_base", f"Endereço do catálogo inválido: {url}")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


def base_url() -> str:
    return check_base(os.environ.get(ENV_BASE) or DEFAULT_BASE)


def ensure_install_id(prefs: Any) -> str:
    """uuid4 desta instalação, criado uma vez e guardado nas preferências."""
    value = getattr(prefs, "catalog_install_id", "") or ""
    try:
        if uuid.UUID(value).version == 4:
            return value
    except ValueError:
        pass
    value = str(uuid.uuid4())
    prefs.catalog_install_id = value
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return None  # o 302 volta como HTTPError e é tratado à mão


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes


Transport = Callable[[urllib.request.Request, float], Response]


def _urllib_transport(request: urllib.request.Request, timeout: float) -> Response:
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as reply:
            return Response(reply.status, {k.lower(): v for k, v in reply.headers.items()}, reply.read(MAX_PACKAGE + 1))
    except urllib.error.HTTPError as exc:
        body = exc.read(MAX_JSON + 1) if exc.fp is not None else b""
        return Response(exc.code, {k.lower(): v for k, v in (exc.headers or {}).items()}, body)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise CatalogError("offline", str(exc)) from exc


class CatalogClient:
    def __init__(
        self,
        install_id: str,
        *,
        base: str | None = None,
        tokens: Any = None,
        transport: Transport | None = None,
        timeout: float = TIMEOUT,
    ):
        from . import credentials

        self.base = check_base(base) if base else base_url()
        self.install_id = install_id
        if tokens is None:
            # O cofre do Windows é só do catálogo oficial: um servidor de teste (GF_UI_CATALOG_URL) não
            # pode receber a sessão da pessoa nem gravar a dele por cima.
            tokens = credentials.default_store() if self.base == DEFAULT_BASE else credentials.MemoryTokenStore()
        self.tokens = tokens
        self._transport = transport or _urllib_transport
        self.timeout = timeout
        parsed = urllib.parse.urlsplit(self.base)
        self._origin = (parsed.scheme, parsed.netloc.lower())

    # ---- infraestrutura ------------------------------------------------------------
    def _headers(self, auth: bool) -> dict[str, str]:
        headers = {"User-Agent": USER_AGENT, "X-Install-Id": self.install_id, "Accept": "application/json"}
        # O servidor não entrega a um editor antigo o pacote que ele recusaria.
        headers["X-Package-Features"] = "extras, folder, screens, large, components"
        if auth:
            token = self.tokens.get()
            if not token:
                raise CatalogError("login_required", "Entre com o Discord.")
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _url(self, path: str, query: dict[str, Any] | None = None) -> str:
        clean = {key: value for key, value in (query or {}).items() if value not in (None, "")}
        suffix = f"?{urllib.parse.urlencode(clean)}" if clean else ""
        return f"{self.base}{path}{suffix}"

    def _send(self, method: str, url: str, headers: dict[str, str], data: bytes | None = None) -> Response:
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        return self._transport(request, self.timeout)

    def request(self, method: str, path: str, *, body: Any = None, query: dict | None = None, auth: bool = False) -> Any:
        headers = self._headers(auth)
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        response = self._send(method, self._url(path, query), headers, data)
        payload = self._json(response)
        if response.status >= 400:
            error = payload.get("error") if isinstance(payload, dict) else None
            code = error.get("code") if isinstance(error, dict) and isinstance(error.get("code"), str) else f"http_{response.status}"
            message = error.get("message") if isinstance(error, dict) and isinstance(error.get("message"), str) else ""
            if response.status == 401 and auth:
                self.tokens.clear()  # sessão vencida ou revogada: entrar de novo
            raise CatalogError(code, message, response.status)
        return payload

    @staticmethod
    def _json(response: Response) -> Any:
        if len(response.body) > MAX_JSON:
            raise CatalogError("too_large", "Resposta grande demais.", response.status)
        if not response.body:
            return {}
        try:
            return json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise CatalogError("bad_response", str(exc), response.status) from exc

    def is_catalog_file(self, url: object) -> bool:
        """Imagem que o front pode carregar: só da base do catálogo, em /v1/files/."""
        if not isinstance(url, str):
            return False
        parsed = urllib.parse.urlsplit(url)
        return (parsed.scheme, parsed.netloc.lower()) == self._origin and parsed.path.startswith("/v1/files/") and ".." not in parsed.path

    def catalog_file(self, url: str) -> bytes:
        """Uma imagem pública do catálogo (capa), sem o token da pessoa."""
        if not self.is_catalog_file(url):
            raise CatalogError("bad_response", "imagem fora do catálogo")
        response = self._send("GET", url, self._headers(False))
        if response.status != 200:
            raise CatalogError(f"http_{response.status}", "", response.status)
        return response.body

    # ---- públicas ------------------------------------------------------------------
    def health(self) -> dict:
        return self.request("GET", "/v1/health")

    def list_packages(
        self, *, type: str | None = None, q: str | None = None, lang: str | None = None,
        sort: str = "recent", cursor: str | None = None, component: str | None = None,
    ) -> dict:
        if sort not in SORTS:
            raise ValueError(f"Ordem inválida: {sort}")
        payload = self.request("GET", "/v1/packages", query={"type": type, "q": q, "lang": lang, "sort": sort, "cursor": cursor, "component": component})
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise CatalogError("bad_response", "lista")
        return payload

    def package(self, package_id: str) -> dict:
        payload = self.request("GET", f"/v1/packages/{_segment(package_id)}", auth=bool(self.tokens.get()))
        if not isinstance(payload, dict) or not isinstance(payload.get("download"), dict):
            raise CatalogError("bad_response", "detalhe")
        return payload

    def record_use(self, package_id: str) -> None:
        """Conta quem usou uma peça como um download (a prévia não conta)."""
        self.request("POST", f"/v1/packages/{_segment(package_id)}/use", body={})

    def download(
        self, package_id: str, destination: Path, *, max_size: int = MAX_PACKAGE,
        progress: Callable[[int, int], None] | None = None, preview: bool = False,
    ) -> Path:
        """Baixa o pacote aprovado para `destination`. Quem chama confere o sha256 do índice."""
        # preview: só ver o conteúdo (ícones novos no detalhe) sem contar download nem liberar curtida.
        path = f"/v1/packages/{_segment(package_id)}/download" + ("?preview=1" if preview else "")
        response = self._send("GET", self._url(path), self._headers(False))
        hops = 0
        while response.status in (301, 302, 303, 307, 308):
            hops += 1
            location = response.headers.get("location", "")
            target = urllib.parse.urljoin(self.base + "/", location)
            parsed = urllib.parse.urlsplit(target)
            same = (parsed.scheme, parsed.netloc.lower()) == self._origin
            if hops > 3 or not (parsed.scheme == "https" or same):
                raise CatalogError("bad_redirect", target[:200])
            # Fora da base, sem os nossos cabeçalhos: o R2 não precisa saber quem baixou.
            headers = self._headers(False) if same else {"User-Agent": USER_AGENT}
            response = self._send("GET", target, headers)
        if response.status >= 400:
            self._json(response)
            raise CatalogError(f"http_{response.status}", "", response.status)
        if len(response.body) > max_size:
            raise CatalogError("too_large", "Pacote maior que o limite.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(response.body)
        if progress is not None:
            progress(len(response.body), len(response.body))
        return destination

    def updates(self, installed: list[dict]) -> dict:
        body = {"installed": [{"id": item["id"], "version": item["version"]} for item in installed]}
        payload = self.request("POST", "/v1/updates", body=body)
        if not isinstance(payload, dict):
            raise CatalogError("bad_response", "updates")
        return {"updates": list(payload.get("updates") or []), "removed": list(payload.get("removed") or [])}

    # ---- login (device code, sem porta local) --------------------------------------
    def auth_start(self) -> dict:
        payload = self.request("POST", "/v1/auth/start")
        login_url = payload.get("login_url") if isinstance(payload, dict) else None
        if not isinstance(login_url, str) or not login_url.startswith(self.base + "/"):
            raise CatalogError("bad_response", "login_url fora do catálogo")
        return payload

    def auth_poll(self, device_code: str) -> dict:
        payload = self.request("POST", "/v1/auth/poll", body={"device_code": device_code})
        if isinstance(payload, dict) and payload.get("status") == "ok":
            token = payload.get("token")
            if not isinstance(token, str) or not token:
                raise CatalogError("bad_response", "token")
            self.tokens.set(token)
            payload = {key: value for key, value in payload.items() if key != "token"}  # o token não sai daqui
        return payload

    def login(
        self, open_browser: Callable[[str], object], *, sleep: Callable[[float], None] = time.sleep,
        cancelled: Callable[[], bool] = lambda: False, started: Callable[[dict], None] | None = None,
    ) -> dict:
        """Fluxo completo: abre o navegador do sistema e espera o Discord. Devolve o resultado do poll."""
        start = self.auth_start()
        if started is not None:
            started(start)
        open_browser(start["login_url"])
        interval = max(1.0, float(start.get("interval") or 2))
        deadline = time.monotonic() + float(start.get("expires_in") or 600)
        while time.monotonic() < deadline:
            if cancelled():
                return {"status": "cancelled"}
            sleep(interval)
            result = self.auth_poll(start["device_code"])
            if result.get("status") != "pending":
                return result
        return {"status": "expired"}

    def logged_in(self) -> bool:
        return bool(self.tokens.get())

    def me(self) -> dict:
        return self.request("GET", "/v1/me", auth=True)

    def logout(self) -> None:
        try:
            if self.tokens.get():
                self.request("POST", "/v1/auth/logout", auth=True)
        except CatalogError:
            pass  # sem internet: o token sai do PC mesmo assim
        finally:
            self.tokens.clear()

    # ---- com login -------------------------------------------------------------------
    def like(self, package_id: str, liked: bool = True) -> dict:
        return self.request("POST" if liked else "DELETE", f"/v1/packages/{_segment(package_id)}/like", auth=True)

    def report(self, package_id: str, category: str, text: str) -> dict:
        if category not in REPORT_CATEGORIES:
            raise ValueError(f"Categoria inválida: {category}")
        return self.request("POST", f"/v1/packages/{_segment(package_id)}/report", body={"category": category, "text": text[:2000]}, auth=True)

    def my_packages(self) -> dict:
        return self.request("GET", "/v1/me/packages", auth=True)

    def submit(self, manifest: dict, package_id: str | None, extra: dict | None = None) -> dict:
        body = {**manifest, "package_id": package_id, **(extra or {})}
        payload = self.request("POST", "/v1/submissions", body=body, auth=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("uploads"), dict):
            raise CatalogError("bad_response", "submissions")
        return payload

    def upload(self, slot: dict, data: bytes, content_type: str) -> None:
        """PUT direto no link temporário do R2 (sem token nem ID da instalação)."""
        url = slot.get("url") if isinstance(slot, dict) else None
        parsed = urllib.parse.urlsplit(url or "")
        same = (parsed.scheme, parsed.netloc.lower()) == self._origin
        if not (parsed.scheme == "https" or same):
            raise CatalogError("bad_upload_url", str(url)[:200])
        headers = {"User-Agent": USER_AGENT, "Content-Type": content_type}
        for key, value in (slot.get("headers") or {}).items():
            if isinstance(key, str) and isinstance(value, str) and key.lower() not in ("authorization", "x-install-id", "host"):
                headers[key] = value
        response = self._send("PUT", url, headers, data)
        if response.status >= 400:
            raise CatalogError("upload_failed", f"HTTP {response.status}", response.status)

    def complete(self, submission_id: str) -> dict:
        return self.request("POST", f"/v1/submissions/{_segment(submission_id)}/complete", auth=True)

    # ---- moderação -----------------------------------------------------------------
    def mod_queue(self) -> dict:
        payload = self.request("GET", "/v1/mod/queue", auth=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise CatalogError("bad_response", "mod_queue")
        return payload

    def mod_submission(self, version_id: str) -> dict:
        payload = self.request("GET", f"/v1/mod/submissions/{_segment(version_id)}", auth=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("links"), dict):
            raise CatalogError("bad_response", "mod_submission")
        return payload

    def mod_download(self, signed_url: str, destination: Path, *, max_size: int = MAX_PACKAGE) -> Path:
        """Baixa o pacote em revisão pelo link assinado do Worker (sem token nem X-Install-Id)."""
        if not isinstance(signed_url, str):
            raise CatalogError("bad_download_url", "")
        parsed = urllib.parse.urlsplit(signed_url)
        if (
            (parsed.scheme, parsed.netloc.lower()) != self._origin
            or not parsed.path.startswith("/v1/mod/submissions/")
            or ".." in parsed.path
        ):
            raise CatalogError("bad_download_url", signed_url[:200])
        response = self._send("GET", signed_url, {"User-Agent": USER_AGENT})
        if response.status >= 400:
            payload = self._json(response)
            error = payload.get("error") if isinstance(payload, dict) else None
            code = error.get("code") if isinstance(error, dict) and isinstance(error.get("code"), str) else f"http_{response.status}"
            message = error.get("message") if isinstance(error, dict) and isinstance(error.get("message"), str) else ""
            raise CatalogError(code, message, response.status)
        if len(response.body) > max_size:
            raise CatalogError("too_large", "Pacote maior que o limite.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(response.body)
        return destination

    def mod_approve(self, version_id: str, badges: list[str]) -> dict:
        clean = [badge for badge in badges if isinstance(badge, str) and badge in MOD_BADGES]
        return self.request("POST", f"/v1/mod/submissions/{_segment(version_id)}/approve", body={"badges": clean}, auth=True)

    def mod_reject(self, version_id: str, reason: str) -> dict:
        return self.request("POST", f"/v1/mod/submissions/{_segment(version_id)}/reject", body={"reason": str(reason or "").strip()[:1000]}, auth=True)

    def mod_package_status(self, package_id: str, action: str) -> dict:
        if action not in MOD_PACKAGE_ACTIONS:
            raise ValueError(f"Ação inválida: {action}")
        return self.request("POST", f"/v1/mod/packages/{_segment(package_id)}/{action}", auth=True)

    def mod_rarity(self, package_id: str, rarity: str | None) -> dict:
        if rarity is not None and rarity not in RARITIES:
            raise ValueError(f"Raridade inválida: {rarity}")
        return self.request("POST", f"/v1/mod/packages/{_segment(package_id)}/rarity", body={"rarity": rarity}, auth=True)

    def mod_reports(self) -> dict:
        payload = self.request("GET", "/v1/mod/reports", auth=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise CatalogError("bad_response", "mod_reports")
        return payload

    def mod_ban(self, user_id: str) -> dict:
        return self.request("POST", f"/v1/mod/users/{_segment(user_id)}/ban", auth=True)


def _segment(value: str) -> str:
    """Um pedaço da rota: o id vem do servidor e não pode virar outro caminho."""
    if not isinstance(value, str) or not value or len(value) > 80 or not all(c.isalnum() or c in "_-" for c in value):
        raise CatalogError("bad_id", str(value)[:80])
    return value


__all__ = [
    "CatalogClient", "CatalogError", "DEFAULT_BASE", "ENV_BASE", "MOD_BADGES", "MOD_PACKAGE_ACTIONS",
    "REPORT_CATEGORIES", "Response", "SORTS", "USER_AGENT", "base_url", "check_base", "ensure_install_id",
]
