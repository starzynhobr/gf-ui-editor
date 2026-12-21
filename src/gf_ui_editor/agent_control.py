"""Controle do editor aberto por agentes de código (MCP), sem Qt.

O editor (processo da janela) serve um canal local; o processo MCP (``gf_ui_editor.mcp``,
iniciado pelo agente) repassa cada ferramenta por ele. Assim as edições entram na mesma
sessão da tela (``TextsSession.edits``) em vez de o agente gravar o ``project.db`` por baixo:
a sessão regrava a lista inteira de edições e apagaria o que não está na memória dela.

Canal: um named pipe do Windows (``multiprocessing.connection``, da stdlib), que não ocupa
porta TCP nenhuma, com nome aleatório por execução. Fora do Windows, um socket Unix na
pasta temporária. Nunca há socket de rede.

Segurança:
- a conexão é autenticada pelo HMAC do ``multiprocessing`` com um token aleatório de 32
  bytes (desafio nos dois sentidos, ``hmac.compare_digest``), e cada pedido também leva o
  token, conferido em tempo constante;
- o token fica só no arquivo de descoberta, na pasta local do usuário;
- só JSON passa pelo canal (``send_bytes``/``recv_bytes``; nunca pickle);
- uma conexão = um pedido.

Arquivo de descoberta (``agent-control.json``): endereço, token, PID e versão do editor.
Gravado de forma atômica ao ligar, apagado ao desligar. Se o PID não existe mais, o
editor caiu e o arquivo é tratado como ausente.
"""

from __future__ import annotations

from collections.abc import Callable
import getpass
import hashlib
import hmac
import json
import os
from multiprocessing.connection import Client, Listener, answer_challenge, deliver_challenge
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from typing import Any

APP_ID = "stz-gf-ui-editor-agent"
DISCOVERY_NAME = "agent-control.json"
MESSAGE_LIMIT = 32 * 1024 * 1024  # um lote de centenas de textos cabe folgado
REPLY_TIMEOUT = 300.0  # segundos esperando a resposta do editor


class ControlError(RuntimeError):
    """Erro para o agente ler: ``code`` estável, mensagem em português."""

    def __init__(self, message: str, code: str = "error") -> None:
        super().__init__(message)
        self.code = code


class EditorUnavailable(ControlError):
    pass


# ---- descoberta ------------------------------------------------------------------------------
def discovery_dir() -> Path:
    """Pasta local do usuário (não vai para a nuvem nem para outro usuário)."""
    override = os.environ.get("GF_UI_AGENT_DIR")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "stz-gf-ui-editor"
    return Path.home() / ".stz-gf-ui-editor"


def discovery_path() -> Path:
    return discovery_dir() / DISCOVERY_NAME


def _user_tag() -> str:
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 - sem nome de usuário, o sufixo aleatório já separa
        user = "user"
    return hashlib.sha256(f"{APP_ID}:{user}".encode()).hexdigest()[:12]


def new_address() -> str:
    """Endereço novo a cada execução: ninguém consegue ocupar o nome antes do editor."""
    suffix = secrets.token_hex(6)
    if sys.platform == "win32":
        return rf"\\.\pipe\{APP_ID}-{_user_tag()}-{suffix}"
    return str(Path(tempfile.gettempdir()) / f"{APP_ID}-{_user_tag()}-{suffix}.sock")


def _family(address: str) -> str:
    return "AF_PIPE" if address.startswith("\\\\.\\pipe\\") else "AF_UNIX"


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5  # acesso negado: existe, mas é de outro usuário
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)  # fora do Windows o sinal 0 só confere se o processo existe
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def write_discovery(info: dict, path: Path | None = None) -> Path:
    """Grava de forma atômica (arquivo temporário + os.replace): quem lê nunca vê pela metade."""
    path = path or discovery_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(info), encoding="utf-8")
    os.replace(temporary, path)
    return path


def read_discovery(path: Path | None = None) -> dict | None:
    """O editor ligado agora, ou None (sem arquivo, arquivo ruim ou processo que já fechou)."""
    path = path or discovery_path()
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict) or not all(isinstance(info.get(key), str) for key in ("address", "token")):
        return None
    pid = info.get("pid")
    if not isinstance(pid, int) or not pid_alive(pid):
        return None
    return info


def remove_discovery(pid: int, path: Path | None = None) -> None:
    """Apaga só se o arquivo ainda for deste processo (outro editor pode ter assumido)."""
    path = path or discovery_path()
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(info, dict) and info.get("pid") == pid:
        path.unlink(missing_ok=True)


# ---- servidor (no editor) ---------------------------------------------------------------------
Handler = Callable[[str, dict], Any]


