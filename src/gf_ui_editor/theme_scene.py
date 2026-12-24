"""Cena do Estúdio de Temas com as janelas reais, pintadas pela receita.

Reaproveita a montagem da capa (`cover_studio`), trocando a origem: os XMLs vêm da
Violet embutida, já com as cores de texto da receita, e as texturas, do pintor.
"""

from __future__ import annotations

import base64
from functools import lru_cache
import io
from pathlib import Path
import tempfile
from typing import Any
import zipfile

from PIL import Image

from . import cover_studio, hud_layout, painter, theme_painter, theme_recipe

SCENE_WIDTH, SCENE_HEIGHT = 1200, 658
# Tamanho real: a cena não amplia nem reduz as janelas.
LAYOUT: dict[str, tuple[int, int]] = {
    "BasicChar": (12, 8),
    "Target": (400, 8),
    "SelfEquipment": (12, 124),
    "ItemMallHot": (400, 124),
    "Inventory": (12, 486),
    "Menu": (442, 540),
}
_HUD = ("BasicChar", "Target")
# Com a placa embaixo: ela fica logo acima da barra de skills, que desce para dar lugar.
_MENU_LOW = (442, 594)
_PLATE_TEXTS = {"5000": "100", "5010": "Jogador", "5060": "325472/396472", "5070": "54274/77534"}
_PLATE_BARS = {"5100": 0.82, "5110": 0.70, "5120": 0.60}
_ROLE_MODULE = {
    "janela": "window", "painel": "window", "titulo": "title", "botao": "buttons", "aba": "buttons",
    "botao_fechar": "topButtons", "botao_ajuda": "topButtons", "slot": "slots", "campo": "slots",
}


@lru_cache(maxsize=1)
def _violet_members() -> dict[str, str]:
    with zipfile.ZipFile(cover_studio._VIOLET_ZIP_PATH) as bundle:
        return {name.rsplit("/", 1)[-1].lower(): name for name in bundle.namelist() if not name.endswith("/")}


@lru_cache(maxsize=16)
def _violet_xmls(windows: tuple[str, ...] = tuple(LAYOUT)) -> dict[str, bytes]:
    members = _violet_members()
    with zipfile.ZipFile(cover_studio._VIOLET_ZIP_PATH) as bundle:
        return {name: bundle.read(members[f"{name}.xml".lower()]) for name in windows if f"{name}.xml".lower() in members}


@lru_cache(maxsize=24)
def _violet_texture(key: str) -> Any | None:
    member = _violet_members().get(key)
    if member is None:
        return None
    with zipfile.ZipFile(cover_studio._VIOLET_ZIP_PATH) as bundle:
        return cover_studio._decode_dds_bytes(bundle.read(member))


class _SceneStore(cover_studio._AssetStore):
    """Mesma interface da capa, com a Violet embutida pintada pela receita."""

    xml_outline = True

    def __init__(self, recipe: dict, game_dir: Path | None, windows: tuple[str, ...] = tuple(LAYOUT)) -> None:
        self.windows = windows
        self.recipe = recipe
        self.offsets = {}
        self._icon_cache = {}
        self._itemicon_files = {}
        icons = game_dir / "UI" / "itemicon" if game_dir is not None else None
        self._itemicon_dir = icons if icons is not None and icons.is_dir() else None
        self._violet_zip = None
        self._textures: dict[str, Any | None] = {}
        self._models = hud_layout.textures(recipe)
        self._xmls = self._styled_xmls()

    def _styled_xmls(self) -> dict[str, str]:
        raw = _violet_xmls(self.windows)
        with tempfile.TemporaryDirectory(prefix="gf-scene-") as tmp:
            ui = Path(tmp) / "ui"
            ui.mkdir()
            for name, data in raw.items():
                (ui / f"{name}.xml").write_bytes(data)
            theme_painter.sync_xml_font_colors_v2(ui, Path(tmp) / "bak", self.recipe)
            theme_painter.apply_xml_adjustments(ui)
            hud_layout.apply(ui, self.recipe)
            raw = {name: (ui / f"{name}.xml").read_bytes() for name in raw}
        return {name.lower(): data.decode("cp950", "replace") for name, data in raw.items()}

    def read_project_xml(self, window_name: str) -> str | None:
        return self._xmls.get(window_name.lower())

    def read_project_bytes(self, filename: str) -> bytes | None:
        return None

    def texture(self, name: str) -> Any | None:
        key = name.lower()
        if key not in self._textures:
            painted = self._models.get(key) or painter.atlas(self.recipe, key)
            self._textures[key] = painted if painted is not None else _violet_texture(key)
        return self._textures[key]


@lru_cache(maxsize=16)
def _window_spots(window: str, dx: int, dy: int) -> tuple[dict, ...]:
    """Onde está cada parte clicável: as peças do mapa que caem dentro dos recortes da janela."""
    from . import ui_health

    xml_text = _violet_xmls((window,))[window].decode("cp950", "replace")

    spots: list[dict] = []
    for ctrl in ui_health._controls(xml_text):
        x, y, w, h = ctrl.rect
        if not ctrl.visible or not ctrl.states or not ctrl.texture or (not ctrl.is_root and (x < 0 or y < 0 or x > 1600)):
            continue
        if ctrl.is_root:
            x = y = 0
        u, v, uw, uh = ctrl.states[0]
        if uw <= 0 or uh <= 0:
            continue
        stretched = (w > 0 and w != uw) or (h > 0 and h != uh)
        for piece in painter.pieces(ctrl.texture):
            role = str(piece["papel"])
            module = "hud" if role == "barra" and window == "Menu" else _ROLE_MODULE.get(role)
            px, py, pw, ph = piece["rect"]
            if module is None or px < u or py < v or px + pw > u + uw or py + ph > v + uh or pw < 8 or ph < 6:
                continue
            box = (x, y, w or uw, h or uh) if stretched else (x + px - u, y + py - v, pw, ph)
            spots.append({"module": module, "window": window, "x": box[0] + dx, "y": box[1] + dy, "w": box[2], "h": box[3]})
            if role == "janela" and pw > 120 and ph > 60 and not stretched:
                for cx in (box[0], box[0] + pw - 18):
                    for cy in (box[1], box[1] + ph - 18):
                        spots.append({"module": "corners", "window": window, "x": cx + dx, "y": cy + dy, "w": 18, "h": 18})
    return tuple(spots)


