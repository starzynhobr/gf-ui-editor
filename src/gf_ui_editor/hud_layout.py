"""Posição da placa do personagem (em cima ou embaixo) e do alvo, conforme o modelo escolhido.

O desenho vem de `painter.modelos`; aqui o XML recebe os recortes e as posições. A sua foto não sai
do canto: o jogo a desenha fixa em (23, 7). Com a placa embaixo, a janela vira duas peças: a moldura
da foto (controle 3, novo) e a placa (controle 4, novo).

O clique no próprio personagem (selecionar e o menu do botão direito) o jogo só aceita com o mouse
sobre a janela e dentro do retângulo do controle 2 (CMiniInfo, FUN_008820b0; visto no jogo em
24/12/2026). Por isso ele fica transparente, cobrindo da foto até a placa: `Visible="0"` tira a peça
do teste do mouse, então o meio da tela continua livre, mas o jogo ainda desenha a textura dela. O BasicChar.xml usa a posição da tela, então a
placa de baixo só está certa na resolução `screen`; nas outras, quem a leva para o lugar é
`multi_resolution`, pelas pastas de resolução da UI.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re
from typing import TYPE_CHECKING
import zipfile

from . import cover_studio, ui_health
from .painter import modelos
from .painter.modelos import montagem
from .xml_document import order_crops

if TYPE_CHECKING:
    from PIL import Image

TOP, BOTTOM, TARGET = modelos.EM_CIMA, modelos.EMBAIXO, modelos.ALVO
WINDOWS = {"BasicChar": (TOP, BOTTOM), "Target": (TARGET,)}
DEFAULT_SCREEN = (1920, 1080)
# Espaço da barra de skills com as duas fileiras e dos botões em volta dela.
BELOW = 160
CLICK_AREA = "2"
_FRAME = "3"
_PLATE = montagem.PLACA_EMBAIXO
_EXTRAS = {_FRAME: "moldura da foto", _PLATE: "placa embaixo"}
_BLOCK = r'<BaseWndProperty WindowID="{}"(?:(?!</?BaseWndProperty\b).)*'
_GEOMETRY = ("WindowLeft", "WindowTop", "WindowHeight", "WindowWidth")  # no XML, Height é a largura
_CROP = ("NorUVLeft", "NorUVTop", "NorUVWidth", "NorUVHeight")
_FILE = re.compile(r"uiobj-(?:placa|alvo)-[a-z0-9-]+\.dds", re.IGNORECASE)


def choice(recipe_v2: dict, window: str) -> tuple[str, str]:
    """(lugar, id do modelo) que a receita pede para a janela."""
    hud = recipe_v2.get("hud") or {}
    if window == "Target":
        where, key = TARGET, "targetModel"
    else:
        where = BOTTOM if hud.get("place") == BOTTOM else TOP
        key = "bottomModel" if where == BOTTOM else "topModel"
    model = hud.get(key)
    return where, model if modelos.valido(where, model) else modelos.INICIAL[where]


def textures(recipe_v2: dict) -> dict[str, "Image.Image"]:
    """As texturas próprias dos modelos escolhidos: {arquivo: imagem}."""
    result = {}
    for window in WINDOWS:
        where, model = choice(recipe_v2, window)
        if model != modelos.PADRAO:
            result[montagem.arquivo(where, model)] = montagem.montar(where, model, recipe_v2).textura
    return result


def is_model_texture(name: str) -> bool:
    return _FILE.fullmatch(name) is not None


@lru_cache(maxsize=2)
def _official(window: str) -> dict[str, dict]:
    """Posição e recorte de cada controle na UI Violet."""
    with zipfile.ZipFile(cover_studio._VIOLET_ZIP_PATH) as bundle:
        name = next(n for n in bundle.namelist() if n.rsplit("/", 1)[-1].lower() == f"{window}.xml".lower())
        text = bundle.read(name).decode("cp950", "replace")
    spec = {}
    for control in ui_health._controls(text):
        if control.is_root:
            continue
        offset = re.search(r'<SOffset-0 x="(-?\d+)" y="(-?\d+)"', text[control.start:control.end])
        spec[control.window_id] = {
            "at": control.rect[:2], "size": control.rect[2:],
            "crop": control.states[0] if control.states else None, "texture": control.texture,
            "offset": (int(offset[1]), int(offset[2])) if offset else None,
        }
    return spec


def full_offset(text: str, control: str) -> tuple[int, int]:
    """Do recorte da barra vazia ao da cheia, na mesma textura."""
    block = re.search(_BLOCK.format(control), text, re.DOTALL)
    offset = re.search(r'<SOffset-0 x="(-?\d+)" y="(-?\d+)"', block[0]) if block else None
    return (int(offset[1]), int(offset[2])) if offset else (0, 0)


def _put(block: str, tag: str, key: str, value: object) -> str:
    """Troca o atributo da etiqueta `tag`, ou o cria (atributo omitido vale 0)."""
    found = re.search(rf"<{tag}\b[^>]*>", block)
    if found is None:
        return block
    opening, count = re.subn(rf'\b{key}="[^"]*"', f'{key}="{value}"', found[0], count=1)
    if not count:
        opening = order_crops(re.sub(r"\s*(/?)>$", rf' {key}="{value}"\1>', opening))
    return block[:found.start()] + opening + block[found.end():]


def _edit(text: str, control: str, at: tuple[int, int], size: tuple[int, int] | None = None,
          crop: tuple | None = None, texture: str | None = None, offset: tuple[int, int] | None = None) -> str:
    found = re.search(_BLOCK.format(control), text, re.DOTALL)
    if found is None:
        return text
    block = found[0]
    for key, value in zip(_GEOMETRY, (*at, *(size or ()))):
        block = _put(block, "BaseWndProperty", key, value)
    if crop is not None and texture is not None:
        block = _put(block, "BackGroundMap", "BGmap", texture)
        for key, value in zip(_CROP, crop):
            block = _put(block, "NorUV", key, value)
        if offset is not None:
            block = _put(block, "SOffset-0", "x", offset[0])
            block = _put(block, "SOffset-0", "y", offset[1])
    return text[:found.start()] + block + text[found.end():]


def _show(text: str, control: str, visible: bool) -> str:
    found = re.search(_BLOCK.format(control), text, re.DOTALL)
    if found is None:
        return text
    return text[:found.start()] + _put(found[0], "BaseWndProperty", "Visible", int(visible)) + text[found.end():]


def _box(text: str, control: str) -> tuple[int, int, int, int] | None:
    found = re.search(_BLOCK.format(control), text, re.DOTALL)
    if found is None:
        return None
    opening = found[0][:found[0].index(">")]
    values = [re.search(rf'\b{key}="(-?\d+)"', opening) for key in _GEOMETRY]
    return tuple(int(value[1]) if value else 0 for value in values)


def is_click_area(text: str) -> bool:
    """O controle 2 desta janela é só a área do clique, sem desenho."""
    return all(f'Description="{note}"' in text for note in _EXTRAS.values())


def fit_click_area(text: str) -> str:
    """A área do clique vai da moldura da foto até o fim da placa, onde quer que as duas estejam."""
    if not is_click_area(text):
        return text
    boxes = [box for box in (_box(text, _FRAME), _box(text, _PLATE)) if box is not None]
    if len(boxes) != 2:
        return text
    left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
    right, bottom = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
    return _edit(text, CLICK_AREA, (left, top), (right - left, bottom - top))


def _count(text: str, step: int) -> str:
    return re.sub(r'(\bChild_Cnt=")(\d+)', lambda m: m[1] + str(int(m[2])+step), text, count=1)


def has_model(text: str) -> bool:
    return re.search(rf'BGmap="{_FILE.pattern}"', text, re.IGNORECASE) is not None


def _undo(text: str, window: str) -> str:
    """De volta ao desenho da Violet, se a janela estiver com um modelo."""
    if not has_model(text):
        return text
    for control, note in _EXTRAS.items():
        text, removed = re.subn(
            rf'\s*<Style CtrlType="268435456" Description="{note}" />\s*' + _BLOCK.format(control) + r"</BaseWndProperty>",
            "", text, count=1, flags=re.DOTALL,
        )
        if removed:
            text = _count(text, -1)
            if control == _PLATE:
                text = _show(text, CLICK_AREA, True)
    for control, item in _official(window).items():
        text = _edit(text, control, **item)
    return text


def place(text: str, window: str, recipe_v2: dict, screen: tuple[int, int] = DEFAULT_SCREEN) -> str:
    """O XML da janela com o modelo da receita (ou o desenho da Violet, no Padrão)."""
    where, model = choice(recipe_v2, window)
    text = order_crops(_undo(text, window))
    if model == modelos.PADRAO:
        return text
    plate = re.search(_BLOCK.format("2") + r"</BaseWndProperty>", text, re.DOTALL)
    if plate is None or "<NorUV" not in plate[0]:
        return text  # não é o desenho da Violet: não há como trocar sem estragar
    built = montagem.montar(where, model, recipe_v2)
    texture = montagem.arquivo(where, model)
    if where == BOTTOM:
        if any(re.search(_BLOCK.format(control), text, re.DOTALL) for control in _EXTRAS):
            return text  # a pessoa já usa esses números para outra coisa
        newline = "\r\n" if "\r\n" in text else "\n"
        extra = "".join(
            f'{newline}\t\t\t<Style CtrlType="268435456" Description="{note}" />{newline}\t\t\t'
            + plate[0].replace('WindowID="2"', f'WindowID="{control}"', 1)
            for control, note in _EXTRAS.items()
        )
        text = _show(_count(text[:plate.end()] + extra + text[plate.end():], len(_EXTRAS)), CLICK_AREA, False)
        x, y, _w, _h = built.recortes[montagem.VAZIO]
        text = _edit(text, CLICK_AREA, (0, 0), crop=(x + 2, y + 2, 4, 4), texture=texture)
    dx = dy = 0
    if where == BOTTOM:
        width, height = built.tamanho
        dx, dy = (screen[0]-width)//2, screen[1]-BELOW-height
    for control, item in built.controles.items():
        x, y = item["at"]
        crop = item.get("crop")
        text = _edit(
            text, control, (x, y) if item.get("fixo") else (x+dx, y+dy), size=crop[2:] if crop else None,
            crop=crop, texture=texture, offset=item.get("offset"),
        )
    return fit_click_area(text)


def window_path(ui_dir: Path, window: str) -> Path | None:
    return next((p for p in ui_dir.glob("*.xml") if p.stem.lower() == window.lower()), None)


def apply(ui_dir: Path, recipe_v2: dict, screen: tuple[int, int] = DEFAULT_SCREEN) -> list[str]:
    """Grava os modelos da receita nos XMLs da pasta. Devolve as janelas que mudaram."""
    changed = []
    for window in WINDOWS:
        path = window_path(ui_dir, window)
        if path is None:
            continue
        # latin-1 devolve cada byte como estava: os textos em chinês não são tocados.
        raw = path.read_bytes().decode("latin-1")
        placed = place(raw, window, recipe_v2, screen)
        if placed != raw:
            path.write_bytes(placed.encode("latin-1"))
            changed.append(window)
    return changed
