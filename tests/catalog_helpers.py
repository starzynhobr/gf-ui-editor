"""Jogo falso e pacotes para os testes do catálogo."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import zipfile
import zlib

HARNESS = Path(__file__).resolve().parent.parent / "harness"
if str(HARNESS) not in sys.path:
    sys.path.insert(0, str(HARNESS))

from catalog_fake import make_dds  # noqa: E402


def xml(left: int = 10, texture: str = "Main.dds") -> bytes:
    return (
        f'<Root_Node><BaseWndProperty WindowID="1" WindowLeft="{left}" WindowTop="20" WindowHeight="100" WindowWidth="80">'
        f'<BackGroundMap BGmap="{texture}"><NorUV NorUVLeft="1" NorUVTop="2" NorUVWidth="8" NorUVHeight="9"/>'
        f'</BackGroundMap></BaseWndProperty></Root_Node>'
    ).encode("big5")


OFFICIAL = {
    "Window.xml": xml(10),
    "Other.xml": xml(30),
    "Bank.xml": xml(50),
    "Main.dds": make_dds(8, 8),
    "itemicon/Sword.dds": make_dds(4, 4),
}
T_ITEM = b"15270|Armadura|Desc|\r\n15271|Elmo|Outra|\r\n"


def write_list(game: Path, files: dict[str, bytes]) -> None:
    rows = [f"UI\\{name.replace('/', chr(92))}|{len(data)}|{zlib.crc32(data):08X}|0|0|" for name, data in files.items()]
    (game / "GameDataFileList.txt").write_text("\n".join(rows), encoding="ascii")


def make_game(root: Path, *, language: str = "pt") -> Path:
    game = root / "game"
    for name, data in OFFICIAL.items():
        path = game / "UI" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (game / "Launcher.ini").write_text(f"[Config]\nUI=padrao\nLanguage={language}\n", encoding="ascii")
    write_list(game, OFFICIAL)
    translate = game / "data" / "Translate"
    translate.mkdir(parents=True)
    (translate / "T_Item.ini").write_bytes(T_ITEM)
    (game / "GameDataFileListT.txt").write_text("data\\Translate\\T_Item.ini|1|0|0|0|", encoding="ascii")
    return game


def manifest(files: dict[str, bytes], **overrides) -> dict:
    return {
        "format": 1, "name": "Pacote Teste", "type": "partial", "version": "1.0.0",
        "summary": "", "description": "", "language": None, "based_on": None, "allows_derivatives": True,
        "game": {"ui_list_crc": None, "texts_list_crc": None}, "editor_version": "0.0.0",
        "files": [{"path": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)} for name, data in files.items()],
        **overrides,
    }


def package_bytes(files: dict[str, bytes], *, manifest_data: dict | None = None, raw_entries: list | None = None, **overrides) -> bytes:
    """Zip do pacote. `raw_entries`: [(ZipInfo, bytes)] extras, escritos como vierem."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest_data or manifest(files, **overrides), ensure_ascii=False))
        for name, data in files.items():
            archive.writestr(name, data)
        for info, data in raw_entries or []:
            archive.writestr(info, data)
    return buffer.getvalue()


def write_package(path: Path, files: dict[str, bytes], **kwargs) -> Path:
    path.write_bytes(package_bytes(files, **kwargs))
    return path


def kit(language: str = "pt", fields=("Armadura de Guerra", "Nova descrição")) -> bytes:
    data = {"language": language, "files": {"T_Item.ini": {"15270": {"fields": list(fields), "original": ["Armadura", "Desc"]}}}}
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def dds_header(width: int, height: int, *, fourcc: bytes = b"", bits: int = 32) -> bytes:
    flags = 0x4 if fourcc else 0x41
    return struct.pack(
        "<4s7I44x2I4s5I5I", b"DDS ", 124, 0x100F, height, width, 0, 0, 0,
        32, flags, fourcc or b"\0\0\0\0", bits, 0xFF0000, 0xFF00, 0xFF, 0xFF000000, 0x1000, 0, 0, 0, 0,
    )