def hud_models(recipe_v2: dict, places: tuple[str, ...] | None = None) -> dict[str, list[dict[str, str]]]:
    """Os modelos de cada lugar com a miniatura: {"top": [{id, name, image}], "bottom": …, "target": …}."""
    from .painter import modelos
    from .painter.modelos import montagem

    recipe = theme_recipe.validate(recipe_v2)
    result: dict[str, list[dict[str, str]]] = {}
    for where, photo in ((modelos.EM_CIMA, 0), (modelos.EMBAIXO, 0), (modelos.ALVO, 1)):
        if places is not None and where not in places:
            continue
        result[where] = []
        for item in modelos.lista(where):
            portrait = cover_studio._make_neutral_portrait(photo)
            if item["id"] == modelos.PADRAO:
                # O desenho da Violet: o recorte da placa no main.dds pintado, sem as barras cheias.
                box = (0, 254, 255, 342) if where == modelos.EM_CIMA else (398, 337, 665, 416)
                art = painter.atlas(recipe, "main.dds").convert("RGBA").crop(box)
                hole = (23, 7, 76, 76) if where == modelos.EM_CIMA else (5, 9, 66, 66)
                image = Image.new("RGBA", art.size)
                image.paste(portrait.resize(hole[2:]), hole[:2])
                image.alpha_composite(art)
            else:
                image = montagem.miniatura(where, item["id"], recipe, portrait)
            buffer = io.BytesIO()
            image.save(buffer, format="PNG", compress_level=1)
            data = base64.b64encode(buffer.getvalue()).decode("ascii")
            result[where].append({**item, "image": f"data:image/png;base64,{data}"})
    return result


def build(recipe_v2: dict, game_dir: Path | None = None, focus: str | None = None) -> dict[str, Any]:
    """Uma imagem transparente com as janelas montadas e a lista de partes clicáveis.

    `focus` mostra uma janela que não faz parte da cena (para ver a imagem de fundo dela).
    """
    recipe = theme_recipe.validate(recipe_v2)
    layout = LAYOUT
    if focus and focus not in LAYOUT and focus in painter.image_windows():
        layout = {name: LAYOUT[name] for name in ("BasicChar", "Target", "SelfEquipment")} | {focus: (400, 124)}
    store = _SceneStore(recipe, game_dir, tuple(layout))
    canvas = Image.new("RGBA", (SCENE_WIDTH, SCENE_HEIGHT))
    spots: list[dict] = []
    known = tuple(name for name in layout if name in cover_studio.ELEMENT_ORDER)
    shown = [(item.element_id, item.image) for item in cover_studio._render_all_elements(store, "", known)]
    for name in layout.keys() - set(known):
        image, _offset = cover_studio._render_window(store, cover_studio._load_ui_font(11), name)
        if image is not None:
            shown.append((name, image))
    low = recipe["hud"]["place"] == hud_layout.BOTTOM
    if low:
        font = cover_studio._load_ui_font(11)
        photo, _ = cover_studio._render_window(
            store, font, "BasicChar", only_ids={"3"},
            before_portrait=(cover_studio._make_neutral_portrait(0), (23, 7, 76, 76)),
        )
        plate, _ = cover_studio._render_window(
            store, font, "BasicChar", texts=_PLATE_TEXTS, bars=_PLATE_BARS, only_ids={"4", *_PLATE_TEXTS, *_PLATE_BARS},
        )
        shown = [(window, image) for window, image in shown if window != "BasicChar"]
        shown += [(key, image) for key, image in (("BasicChar", photo), ("_plate", plate)) if image is not None]
        width, height = (plate.width, plate.height) if plate is not None else (0, 0)
        plate_at = (max(436, min(816 - width // 2, SCENE_WIDTH - 6 - width)), _MENU_LOW[1] - 6 - height)
        layout = {**layout, "_plate": plate_at, **({"Menu": _MENU_LOW} if "Menu" in layout else {})}
    for window, image in shown:
        x, y = layout[window]
        y = max(0, min(y, SCENE_HEIGHT - image.height))
        cover_studio._safe_alpha_composite(canvas, image, x, y)
        if window in (*_HUD, "_plate"):
            spots.append({"module": "hud", "window": "BasicChar" if window == "_plate" else window, "x": x, "y": y, "w": image.width, "h": image.height})
            continue
        ox, oy = store.offsets.get(window, (0, 0))
        spots += _window_spots(window, x - ox, y - oy)
    # A menor peça fica por último: é ela que o clique escolhe.
    spots.sort(key=lambda spot: -spot["w"] * spot["h"])
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG", compress_level=1)
    return {
        "width": SCENE_WIDTH,
        "height": SCENE_HEIGHT,
        "image": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"),
        "spots": spots,
    }
