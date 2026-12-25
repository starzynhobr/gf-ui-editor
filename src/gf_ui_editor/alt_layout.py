"""A mesma UI com HP e MP embaixo, para ir ao catálogo como a segunda opção de uma UI só.

O projeto não muda: a outra disposição é montada numa cópia temporária, com um modelo de placa
(`painter.modelos`) nas cores do próprio projeto e as pastas de resolução.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import io
from pathlib import Path
import shutil
import tempfile

import numpy as np

from . import catalog_package, cover_studio, game_layout, hud_layout, multi_resolution, storage, theme_engine, theme_recipe, ui_health
from .painter import modelos
from .project import TEMP_PREFIX, Project

LAYOUT = "bottom"
MODEL_KEY = "catalog_bottom_model"  # o modelo do último envio, para vir marcado no próximo
COVER_SIZE = (1280, 768)
PHOTO_SIZE = (800, 480)  # a fotinha de cada opção: um pedaço de tela com a placa no lugar
_PORTRAIT = (23, 7, 76, 76)
_TEXTS = {"5000": "100", "5010": "Jogador", "5060": "396472/396472", "5070": "77534/77534"}
_BARS = {"5100": 1.0, "5110": 1.0, "5120": .6}


def _pixels(ui_dir: Path, texture: str):
    path = next((p for p in ui_dir.glob("*.dds") if p.name.lower() == texture.lower()), None)
    decoded = theme_engine.read_dds_any(path) if path is not None else None
    return decoded[1] if decoded is not None else None


def _controls(project: Project, window: str = "BasicChar") -> dict:
    path = hud_layout.window_path(project.ui_dir, window)
    if path is None:  # a UI não muda esta janela: vale a da Violet
        return {}
    return {c.window_id: c for c in ui_health._controls(path.read_bytes().decode("latin-1"))}


def available(project: Project) -> bool:
    """A placa do projeto está em cima, com um desenho que dá para trocar."""
    controls = _controls(project)
    plate, hp = controls.get("2"), controls.get("5100")
    return bool(plate and plate.states and hp and hp.rect[1] < 300)


def _bar_color(project: Project, control, offset: tuple[int, int]) -> str | None:
    """A cor da barra cheia: a média da parte pintada."""
    if control is None or not control.states:
        return None
    pixels = _pixels(project.ui_dir, control.texture)
    if pixels is None:
        return None
    x, y, w, h = control.states[0]
    piece = pixels[y + offset[1]:y + offset[1] + h, x + offset[0]:x + offset[0] + max(1, w // 2)]
    solid = piece[piece[..., 3] > 200][:, :3]
    vivid = solid[solid.max(axis=1) > 90] if len(solid) else solid
    return theme_engine.rgb_to_hex(vivid.mean(axis=0)) if len(vivid) else None


def _plate_tones(project: Project) -> dict[str, str]:
    """Fundo, metal e brilho da moldura atual: é o que faz a outra placa parecer da mesma UI."""
    # Uma barra importada de outra UI não diz as cores desta: aí vale a moldura do alvo.
    plate = _controls(project, "BasicChar" if available(project) else "Target").get("2")
    pixels = _pixels(project.ui_dir, plate.texture) if plate is not None and plate.states else None
    if pixels is None:
        return {}
    x, y, w, h = plate.states[0]
    art = pixels[y:y + h, x:x + w]
    solid = art[art[..., 3] > 200][:, :3]
    if len(solid) < 400:
        return {}
    keys, inverse, counts = np.unique(solid >> 4, axis=0, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    tones = []  # (peso, cor média, claridade, croma)
    for index in np.argsort(-counts)[:60]:
        if counts[index] < max(12, len(solid) * .002):
            break
        color = solid[inverse == index].mean(axis=0)
        light, a, b = theme_engine.rgb_to_oklab(color.astype(np.float32))
        tones.append((counts[index] / len(solid), color, float(light), float(np.hypot(a, b))))
    if len(tones) < 3:
        return {}
    ground = max(tones, key=lambda tone: tone[0] * (1.4 - tone[2]))
    # O metal é a cor viva que mais aparece; o brilho, a mais clara entre as vivas.
    metal = max(tones, key=lambda tone: tone[0] ** .35 * (tone[3] + .02) * (abs(tone[2] - ground[2]) + .05))
    shine = max((tone for tone in tones if tone[2] > metal[2]), key=lambda tone: tone[2] * (tone[3] + .06), default=metal)
    return {"ground": theme_engine.rgb_to_hex(ground[1]), "metal": theme_engine.rgb_to_hex(metal[1]), "shine": theme_engine.rgb_to_hex(shine[1])}


def recipe(project: Project, model: str | None = None) -> dict:
    """As cores do projeto: a receita do Estúdio ou, sem ela, as tiradas das texturas."""
    saved = theme_engine.load_project_recipe(project)
    if saved is not None:
        v2 = saved.get("v2") or theme_recipe.from_simple(saved["simple"], saved["recipe"])
    else:
        simple = {"base": "modern", "mode": "dark", "surface": "#1f2226", "accent": "#8a8f98", "trim": ""}
        simple |= {k: v for k, v in (theme_engine.sample_palette_from_ui(project.ui_dir) or {}).items() if k in simple}
        v2 = theme_recipe.from_simple(simple, theme_engine.derive_theme_from_simple(simple))
        window, bars = ("BasicChar", ("5100", "5110")) if available(project) else ("Target", ("3000", "3010"))
        path = hud_layout.window_path(project.ui_dir, window)
        if path is not None:
            text, controls = path.read_bytes().decode("latin-1"), _controls(project, window)
            for key, control in zip(("hp", "mp"), bars):
                color = _bar_color(project, controls.get(control), hud_layout.full_offset(text, control))
                if color:
                    v2["hud"][key] = color
        if tones := _plate_tones(project):
            v2["window"] |= {"border": tones["metal"], "color": tones["ground"], "color2": tones["ground"], "panel": tones["ground"]}
            v2["title"] |= {"lineColor": tones["shine"]}
            v2["corners"] |= {"ornamentColor": tones["shine"]}
            v2["slots"] |= {"border": tones["metal"]}
            v2["hud"]["exp"] = tones["shine"]
    v2 = theme_recipe.validate(v2)
    v2["hud"]["place"] = LAYOUT
    if model is not None and modelos.valido(LAYOUT, model):
        v2["hud"]["bottomModel"] = model
    return v2


@contextmanager
def project_with_plate_below(project: Project, model: str) -> Iterator[Project]:
    """Uma cópia temporária do projeto com a placa embaixo; some ao sair."""
    if not available(project):
        raise ValueError("A placa deste projeto não pode ser levada para baixo.")
    # Ao lado dos projetos: um projeto leve lê os arquivos oficiais do cache que fica ali.
    root = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=project.root.parent))
    try:
        shutil.copytree(project.root, root, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".*"))
        copy = Project.load(root)
        for version in root.rglob("BasicChar.xml"):  # versões por tela da placa de cima
            if version.parent != copy.ui_dir:
                version.unlink()
        v2 = recipe(project, model)
        for name, image in hud_layout.textures(v2).items():
            if name.startswith("uiobj-placa-"):
                header = theme_engine.make_bgra32_dds_header(image.width, image.height)
                theme_engine.write_dds_bgra(copy.ui_dir / name, header, np.asarray(image), compress_large=False)
        store = multi_resolution.ResolutionStore(copy.root)
        settings = store.load()
        screen = settings.base or (
            game_layout.client_resolution(project.game_dir) if project.game_dir is not None else None
        ) or hud_layout.DEFAULT_SCREEN
        path = hud_layout.window_path(copy.ui_dir, "BasicChar")
        # Em Big5: um XML salvo em UTF-8 ficaria fora das pastas de resolução.
        placed = hud_layout.place(catalog_package.tidy_xml(path.read_bytes()).decode("latin-1"), "BasicChar", v2, screen)
        path.write_bytes(placed.encode("latin-1"))
        settings.base, settings.layout = screen, True
        store.save(settings)
        copy.files(refresh=True)
        try:
            yield copy
        finally:
            storage.close(copy.root)  # o Windows não apaga um banco aberto
    finally:
        shutil.rmtree(root, ignore_errors=True)


def photo(project: Project) -> bytes:
    """PNG com a placa do projeto no lugar dela: em cima, junto da foto, ou embaixo, no meio."""
    from PIL import Image

    store, font = cover_studio._AssetStore(project), cover_studio._load_ui_font(11)
    canvas = Image.new("RGBA", PHOTO_SIZE, (30, 32, 44, 255))
    if cover_studio._BACKGROUND_PATH.is_file():
        with Image.open(cover_studio._BACKGROUND_PATH) as scene:
            left = (scene.width - PHOTO_SIZE[0]) // 2
            top = scene.height - PHOTO_SIZE[1] - 60
            canvas.paste(scene.convert("RGB").crop((left, top, left + PHOTO_SIZE[0], top + PHOTO_SIZE[1])))
    controls = _controls(project)
    low = controls["5100"].rect[1] >= 300 if "5100" in controls else False
    portrait = (cover_studio._make_neutral_portrait(0), _PORTRAIT)
    art = {"2", "4", *_TEXTS, *_BARS}
    if not low:
        image, _ = cover_studio._render_window(
            store, font, "BasicChar", texts=_TEXTS, bars=_BARS, only_ids=art, before_portrait=portrait)
        if image is not None:
            cover_studio._safe_alpha_composite(canvas, image, 12, 12)
    else:
        image, _ = cover_studio._render_window(store, font, "BasicChar", only_ids={"3"}, before_portrait=portrait)
        if image is not None:
            cover_studio._safe_alpha_composite(canvas, image, 12, 12)
        image, _ = cover_studio._render_window(store, font, "BasicChar", texts=_TEXTS, bars=_BARS, only_ids=art)
        if image is not None:
            cover_studio._safe_alpha_composite(
                canvas, image, (PHOTO_SIZE[0] - image.width) // 2, PHOTO_SIZE[1] - image.height - 14)
    buffer = io.BytesIO()
    canvas.convert("RGB").resize(COVER_SIZE, Image.Resampling.LANCZOS).save(buffer, format="PNG", compress_level=1)
    return buffer.getvalue()


__all__ = ["COVER_SIZE", "LAYOUT", "MODEL_KEY", "PHOTO_SIZE", "available", "photo", "project_with_plate_below", "recipe"]
