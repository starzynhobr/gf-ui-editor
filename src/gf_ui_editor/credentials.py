"""Token da sessão do catálogo no cofre de credenciais do Windows (Credential Manager).

Sem dependência nova: `CredWriteW`/`CredReadW`/`CredDeleteW` do advapi32 por ctypes (o
`keyring` faz o mesmo e teria de entrar no PyInstaller). O cofre é por usuário do Windows,
protegido pelo DPAPI; nada vai para arquivo de texto. Fora do Windows (ou se o cofre
falhar), a sessão fica só na memória e acaba ao fechar o editor.
"""

from __future__ import annotations

import os

TARGET = "STZ-GF-UI/catalog"
_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2
_ERROR_NOT_FOUND = 1168
MAX_TOKEN = 2048


class MemoryTokenStore:
    def __init__(self, token: str | None = None):
        self._token = token

    def get(self) -> str | None:
        return self._token

    def set(self, token: str) -> None:
        self._token = token

    def clear(self) -> None:
        self._token = None


class WindowsTokenStore:
    """Uma credencial genérica `TARGET`, só deste usuário do Windows."""

    def __init__(self, target: str = TARGET):
        import ctypes
        from ctypes import wintypes

        self.target = target
        self._ctypes = ctypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

        class CREDENTIAL(ctypes.Structure):
            _fields_ = [
                ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR), ("LastWritten", FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
            ]

        self._CREDENTIAL = CREDENTIAL
        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        self._write = advapi.CredWriteW
        self._write.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
        self._write.restype = wintypes.BOOL
        self._read = advapi.CredReadW
        self._read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
        self._read.restype = wintypes.BOOL
        self._delete = advapi.CredDeleteW
        self._delete.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._delete.restype = wintypes.BOOL
        self._free = advapi.CredFree
        self._free.argtypes = [ctypes.c_void_p]

    def get(self) -> str | None:
        ctypes = self._ctypes
        pointer = ctypes.POINTER(self._CREDENTIAL)()
        if not self._read(self.target, _CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
            return None
        try:
            credential = pointer.contents
            data = ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize)
            return data.decode("utf-8") or None
        except UnicodeDecodeError:
            return None
        finally:
            self._free(pointer)

    def set(self, token: str) -> None:
        ctypes = self._ctypes
        data = token.encode("utf-8")
        if not data or len(data) > MAX_TOKEN:
            raise ValueError("Token inválido.")
        blob = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        credential = self._CREDENTIAL()
        credential.Type = _CRED_TYPE_GENERIC
        credential.TargetName = self.target
        credential.UserName = "catalog"
        credential.CredentialBlobSize = len(data)
        credential.CredentialBlob = ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte))
        credential.Persist = _CRED_PERSIST_LOCAL_MACHINE
        if not self._write(ctypes.byref(credential), 0):
            raise OSError(ctypes.get_last_error(), "CredWriteW falhou")

    def clear(self) -> None:
        if not self._delete(self.target, _CRED_TYPE_GENERIC, 0):
            error = self._ctypes.get_last_error()
            if error != _ERROR_NOT_FOUND:
                raise OSError(error, "CredDeleteW falhou")


class _FallbackStore(MemoryTokenStore):
    """Cofre do Windows quando dá; se ele falhar, só memória (nunca arquivo)."""

    def __init__(self, inner: WindowsTokenStore | None):
        super().__init__()
        self._inner = inner

    def get(self) -> str | None:
        if self._inner is not None:
            try:
                return self._inner.get()
            except OSError:
                self._inner = None
        return super().get()

    def set(self, token: str) -> None:
        if self._inner is not None:
            try:
                self._inner.set(token)
                return
            except OSError:
                self._inner = None
        super().set(token)

    def clear(self) -> None:
        super().clear()
        if self._inner is not None:
            try:
                self._inner.clear()
            except OSError:
                pass


_default: _FallbackStore | None = None


def default_store() -> _FallbackStore:
    global _default
    if _default is None:
        inner = None
        if os.name == "nt":
            try:
                inner = WindowsTokenStore()
            except (OSError, AttributeError):
                inner = None
        _default = _FallbackStore(inner)
    return _default
