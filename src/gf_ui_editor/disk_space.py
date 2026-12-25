"""Projetos ocupando menos disco, com a compressão transparente do Windows (NTFS).

A UI é quase toda textura sem compressão, que o jogo exige assim: ~150 MB por projeto. Com o atributo
"compactado" na pasta, o Windows guarda os mesmos arquivos em ~30 MB; qualquer programa lê e grava como
sempre, e o que é copiado para o jogo sai normal. Fora do NTFS nada acontece.
"""

from __future__ import annotations

from collections.abc import Callable
import os
from pathlib import Path
import stat
import subprocess
import sys

FOLDERS = ("ui", ".history", "_theme_backup", "extras")  # .versions já é .zip e o banco fica fora
_COMPRESSED = getattr(stat, "FILE_ATTRIBUTE_COMPRESSED", 0x800)
_NO_WINDOW = 0x08000000
_TIMEOUT = 300


def is_compressed(path: Path) -> bool:
    try:
        return bool(getattr(os.stat(path), "st_file_attributes", 0) & _COMPRESSED)
    except OSError:
        return False


def _compact(folder: Path, *options: str) -> bool:
    try:
        done = subprocess.run(  # noqa: S603 - programa do Windows, sempre em System32
            [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "compact.exe"), "/c", *options],
            cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=_NO_WINDOW, timeout=_TIMEOUT, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def mark_folder(folder: Path) -> bool:
    """Pasta nova: o que for gravado nela já nasce compactado."""
    return sys.platform == "win32" and folder.is_dir() and (is_compressed(folder) or _compact(folder, "/q", "."))


def compress_project(root: Path) -> bool:
    """Compacta o que o projeto já tem. Só na primeira vez: depois a pasta fica marcada. True se mexeu."""
    if sys.platform != "win32":
        return False
    changed = False
    for name in FOLDERS:
        folder = root / name
        if folder.is_dir() and not is_compressed(folder):
            # Os arquivos primeiro e a pasta por último: interrompido no meio, continua da próxima vez.
            changed |= _compact(folder, "/s", "/a", "/i", "/q", "*") and _compact(folder, "/q", ".")
    return changed


def size_on_disk() -> Callable[[str, os.stat_result], int]:
    """Função que diz quanto um arquivo ocupa; o compactado ocupa menos que o tamanho dele."""
    if sys.platform != "win32":
        return lambda _path, info: info.st_size
    import ctypes
    from ctypes import wintypes

    ask = ctypes.WinDLL("kernel32", use_last_error=True).GetCompressedFileSizeW
    ask.argtypes, ask.restype = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD

    def measure(path: str, info: os.stat_result) -> int:
        if not info.st_file_attributes & _COMPRESSED:
            return info.st_size
        high = wintypes.DWORD()
        ctypes.set_last_error(0)
        low = ask(path, ctypes.byref(high))
        if low == 0xFFFFFFFF and ctypes.get_last_error():
            return info.st_size
        return (high.value << 32) + low

    return measure


__all__ = ["compress_project", "is_compressed", "mark_folder", "size_on_disk"]
