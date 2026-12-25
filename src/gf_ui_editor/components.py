"""Importar componentes: troca uma peça do projeto (placa, alvo, janela do personagem) sem mexer no resto.

Duas origens:
- os modelos prontos (`painter.modelos` e, na tela C, `painter.personagem`), pintados nas cores do projeto;
- a janela de outro projeto ou de um .zip (`from_zip`), com as posições dela. O que o projeto já desenha no mesmo recorte
  fica com a arte dele; o que é próprio da outra UI vem num .dds separado, recolorido ou como é.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field, replace
import io
from pathlib import Path
import re
import shutil
import tempfile

import numpy as np

from . import alt_layout, catalog_package, cover_studio, game_layout, hud_layout, multi_resolution, plates, theme_engine, ui_health, versions
from .painter import modelos, personagem
from .project import Project, extract_ui_zip
from .xml_document import UIDocument, order_crops

WINDOWS = catalog_package.COMPONENTS
CHARACTER = "character"
MODEL_KINDS = {"plate": (modelos.EM_CIMA, modelos.EMBAIXO), "target": (modelos.ALVO,), "character": (CHARACTER,)}
_BARS = {"BasicChar": {"5100": "hp", "5110": "mp", "5120": "exp"}, "Target": {"3000": "hp", "3010": "mp", "3020": "exp"}}
_SAME_SHAPE = 0.9  # parte do recorte em que as duas artes têm (ou não têm) desenho
_ICON = 40  # até aqui é ícone: recolorir tiraria o sentido das cores
_MAX_PIECE = 2_000_000
_WIDTH = 2048
_GAP = 2
_RELATIVE = {"offset", "foreground", "thumb"}
_STATE_TAG = re.compile(r"<(\w+)UV\b[^>]*>")
_SOFFSET = re.compile(r'<SOffset-\d+ x="(-?\d+)" y="(-?\d+)"')

Rect = tuple[int, int, int, int]


@dataclass
class Component:
    window: str  # "BasicChar"
    text: str  # XML em latin-1: cada byte como estava
    textures: dict[str, np.ndarray] = field(default_factory=dict)
    screen: tuple[int, int] = hud_layout.DEFAULT_SCREEN
    everywhere: bool = False  # precisa de uma posição por resolução


def _window_text(project: Project, window: str) -> str | None:
    name = next((p for p in project.files() if p.as_posix().lower() == f"{window}.xml".lower()), None)
    return catalog_package.tidy_xml(project.resolve(name.as_posix()).read_bytes()).decode("latin-1") if name else None


def _violet_text(window: str) -> str:
    import zipfile

    with zipfile.ZipFile(cover_studio._VIOLET_ZIP_PATH) as bundle:
        name = next(n for n in bundle.namelist() if n.rsplit("/", 1)[-1].lower() == f"{window}.xml".lower())
        return catalog_package.tidy_xml(bundle.read(name)).decode("latin-1")


def _saved_screen(project: Project) -> tuple[int, int] | None:
    return multi_resolution.ResolutionStore(project.root).load().base


def _screen(project: Project) -> tuple[int, int]:
    client = game_layout.client_resolution(project.game_dir) if project.game_dir is not None else None
    return _saved_screen(project) or client or hud_layout.DEFAULT_SCREEN


def models(place: str) -> list[dict[str, str]]:
    return personagem.lista() if place == CHARACTER else modelos.lista(place)


def model_items(project: Project, kind: str) -> dict[str, list[dict[str, str]]]:
    """Os modelos do tipo, por lugar, com a miniatura nas cores do projeto."""
    from . import theme_scene

    recipe = alt_layout.recipe(project)
    if kind != CHARACTER:
        return theme_scene.hud_models(recipe, MODEL_KINDS[kind])
    items = []
    for item in personagem.lista():
        buffer = io.BytesIO()
        personagem.miniatura(recipe, item["id"]).convert("RGB").save(buffer, "PNG", compress_level=1)
        items.append({**item, "image": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")})
    return {CHARACTER: items}


def _with_more_attributes(text: str) -> str:
    """Os atributos 17 a 29, que o jogo preenche pelo número: cópias do último que a janela tem."""
    for base in (10000, 20000):
        have = [k for k in range(personagem.ATRIBUTOS) if f'WindowID="{base + k}"' in text]
        if not have:
            continue
        last = re.search(rf'[ \t]*<Style [^>]*/>\s*<BaseWndProperty WindowID="{base + have[-1]}".*?</BaseWndProperty>\s*?\n', text, re.DOTALL)
        if last is None:
            continue
        missing = [k for k in range(personagem.ATRIBUTOS) if k not in have]
        copies = "".join(last[0].replace(f'WindowID="{base + have[-1]}"', f'WindowID="{base + k}"') for k in missing)
        text = hud_layout._count(text[:last.end()] + copies + text[last.end():], len(missing))
    return text


def _character(project: Project, model: str) -> Component:
    """A tela C com slots em duas colunas em volta de uma cena."""
    if not personagem.valido(model):
        raise ValueError(f"Modelo desconhecido: {CHARACTER}/{model}")
    window, places = "SelfEquipment", personagem.posicoes()
    needed = {str(i) for i in places if i < 9000}
    text = _window_text(project, window)
    if text is None or not needed <= {control.window_id for control in ui_health._controls(text)}:
        text = _violet_text(window)
    text = _with_more_attributes(text)
    name = personagem.arquivo(model)
    width, height = personagem.JANELA
    crops = {1001: (0, 0, width, height), 4999: personagem.VISUAL}
    for control, spot in places.items():
        crop = crops.get(control)
        text = hud_layout._edit(text, str(control), spot[:2], spot[2:] or None, crop, name if crop else None)
    root = next(control for control in ui_health._controls(text) if control.is_root)
    opening = text[root.start:text.index(">", text.index("<BaseWndProperty", root.start)) + 1]
    sized = hud_layout._put(hud_layout._put(opening, "BaseWndProperty", "WindowHeight", width), "BaseWndProperty", "WindowWidth", height)
    text = text[:root.start] + sized + text[root.start + len(opening):]
    return Component(window, text, {name: np.asarray(personagem.desenhar(alt_layout.recipe(project), model))})


def from_model(project: Project, place: str, model: str) -> Component:
    """Um modelo pronto nas cores do projeto."""
    if place == CHARACTER:
        return _character(project, model)
    if not modelos.valido(place, model):
        raise ValueError(f"Modelo desconhecido: {place}/{model}")
    window = "Target" if place == modelos.ALVO else "BasicChar"
    recipe = alt_layout.recipe(project)
    recipe["hud"]["place"] = "bottom" if place == modelos.EMBAIXO else "top"
    recipe["hud"][{modelos.EM_CIMA: "topModel", modelos.EMBAIXO: "bottomModel", modelos.ALVO: "targetModel"}[place]] = model
    text = _window_text(project, window)
    # Uma placa de outro formato (barra importada, feita à mão embaixo) não volta às posições que o modelo conhece.
    if text is None or (window == "BasicChar" and not hud_layout.has_model(text) and not alt_layout.available(project)):
        text = _violet_text(window)
    elif model == modelos.PADRAO and not hud_layout.has_model(text):
        text = _violet_text(window)
    screen = _screen(project)
    placed = hud_layout.place(text, window, recipe, screen)
    textures = {
        name: np.asarray(image.convert("RGBA")) for name, image in hud_layout.textures(recipe).items()
        if f'BGmap="{name}"' in placed
    }
    return Component(window, placed, textures, screen, place == modelos.EMBAIXO)


# ---- a janela de outra UI ----------------------------------------------------------------
def _palette(recipe: dict) -> list[np.ndarray]:
    """Do escuro ao claro: sombra, fundo, borda e brilho da UI, em OKLab."""
    ground = theme_engine.rgb_to_oklab(theme_engine.hex_to_rgb(recipe["window"]["color"]).astype(np.float32))
    border = theme_engine.rgb_to_oklab(theme_engine.hex_to_rgb(recipe["window"]["border"]).astype(np.float32))
    shine = theme_engine.rgb_to_oklab(theme_engine.hex_to_rgb(recipe["title"]["lineColor"]).astype(np.float32))
    return [ground * (.45, .8, .8), ground, border * (.8, 1, 1), border, np.maximum(shine, border * (1.12, .8, .8))]


def _recolor(pixels: np.ndarray, palette: list[np.ndarray]) -> np.ndarray:
    """O mesmo desenho e sombreado, com as cores da outra UI escolhidas pela claridade."""
    result, solid = pixels.copy(), pixels[..., 3] > 0
    if not solid.any():
        return result
    light = theme_engine.rgb_to_oklab(pixels[..., :3].astype(np.float32))[..., 0]
    low, high = np.percentile(light[solid], (3, 99))
    level = np.clip((light - low) / max(high - low, .08), 0, 1)
    stops = np.linspace(0, 1, len(palette))
    lab = np.stack([np.interp(level, stops, [float(color[axis]) for color in palette]) for axis in range(3)], -1)
    result[..., :3] = np.clip(np.rint(theme_engine.oklab_to_rgb(lab.astype(np.float32))), 0, 255).astype(np.uint8)
    result[~solid] = pixels[~solid]
    return result


def _tint(pixels: np.ndarray, color: str) -> np.ndarray:
    """Barra cheia na cor pedida, guardando o degradê e os riscos da original."""
    result, solid = pixels.copy(), pixels[..., 3] > 0
    if not solid.any():
        return result
    lab = theme_engine.rgb_to_oklab(pixels[..., :3].astype(np.float32))
    target = theme_engine.rgb_to_oklab(theme_engine.hex_to_rgb(color).astype(np.float32))
    light = np.clip(lab[..., 0] - np.median(lab[..., 0][solid]) + target[0], 0, 1)
    strength = np.clip(light / max(float(target[0]), .05), 0, 1)
    mixed = np.stack([light, target[1] * strength, target[2] * strength], -1).astype(np.float32)
    result[..., :3] = np.clip(np.rint(theme_engine.oklab_to_rgb(mixed)), 0, 255).astype(np.uint8)
    result[~solid] = pixels[~solid]
    return result


def _reach(block: str, states: list[Rect]) -> Rect:
    """O pedaço da textura com todos os estados do controle."""
    left, top, width, height = states[0]
    rects = [*states, *((left + int(x), top + int(y), width, height) for x, y in _SOFFSET.findall(block))]
    return multi_resolution._union(rects)


def _shift(block: str, dx: int, dy: int) -> str:
    def move(match: re.Match) -> str:
        if match[1].lower() in _RELATIVE:
            return match[0]
        tag = match[0]
        for side, delta in (("Left", dx), ("Top", dy)):
            value = ui_health._attribute(tag, f"{match[1]}UV{side}") + delta
            tag = hud_layout._put(tag, f"{match[1]}UV", f"{match[1]}UV{side}", value)
        return tag

    return _STATE_TAG.sub(move, block)


class _Art:
    """Texturas de um projeto, com a da Violet para o que ele não traz."""

    def __init__(self, project: Project) -> None:
        self.store = cover_studio._AssetStore(project)
        self.cache: dict[str, np.ndarray | None] = {}

    def crop(self, texture: str, rect: Rect) -> np.ndarray | None:
        key = texture.lower()
        if key not in self.cache:
            image = self.store.texture(texture)
            self.cache[key] = None if image is None else np.asarray(image.convert("RGBA"))
        pixels = self.cache[key]
        if pixels is None:
            return None
        left, top, width, height = rect
        result = np.zeros((height, width, 4), np.uint8)  # fora da textura o jogo não desenha
        x0, y0 = max(left, 0), max(top, 0)
        x1, y1 = min(left + width, pixels.shape[1]), min(top + height, pixels.shape[0])
        if x0 < x1 and y0 < y1:
            result[y0 - top:y1 - top, x0 - left:x1 - left] = pixels[y0:y1, x0:x1]
        return result

    def close(self) -> None:
        self.store.close()


def _same_shape(mine: np.ndarray | None, theirs: np.ndarray) -> bool:
    if mine is None or not (mine[..., 3] > 40).any():
        return False
    return bool(((mine[..., 3] > 40) == (theirs[..., 3] > 40)).mean() >= _SAME_SHAPE)


def _pack(sizes: list[tuple[int, int]]) -> tuple[list[tuple[int, int]], int, int]:
    """Prateleiras, da peça mais alta para a mais baixa: (cantos, largura, altura)."""
    corners: list[tuple[int, int]] = [(0, 0)] * len(sizes)
    x = y = shelf = right = 0
    limit = max(_WIDTH, max(width for width, _height in sizes) + 2 * _GAP)
    for index in sorted(range(len(sizes)), key=lambda i: -sizes[i][1]):
        width, height = sizes[index]
        if x and x + width + 2 * _GAP > limit:
            x, y, shelf = 0, y + shelf, 0
        corners[index] = (x + _GAP, y + _GAP)
        x += width + 2 * _GAP
        shelf = max(shelf, height + 2 * _GAP)
        right = max(right, x)
    return corners, (right + 3) // 4 * 4, (y + shelf + 3) // 4 * 4


def _arrangement(states: list[Rect], area: Rect) -> tuple:
    """Os recortes dos estados, contados do canto da peça."""
    return area[2:], tuple((x - area[0], y - area[1], w, h) for x, y, w, h in states)


def _violet_places(window: str) -> dict[str, tuple[str, tuple[int, int], tuple]]:
    """Onde a UI Violet recorta cada controle da janela: (textura, canto, estados)."""
    found: dict[str, tuple[str, tuple[int, int], tuple]] = {}
    text = _violet_text(window)
    for control in ui_health._controls(text):
        if control.is_root or not control.states or not control.texture.lower().endswith(".dds") or control.texture.lower().startswith("slot"):
            continue
        area = _reach(text[control.start:control.end], control.states)
        found.setdefault(control.window_id, (control.texture, area[:2], _arrangement(control.states, area)))
    return found


def from_project(project: Project, source: Project, window: str, *, recolor: bool = True) -> Component:
    """A janela de outra UI: posições e desenho dela, nas cores do projeto (`recolor`) ou como são lá."""
    text = _window_text(source, window)
    if text is None:
        raise ValueError(f"{source.name} não tem {window}.xml.")
    mine, theirs = _Art(project), _Art(source)
    recipe = alt_layout.recipe(project) if recolor else None
    palette = _palette(recipe) if recipe is not None else []
    pieces: list[tuple[object, Rect, np.ndarray]] = []
    moves: list[tuple[object, str, int, int]] = []  # controle, textura nova e quanto o recorte anda
    places = _violet_places(window) if recolor else {}
    try:
        for control in ui_health._controls(text):
            texture = control.texture
            if not control.states or not texture.lower().endswith(".dds") or texture.lower().startswith("slot"):
                continue
            block = text[control.start:control.end]
            if control.is_root:  # o corpo da raiz é a janela inteira: só a etiqueta dela conta
                block = block[:block.find("<Container_Node")] if "<Container_Node" in block else block
            area = _reach(block, control.states)
            if area[2] * area[3] > _MAX_PIECE:
                continue
            art = theirs.crop(texture, area)
            if art is None or not art[..., 3].any():
                continue
            own = mine.crop(texture, area)
            if own is not None and (_same_shape(own, art) if recolor else np.array_equal(own, art)):
                continue  # a UI já desenha esta peça no mesmo lugar
            if own is None and control.window_id in places:
                # Num pacote a arte vem num .dds só dela: a peça comum é achada pelo lugar que tem na Violet.
                usual, corner, shape = places[control.window_id]
                if shape == _arrangement(control.states, area) and _same_shape(mine.crop(usual, (*corner, *area[2:])), art):
                    moves.append((control, usual, corner[0] - area[0], corner[1] - area[1]))
                    continue
            if recipe is not None:
                bar = _BARS.get(window, {}).get(control.window_id)
                if bar is not None:
                    art = _paint_bar(art, area, control.states[0], block, recipe["hud"][bar], palette)
                elif min(control.states[0][2:]) > _ICON or max(control.states[0][2:]) > 3 * _ICON:
                    art = _recolor(art, palette)
            pieces.append((control, area, art))
    finally:
        mine.close()
        theirs.close()
    textures: dict[str, np.ndarray] = {}
    if pieces:
        unique: dict[tuple, int] = {}
        arts: list[np.ndarray] = []
        for control, area, art in pieces:
            key = (control.texture.lower(), area, art.tobytes())
            if key not in unique:
                unique[key] = len(arts)
                arts.append(art)
        corners, width, height = _pack([(art.shape[1], art.shape[0]) for art in arts])
        sheet = np.zeros((height, width, 4), np.uint8)
        for (x, y), art in zip(corners, arts):
            sheet[y:y + art.shape[0], x:x + art.shape[1]] = art
        slug = re.sub(r"[^a-z0-9]+", "-", source.name.lower()).strip("-")[:24] or "ui"
        name = f"comp-{window.lower()}-{slug}.dds"
        textures[name] = sheet
        for control, area, art in pieces:
            x, y = corners[unique[(control.texture.lower(), area, art.tobytes())]]
            moves.append((control, name, x - area[0], y - area[1]))
    for control, texture, dx, dy in sorted(moves, key=lambda item: -item[0].start):
        end = control.end
        if control.is_root:
            inner = text.find("<Container_Node", control.start, control.end)
            end = inner if inner >= 0 else end
        block = hud_layout._put(text[control.start:end], "BackGroundMap", "BGmap", texture)
        text = text[:control.start] + _shift(block, dx, dy) + text[end:]
    base = _saved_screen(source) or hud_layout.DEFAULT_SCREEN
    component = Component(window, text, textures, base, _far(text))
    wanted = _saved_screen(project)
    if component.everywhere and wanted is not None and wanted != base:
        component.text, component.screen = _on_screen(text, window, project, base, wanted), wanted
    return component


def available(project: Project) -> list[str]:
    """As peças que o projeto tem para mandar ao catálogo."""
    names = {path.as_posix().lower() for path in project.files()}
    return [kind for kind, window in WINDOWS.items() if f"{window}.xml".lower() in names]


def extract(source: Project, kind: str, name: str) -> Component:
    """A peça sozinha, para outra pessoa usar: só leva o desenho que não é o da UI Violet.

    As posições saem sempre na tela padrão, que é a que `from_project` supõe para um pacote.
    """
    window = WINDOWS[kind]
    with tempfile.TemporaryDirectory(prefix="gf-ui-peca-") as folder:
        root = Path(folder)
        (root / "ui").mkdir()
        empty = Project(root, "Violet", None, {})
        named = replace(source, name=name)
        component = from_project(empty, named, window, recolor=False)
    screen = hud_layout.DEFAULT_SCREEN
    if component.everywhere and component.screen != screen:
        component.text, component.screen = _on_screen(component.text, window, source, component.screen, screen), screen
    return component


def cover(source: Project, kind: str) -> bytes:
    """A capa do pacote: a peça de perto, no meio. PNG em 1280×768."""
    from PIL import Image

    data = preview(source, extract(source, kind, source.name), cover=True).get("cover")
    if data is None:
        raise ValueError("Não deu para desenhar esta peça.")
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        assert image.size == alt_layout.COVER_SIZE
    return data


def open_zip(path: Path, folder: Path) -> Project:
    """A UI do .zip como origem de peças, extraída em `folder` (só XML e imagens saem do pacote)."""
    found = extract_ui_zip(path, folder / "zip")
    root = folder / "source"
    root.mkdir()
    shutil.move(str(found), str(root / "ui"))
    return Project(root, path.stem, None, {})


def _paint_bar(art: np.ndarray, area: Rect, empty: Rect, block: str, color: str, palette: list[np.ndarray]) -> np.ndarray:
    """O recorte normal é o trilho vazio; o do SOffset, a barra cheia."""
    result = _recolor(art, palette[:3])
    offset = _SOFFSET.search(block)
    left, top, width, height = empty
    x, y = left - area[0], top - area[1]
    if offset is not None and (int(offset[1]), int(offset[2])) != (0, 0):
        x, y = x + int(offset[1]), y + int(offset[2])
    region = slice(y, y + height), slice(x, x + width)
    result[region] = _tint(art[region], color)
    return result


def _far(text: str) -> bool:
    """Tem peça longe do canto: a posição depende do tamanho da tela."""
    return any(
        control.visible and control.states and not control.is_root and 400 < max(control.rect[:2]) < 5000
        for control in ui_health._controls(text)
    ) and 'WindowID="5100"' in text


def _on_screen(text: str, window: str, project: Project, base: tuple[int, int], screen: tuple[int, int]) -> str:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"{window}.xml"
        path.write_bytes(text.encode("latin-1"))
        source = multi_resolution.WindowSource(path.name, UIDocument.load(path), "auto", project.game_dir, None)
        plan = multi_resolution.analyze(source, base)
        result = multi_resolution.generate(source, plan, screen) if plan is not None else None
        return result.text.encode(UIDocument.encoding).decode("latin-1") if result is not None and result.text else text


# ---- prévia e gravação -------------------------------------------------------------------
class _Preview(cover_studio._AssetStore):
    def __init__(self, project: Project, component: Component) -> None:
        super().__init__(project)
        self.component = component

    def read_project_xml(self, window_name: str) -> str | None:
        if window_name.lower() == self.component.window.lower():
            return self.component.text.encode("latin-1").decode("cp950", "replace")
        return super().read_project_xml(window_name)

    def texture(self, name: str):
        from PIL import Image

        for key, pixels in self.component.textures.items():
            if key.lower() == name.lower():
                return Image.fromarray(pixels, "RGBA")
        return super().texture(name)


_TEXTS = {
    "BasicChar": {"5000": "100", "5010": "Jogador", "5060": "325472/396472", "5070": "54274/77534"},
    "Target": {"2020": "100", "2000": "Alvo", "3100": "218060/396472", "3200": "69780/77534"},
}
_FULL = {"BasicChar": {"5100": .82, "5110": .7, "5120": .6}, "Target": {"3000": .55, "3010": .9, "3020": 0}}
_HOLES = {"BasicChar": (23, 7, 76, 76), "Target": (21, 9, 66, 66)}


def _shown(window: str, controls: dict) -> set[str] | None:
    """O que vale mostrar: sem ícones de efeito nem a plaquinha do sprite."""
    if window == "SelfEquipment":
        return None
    return {
        key for key, control in controls.items()
        if not control.texture.lower().startswith("slot") and not (window == "BasicChar" and len(key) >= 4 and key[0] in "19")
    }


def _framed(canvas, box: Rect) -> bytes:
    """O pedaço da tela em volta de `box`, na proporção da capa, ampliado."""
    from PIL import Image

    x, y, width, height = box
    target = alt_layout.COVER_SIZE
    wide = min(max(width * 1.15, height * 1.15 * target[0] / target[1], 240), canvas.width, canvas.height * target[0] / target[1])
    high = wide * target[1] / target[0]
    left = min(max(x + width / 2 - wide / 2, 0), canvas.width - wide)
    top = min(max(y + height / 2 - high / 2, 0), canvas.height - high)
    piece = canvas.crop((round(left), round(top), round(left + wide), round(top + high)))
    buffer = io.BytesIO()
    piece.convert("RGB").resize(target, Image.Resampling.LANCZOS).save(buffer, format="PNG", compress_level=1)
    return buffer.getvalue()


def preview(project: Project, component: Component, *, cover: bool = False) -> dict[str, bytes]:
    """PNGs da peça no lugar em que ela vai ficar: {"screen": tela inteira, "detail": de perto}.

    `cover`: só {"cover": a peça no meio, em 1280×768}.
    """
    from PIL import Image

    store, font = _Preview(project, component), cover_studio._load_ui_font(11)
    window = component.window
    size = component.screen if component.everywhere else (960, 540)
    canvas = Image.new("RGBA", size, (30, 32, 44, 255))
    if cover_studio._BACKGROUND_PATH.is_file():
        with Image.open(cover_studio._BACKGROUND_PATH) as scene:
            canvas.paste(scene.convert("RGB").resize(size))
    try:
        controls = {c.window_id: c for c in ui_health._controls(store.read_project_xml(window) or "")}
        shown = _shown(window, controls)
        boxes = [
            c.rect if c.rect[2] else (*c.rect[:2], *c.states[0][2:]) for key, c in controls.items()
            if (shown is None or key in shown) and c.visible and c.states and not c.is_root and max(map(abs, c.rect[:2])) < 3000
        ]
        image, _offset = cover_studio._render_window(
            store, font, window, texts=_TEXTS.get(window), bars=_FULL.get(window), only_ids=shown,
        )
        if image is None or not boxes:
            return {}
        area = multi_resolution._union(boxes)
        if component.everywhere:
            left, top = area[:2]
        elif window == "SelfEquipment" or cover:
            left, top = max(0, (size[0] - image.width) // 2), max(0, (size[1] - image.height) // 2)
        else:
            left, top = 24, 24
        if window in _HOLES:
            x, y, *hole = _HOLES[window]
            at = max(0, left - area[0] + x), max(0, top - area[1] + y)
            canvas.alpha_composite(cover_studio._make_neutral_portrait(int(window == "Target")).convert("RGBA").resize(hole), at)
        cover_studio._safe_alpha_composite(canvas, image, left, top)
    finally:
        store.close()
    if cover:
        if component.everywhere and "5100" in controls:
            keys = ("5100", "5110", hud_layout._PLATE)
            box = multi_resolution._union([controls[key].rect for key in keys if key in controls and controls[key].rect[2]])
        else:
            box = (left, top, image.width, image.height)
        return {"cover": _framed(canvas, box)}
    if component.everywhere and "5100" in controls:
        # De perto: HP e MP com a placa em volta, no tamanho do jogo.
        parts = [controls[key].rect for key in ("5100", "5110", hud_layout._PLATE) if key in controls and controls[key].rect[2]]
        x, y, width, height = multi_resolution._union(parts)
        middle = min(max(x + width // 2, 480), max(480, size[0] - 480))
        bottom = min(size[1], y + height + 90)
        detail = canvas.crop((middle - 480, max(0, bottom - 270), middle + 480, bottom))
    elif window == "SelfEquipment":
        detail = canvas
    else:
        detail = canvas.crop((0, 0, 480, 270)).resize((960, 540), Image.Resampling.NEAREST)
    result = {}
    for name, picture in (("screen", canvas), ("detail", detail)):
        if picture.width > 1280:
            picture = picture.resize((1280, round(picture.height * 1280 / picture.width)), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        picture.convert("RGB").save(buffer, format="PNG", compress_level=1)
        result[name] = buffer.getvalue()
    return result


def apply(project: Project, component: Component) -> tuple[list[str], Path]:
    """Grava a peça no projeto, com uma versão guardada antes: (arquivos, cópia)."""
    relative = f"{component.window}.xml"
    backup = versions.save_version(project, f"antes de importar {relative}")
    if component.window == WINDOWS["plate"]:
        # HP e MP em outro lugar: a placa de antes fica guardada, e o projeto passa a ter as duas.
        placed = plates.layout_of(component.text)
        if placed != plates.current(project):
            plates.store(project)
        plates.forget(project, placed)
    changed = []
    with tempfile.TemporaryDirectory() as folder:
        for name, pixels in component.textures.items():
            staged = Path(folder) / name
            header = theme_engine.make_bgra32_dds_header(pixels.shape[1], pixels.shape[0])
            theme_engine.write_dds_bgra(staged, header, pixels, compress_large=False)
            project.write_from(name, staged)
            changed.append(name)
        staged = Path(folder) / relative
        staged.write_bytes(order_crops(component.text).encode("latin-1"))
        project.write_from(relative, staged)
        changed.append(relative)
    # As versões por tela eram do desenho antigo.
    for path in [p for p in project.files(refresh=True) if len(p.parts) == 2 and p.name.lower() == relative.lower()]:
        if multi_resolution.split_layout(path.as_posix())[0] is not None:
            project.delete_file(project.ui_dir / path)
            changed.append(path.as_posix())
    if component.everywhere:
        store = multi_resolution.ResolutionStore(project.root)
        settings = store.load()
        settings.base, settings.layout = component.screen, True
        store.save(settings)
    project.files(refresh=True)
    return changed, backup


__all__ = ["Component", "MODEL_KINDS", "WINDOWS", "apply", "available", "cover", "extract", "from_model", "from_project", "preview"]