class ControlServer:
    """Escuta o canal numa thread; cada pedido roda na sua thread e chama ``handler``."""

    def __init__(self, handler: Handler, version: str, *, discovery: Path | None = None) -> None:
        self._handler = handler
        self.address = new_address()
        self._token = secrets.token_bytes(32)
        self._discovery = discovery or discovery_path()
        # Sem authkey no Listener: o aperto de mão HMAC roda na thread de cada conexão
        # (_answer), para um cliente parado no meio dele não travar o accept() nem o close().
        self._listener = Listener(self.address, family=_family(self.address))
        self._closed = False
        self._thread = threading.Thread(target=self._serve, name="gf-ui-agent-control", daemon=True)
        self._thread.start()
        write_discovery(
            {"address": self.address, "token": self._token.hex(), "pid": os.getpid(), "version": version},
            self._discovery,
        )

    @property
    def running(self) -> bool:
        return not self._closed

    def _serve(self) -> None:
        while not self._closed:
            try:
                connection = self._listener.accept()
            except Exception:  # noqa: BLE001 - canal fechado ou conexão que caiu
                if self._closed:
                    return
                continue
            if self._closed:
                connection.close()
                return
            threading.Thread(target=self._answer, args=(connection,), name="gf-ui-agent-request", daemon=True).start()

    def _answer(self, connection: Any) -> None:
        with connection:
            try:
                # Desafio HMAC nos dois sentidos com o token (como o Listener com authkey faz).
                deliver_challenge(connection, self._token)
                answer_challenge(connection, self._token)
            except Exception:  # noqa: BLE001 - sem o token (AuthenticationError) ou desistiu
                return
            try:
                if not connection.poll(10.0):
                    return  # conectou e não mandou nada
                request = json.loads(connection.recv_bytes(MESSAGE_LIMIT).decode("utf-8"))
            except Exception:  # noqa: BLE001 - pedido ruim: só fecha
                return
            reply = self._reply(request)
            try:
                connection.send_bytes(json.dumps(reply).encode("utf-8"))
            except Exception:  # noqa: BLE001 - o agente desistiu de esperar
                pass

    def _reply(self, request: Any) -> dict:
        if not isinstance(request, dict):
            return {"error": {"code": "bad_request", "message": "Pedido inválido."}}
        token = request.get("token")
        if not isinstance(token, str) or not hmac.compare_digest(token.encode(), self._token.hex().encode()):
            return {"error": {"code": "unauthorized", "message": "Token inválido."}}
        method, params = request.get("method"), request.get("params") or {}
        if not isinstance(method, str) or not isinstance(params, dict):
            return {"error": {"code": "bad_request", "message": "Pedido inválido."}}
        try:
            return {"result": self._handler(method, params)}
        except ControlError as exc:
            return {"error": {"code": exc.code, "message": str(exc)}}
        except Exception as exc:  # noqa: BLE001 - o agente recebe a mensagem em vez de o canal cair
            return {"error": {"code": "failed", "message": f"{type(exc).__name__}: {exc}"}}

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        remove_discovery(os.getpid(), self._discovery)
        # O accept() espera numa instância do pipe que o close() do Listener não fecha:
        # uma conexão de mentira o acorda (como em single_instance).
        def wake() -> None:
            try:
                Client(self.address, family=_family(self.address)).close()
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=wake, name="gf-ui-agent-wake", daemon=True).start()
        self._thread.join(2.0)
        try:
            self._listener.close()
        except OSError:
            pass
        if _family(self.address) == "AF_UNIX":
            Path(self.address).unlink(missing_ok=True)


# ---- cliente (no processo MCP) ----------------------------------------------------------------
NOT_RUNNING = (
    "O STZ GF UI Editor não está aberto com o controle por agentes ligado. Abra o editor "
    "(interface nova), abra o projeto e ligue Configurações → Editor → Controle por agentes de código."
)


def call(method: str, params: dict | None = None, *, info: dict | None = None, timeout: float = REPLY_TIMEOUT) -> Any:
    """Chama ``method`` no editor aberto. ``EditorUnavailable`` sem editor; ``ControlError`` se falhou."""
    info = info if info is not None else read_discovery()
    if info is None:
        raise EditorUnavailable(NOT_RUNNING, "editor_closed")
    address, token = info["address"], info["token"]
    request = json.dumps({"token": token, "method": method, "params": params or {}})
    try:
        with Client(address, family=_family(address), authkey=bytes.fromhex(token)) as connection:
            connection.send_bytes(request.encode("utf-8"))
            if not connection.poll(timeout):
                raise ControlError("O editor não respondeu a tempo.", "timeout")
            reply = json.loads(connection.recv_bytes(MESSAGE_LIMIT).decode("utf-8"))
    except ControlError:
        raise
    except (OSError, EOFError) as exc:
        raise EditorUnavailable(f"{NOT_RUNNING} ({exc})", "editor_closed") from exc
    except Exception as exc:  # noqa: BLE001 - AuthenticationError: o arquivo é de outra execução
        raise EditorUnavailable(f"{NOT_RUNNING} ({type(exc).__name__})", "editor_closed") from exc
    if not isinstance(reply, dict):
        raise ControlError("Resposta inválida do editor.", "bad_reply")
    if "error" in reply:
        error = reply["error"] or {}
        raise ControlError(str(error.get("message", "Falhou.")), str(error.get("code", "error")))
    return reply.get("result")


__all__ = [
    "ControlError", "ControlServer", "EditorUnavailable", "call", "discovery_path", "pid_alive",
    "read_discovery", "remove_discovery", "write_discovery",
]
