"""Enviar UI ao catálogo, sem Qt: pacote, capa, capturas e upload pelos links temporários.

- A capa vem do editor (canvas 1280×768 da UI montada sobre o fundo do jogo, ou o exemplo
  de tooltip num kit de textos) e chega aqui como PNG. Aqui ela é conferida e regravada.
- Capturas do autor: no máximo 4, reduzidas para caber em 1280×768 e **regravadas**
  (WebP, ou JPEG se o WebP não couber), o que tira EXIF e qualquer dado escondido.
- O pacote é gerado por `catalog_package.export_package` e validado de novo antes de subir.
- `POST /v1/submissions` leva o manifesto + `package_id` + `upload` (tamanho e sha256 do
  zip, da capa e de cada captura) para o servidor conferir no `complete` sem abrir o zip.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import hashlib
import io
from pathlib import Path
import tempfile

from . import catalog_package
from .catalog_client import CatalogClient
from .project import Project

COVER_SIZE = (1280, 768)
MAX_IMAGE = 1024 * 1024  # capa e capturas ≤ 1 MB (contrato)
MAX_SCREENSHOTS = 4
MAX_SOURCE_PIXELS = 40_000_000  # imagem de origem: além disso, recusa (bomba de descompressão)
THUMB = (320, 192)


class SubmitError(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass
class EncodedImage:
    data: bytes
    content_type: str
    size: tuple[int, int]

    def describe(self) -> dict:
        return {"size": len(self.data), "sha256": hashlib.sha256(self.data).hexdigest(), "type": self.content_type}


def _open(data: bytes):
    from PIL import Image as PILImage

    PILImage.MAX_IMAGE_PIXELS = MAX_SOURCE_PIXELS
    try:
        image = PILImage.open(io.BytesIO(data))
        if image.width * image.height > MAX_SOURCE_PIXELS:
            raise SubmitError("image_too_large")
        image.load()
    except (OSError, ValueError, PILImage.DecompressionBombError) as exc:
        raise SubmitError("bad_image", str(exc)) from exc
    return image


def encode(image, limit: int = MAX_IMAGE) -> EncodedImage:
    """Regrava como WebP (ou JPEG) até caber em `limit`: só pixels, sem metadados."""
    from PIL import Image as PILImage

    rgb = image.convert("RGB")
    clean = PILImage.new("RGB", rgb.size)
    clean.paste(rgb)  # cópia só dos pixels: nada de EXIF, ICC, comentários ou trechos extras
    for fmt, content_type in (("WEBP", "image/webp"), ("JPEG", "image/jpeg")):
        for quality in (88, 80, 70, 60, 50):
            buffer = io.BytesIO()
            try:
                clean.save(buffer, fmt, quality=quality)
            except (OSError, KeyError):
                break  # formato indisponível nesta build do Pillow
            if buffer.tell() <= limit:
                return EncodedImage(buffer.getvalue(), content_type, clean.size)
    raise SubmitError("image_too_large")


def cover_from_png(data: bytes) -> EncodedImage:
    """Capa gerada pelo editor: exatamente 1280×768."""
    image = _open(data)
    if image.size != COVER_SIZE:
        raise SubmitError("bad_cover", f"{image.width}x{image.height}")
    return encode(image)


def screenshot_from_file(path: Path) -> EncodedImage:
    """Captura do autor reduzida para caber em 1280×768 e regravada."""
    from PIL import Image as PILImage

    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SubmitError("bad_image", str(exc)) from exc
    if len(data) > 30 * 1024 * 1024:
        raise SubmitError("image_too_large")
    image = _open(data)
    image.thumbnail(COVER_SIZE, PILImage.Resampling.LANCZOS)
    return encode(image)


def thumbnail_data_url(image: EncodedImage) -> str:
    """Miniatura pequena (JPEG) para a lista do formulário."""
    import base64
    from PIL import Image as PILImage

    picture = _open(image.data)
    picture.thumbnail(THUMB, PILImage.Resampling.LANCZOS)
    buffer = io.BytesIO()
    picture.convert("RGB").save(buffer, "JPEG", quality=75)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


@dataclass
class Prepared:
    """Pacote pronto para enviar (pasta temporária guardada até o envio ou a próxima preparação)."""

    folder: Path
    export: catalog_package.ExportResult
    data: bytes = field(repr=False, default=b"")

    def describe(self) -> dict:
        return {"size": len(self.data), "sha256": hashlib.sha256(self.data).hexdigest()}


def prepare(project: Project, meta: dict, progress=None) -> Prepared:
    """Gera o pacote do projeto e o valida como se fosse instalar (o que sobe é o que instala)."""
    folder = Path(tempfile.mkdtemp(prefix="gf-ui-catalog-"))
    target = folder / f"{catalog_package.folder_name(str(meta.get('name') or 'pacote'))}.zip"
    export = catalog_package.export_package(project, target, meta, progress=progress)
    data = target.read_bytes()
    if len(data) > 50 * 1024 * 1024:
        raise SubmitError("package_too_large")
    catalog_package.validate_package(target, folder / "check")
    return Prepared(folder, export, data)


def submit(
    client: CatalogClient,
    prepared: Prepared,
    cover: EncodedImage,
    screenshots: list[EncodedImage],
    *,
    package_id: str | None = None,
    terms_accepted: bool,
    variant_of: str | None = None,
    step: Callable[[str, int, int], None] | None = None,
) -> dict:
    """Cria o envio, sobe pacote, capa e capturas nos links e confirma. Devolve {"submission_id", "status"}."""
    if not terms_accepted:
        raise SubmitError("terms")
    if len(screenshots) > MAX_SCREENSHOTS:
        raise SubmitError("too_many_screenshots")
    upload = {
        "package": prepared.describe(),
        "cover": cover.describe(),
        "screenshots": [shot.describe() for shot in screenshots],
    }
    total = 2 + len(screenshots) + 1
    report = step or (lambda *_: None)
    report("create", 0, total)
    extra = {"upload": upload, "terms_accepted": True}
    if variant_of and not package_id:  # variante de idioma de outro pacote meu (só ao criar)
        extra["variant_of"] = variant_of
    created = client.submit(prepared.export.manifest, package_id, extra)
    slots = created["uploads"]
    report("package", 1, total)
    client.upload(slots["package"], prepared.data, "application/zip")
    report("cover", 2, total)
    client.upload(slots["cover"], cover.data, cover.content_type)
    for index, (slot, shot) in enumerate(zip(slots.get("screenshots") or [], screenshots, strict=False)):
        report("screenshot", 3 + index, total)
        client.upload(slot, shot.data, shot.content_type)
    result = client.complete(created["submission_id"])
    report("done", total, total)
    return {
        "submission_id": created["submission_id"],
        "package_id": created.get("package_id") or package_id,
        "status": result.get("status", "queued"),
    }
