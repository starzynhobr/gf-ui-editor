"""Gera o release-notes.json que vai anexado à release: compacto e só com as versões recentes.

Até a 0.9.9-beta.1 o editor lê no máximo 200 mil bytes desse anexo; acima disso a verificação de
atualizações falha em todo PC. Uso: python packaging/release_notes_asset.py <destino> [origem]
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

LIMIT = 180_000
SOURCE = Path(__file__).resolve().parent.parent / "src" / "gf_ui_editor" / "assets" / "release-notes.json"


def compact(data: dict) -> bytes:
    """Tira as versões mais antigas até caber."""
    history = list(data.get("history") or [])
    while True:
        raw = json.dumps({**data, "history": history}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) <= LIMIT or not history:
            return raw
        history.pop()


if __name__ == "__main__":
    origin = Path(sys.argv[2]) if len(sys.argv) > 2 else SOURCE
    result = compact(json.loads(origin.read_text(encoding="utf-8")))
    Path(sys.argv[1]).write_bytes(result)
    print(f"{sys.argv[1]}: {len(result)} bytes")
