"""Painel "Suas UIs publicadas" guardado no PC: a última lista do catálogo e as capas já reduzidas.

Fica em `.catalog-cache` na pasta de projetos. A lista pertence a uma sessão (`owner`, um resumo do
login, nunca o próprio token): outra conta não vê a lista desta. O endereço da capa muda a cada
versão publicada, então uma miniatura guardada nunca fica velha. Apagar a pasta só faz baixar de novo.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
from pathlib import Path
import shutil

from PIL import Image, ImageOps

FOLDER = ".catalog-cache"
THUMB_SIZE = (204, 123)  # 68x41 na tela, nítido até 300% de escala
MAX_COVER = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000


def owner(token: str | None) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()[:16]


class PublishedCache:
    def __init__(self, projects_root: Path):
        self.folder = projects_root / FOLDER
        self.index = self.folder / "published.json"

    def load(self, who: str) -> tuple[float, list[dict]] | None:
        try:
            data = json.loads(self.index.read_text(encoding="utf-8"))
            if data["owner"] != who or not all(isinstance(item["id"], str) for item in data["items"]):
                return None
            return float(data["at"]), data["items"]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def save(self, who: str, at: float, items: list[dict]) -> None:
        """Guarda a lista e tira as miniaturas que ninguém mais usa. Sem disco, só não guarda."""
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary = self.index.with_suffix(".tmp")
            temporary.write_text(json.dumps({"owner": who, "at": at, "items": items}, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self.index)
            used = {self._thumb(item["cover_url"]).name for item in items if item.get("cover_url")}
            for path in self.folder.glob("*.webp"):
                if path.name not in used:
                    path.unlink(missing_ok=True)
        except OSError:
            pass

    def clear(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def _thumb(self, url: str) -> Path:
        return self.folder / f"{hashlib.sha256(url.encode('utf-8')).hexdigest()[:24]}.webp"

    def has_thumb(self, url: str) -> bool:
        return self._thumb(url).is_file()

    def add_thumb(self, url: str, data: bytes) -> None:
        """Reduz a capa baixada. Imagem inválida ou grande demais: fica sem miniatura."""
        if len(data) > MAX_COVER:
            return
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.width * image.height > MAX_PIXELS:
                    return
                small = ImageOps.fit(image.convert("RGB"), THUMB_SIZE, Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            small.save(buffer, "WEBP", quality=86)
            self.folder.mkdir(parents=True, exist_ok=True)
            self._thumb(url).write_bytes(buffer.getvalue())
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            pass

    def thumb(self, url: str | None) -> str | None:
        if not url:
            return None
        try:
            return "data:image/webp;base64," + base64.b64encode(self._thumb(url).read_bytes()).decode("ascii")
        except OSError:
            return None
