"""Montagem da capa automática ("Cover studio") sem Qt.

Gera a cena editável usada no envio ao catálogo: fundo panorâmico 1700×1020 e
cada janela principal da UI como PNG transparente separado, já posicionada sem
cortes nem sobreposição.

Regras:
- XML sempre lido do projeto (cp950); texturas que o projeto não traz vêm da
  referência embutida da UI Violet (sem depender de download).
- Nenhum dado pessoal: textos genéricos, números de exemplo e retratos em
  silhueta desenhados por código.
- Ícones dos slots lidos da pasta do jogo (`UI/itemicon`); sem jogo ou sem o
  arquivo, o slot fica vazio. Mochilas ficam sempre vazias.
- Pillow e numpy são importados dentro das funções para manter o carregamento
  do módulo leve.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import lru_cache
import io
from pathlib import Path
import re
import struct
import zipfile
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .project import Project

SCENE_WIDTH = 1700
SCENE_HEIGHT = 1020
SCENE_SIZE = (SCENE_WIDTH, SCENE_HEIGHT)

_MARGIN = 10
_GAP = 8
_MAX_WINDOW_CANVAS = (2200, 1400)
_LOGO_BOX = (410, 190)

# Ordem de desenho exigida pelo contrato da cena.
ELEMENT_ORDER: tuple[str, ...] = (
    "BasicChar",
    "Target",
    "SelectCharacterWnd",
    "SelfEquipment",
    "OptimizeRecommendedEvents",
    "ElfLotteryList",
    "ItemMallHot",
    "Inventory",
    "ElfInventory",
    "Menu",
    "logo",
)

ELEMENT_LABELS: dict[str, str] = {
    "BasicChar": "Personagem",
    "Target": "Alvo",
    "SelectCharacterWnd": "Seleção de personagem",
    "SelfEquipment": "Equipamentos",
    "OptimizeRecommendedEvents": "Eventos recomendados",
    "ElfLotteryList": "Alquimia",
    "ItemMallHot": "Loja de itens",
    "Inventory": "Mochila",
    "ElfInventory": "Mochila do Sprite",
    "Menu": "Barra de atalhos",
    "logo": "Letreiro",
}

# Prioridade de posicionamento (mais importantes primeiro; últimas podem ficar ocultas se faltar espaço).
_LAYOUT_PRIORITY: tuple[str, ...] = (
    "logo",
    "BasicChar",
    "Target",
    "Menu",
    "SelfEquipment",
    "ItemMallHot",
    "OptimizeRecommendedEvents",
    "SelectCharacterWnd",
    "Inventory",
    "ElfLotteryList",
    "ElfInventory",
)

# Lista fixa de ícones comuns do jogo (lidos de `<jogo>/UI/itemicon/<nome>.dds`, nunca embutidos).
SAMPLE_ICON_NAMES: tuple[str, ...] = (
    "I0265342", "F12601", "WA7901", "A40197", "A10608", "I0265473", "I01079", "F12604", "I00475", "I00436",
    "I00720", "WB07V00", "A10513", "I0265815", "A21363", "I00293", "I02372", "A20308", "A40272", "A60364",
    "F20277", "W89901", "I00501", "A20613", "I02164", "I01528", "WB7101", "A10659", "I00072", "I00054",
    "I0024764", "A40171", "A00049", "A10348", "A11340", "A30078", "I01498", "I01233", "WG4901", "A10631",
    "A40459", "A40371", "A00162", "I02555", "A00064", "A10581", "I02467", "A10916", "I01499", "I01765",
    "A10598", "A60294", "A30237", "A20525", "A60207", "A10578", "A60312", "A20318", "I02415", "A10721",
    "A10271", "A60425", "I02405", "A11326", "I02289", "W45901", "A20783", "I00961", "A30076", "A40115",
)

# IDs de slots de ícone por janela (Inventory e ElfInventory ficam sempre vazias).
_SLOT_IDS: dict[str, tuple[str, ...]] = {
    "SelfEquipment": tuple(str(i) for i in range(5001, 5013)),
    "OptimizeRecommendedEvents": (
        *(str(i) for i in range(40000, 40005)),
        *(str(i) for i in range(41000, 41005)),
        *(str(i) for i in range(41100, 41105)),
        *(str(i) for i in range(41200, 41205)),
        *(str(i) for i in range(41300, 41305)),
        *(str(i) for i in range(41400, 41405)),
    ),
    "ElfLotteryList": tuple(
        str(row * 100 + col) for row in range(21, 26) for col in range(1, 9)
    ),
    "ItemMallHot": (
        *(str(i) for i in range(2401, 2412)),
        *(str(i) for i in range(2451, 2459)),
        "6001", "6002", "6003",
    ),
    "Menu": ("2001", "2002", "2003", "2004", "2005", "2010", "2012"),
}

_SLOT_ICON_OFFSET: dict[str, int] = {
    "SelfEquipment": 0,
    "OptimizeRecommendedEvents": 12,
    "ElfLotteryList": 24,
    "ItemMallHot": 40,
    "Menu": 60,
}

_EVENT_DESCRIPTION: tuple[str, ...] = (
    "#Descrição do Evento:",
    "",
    "Para completar essa quest:",
    "Abra a interface da Alquimia Sprite",
    "use Barro de Alquimia Normal",
    "até chegar na rodada 5",
    "",
    "#Condição de Conclusão:",
    "Rodada 5 Alquimia Normal",
    "",
    "#Recompensa do Evento:",
    "Experiência Personagem: 7351710",
    "Experiência Especialização: 7351710",
)

_EQUIP_VALUES: tuple[str, ...] = (
    "7020", "4755", "692", "3598", "1614", "122190", "26263", "2796", "24441", "19946",
    "55.00", "58.00", "115.41", "30.00", "100.00", "350.00", "147", "81.41", "100.0", "16.0",
    "300.00", "100.00", "247.00", "171.00", "300.00", "100.00", "100.00", "262.00", "262.00", "151.00",
)

_EQUIP_LABELS: tuple[str, ...] = (
    "STR", "VIT", "INT", "VON", "AGI", "ATQ-F", "ATQ-D", "ATQ-M", "DEF-F", "DEF-M",
    "RD-F", "RD-M", "CRIT-F", "CRIT-M", "DHA-M", "MOV", "EVA", "CRIT-D", "PEN-F", "PEN-M",
    "DBA-F", "DBA-D", "DB-F", "DB-D", "DHA-F", "DHA-D", "DHA-M", "DH-F", "DH-D", "DH-M",
)

_EQUIP_RESISTS: tuple[str, ...] = ("185", "185", "185", "185", "260", "190")

_MALL_NAMES: tuple[str, ...] = (
    "Cartão VIP Grand Fant...", "Cartão VIP Grand Fant...",
    "Pedra Lendária Desblo...", "Redefinidor de Ascensão",
    "Certificado de Mudanç...", "Certificado de Mudanç...",
    "Cápsula Poupa-Tempo d...", "Cápsula Poupa-Tempo d...",
    "Cápsula Treino de Pou...", "Cápsula Treino de Pou...",
    "Cápsula Ferreiro Spri...",
)
_MALL_PRICES: tuple[str, ...] = ("3000", "5000", "5000", "1500", "1000", "1000", "199", "299", "199", "299", "100")
_MALL_OFFERS: tuple[str, ...] = (
    "Barro de Alquimia", "Marreta de Reparo", "Pedra de Semi-fuga", "Bênção de Gaia Lv 4",
    "Cristal Intemporal", "Formão de Cristal", "Cápsula Poupa-Tempo", "Cápsula Treino",
)
_MALL_OFFER_PRICES: tuple[str, ...] = ("480", "10", "1000", "150", "500", "20", "299", "299")

_SOFFSET_RE = re.compile(r'SOffset-0\s+x="(-?\d+)"\s+y="(-?\d+)"')
_FONTCOLOR_RE = re.compile(r'FontColor="(\d+)"')
_TEXTALIGN_RE = re.compile(r'TextAlign="(\d)"')
_MALL_SKIP_RE = re.compile(r"19\d\d|11\d\d|12\d\d|13\d\d|21\d\d|22\d\d|413|303|5")

_ASSETS_DIR = Path(__file__).with_name("assets")
_BACKGROUND_PATH = _ASSETS_DIR / "backgrounds" / "cover.jpg"
_VIOLET_ZIP_PATH = _ASSETS_DIR / "ui-violet.zip"
_BUNDLED_FONT_REGULAR = _ASSETS_DIR / "fonts" / "IBMPlexSans-Regular.ttf"
_BUNDLED_FONT_BOLD = _ASSETS_DIR / "fonts" / "IBMPlexSans-Bold.ttf"


@dataclass
class _RenderedElement:
    element_id: str
    label: str
    image: Any  # PIL.Image.Image (RGBA)


def _decode_dds_bytes(raw: bytes) -> Any | None:
    """Decodifica um arquivo DDS em PIL.Image RGBA (caminho rápido para BGRA32 sem compressão)."""
    import numpy as np
    from PIL import Image

    if len(raw) < 128 or raw[:4] != b"DDS ":
        return None
    height, width = struct.unpack_from("<II", raw, 12)
    pf_flags = struct.unpack_from("<I", raw, 80)[0]
    bit_count = struct.unpack_from("<I", raw, 88)[0]
    r_mask, g_mask, b_mask, a_mask = struct.unpack_from("<IIII", raw, 92)
    if (
        (pf_flags & 0x41) == 0x41
        and bit_count == 32
        and (r_mask, g_mask, b_mask, a_mask) == (0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
        and len(raw) >= 128 + width * height * 4
    ):
        payload = raw[128 : 128 + width * height * 4]
        bgra = np.frombuffer(payload, dtype=np.uint8).reshape((height, width, 4))
        rgba = bgra[:, :, [2, 1, 0, 3]].copy()
        return Image.fromarray(rgba, mode="RGBA")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            return image.convert("RGBA")
    except Exception:
        return None


def _decode_image_path(path: Path) -> Any | None:
    """Decodifica uma textura (.dds, .png, .tga, .jpg) do disco para PIL.Image RGBA."""
    from PIL import Image

    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if path.suffix.lower() == ".dds" or raw[:4] == b"DDS ":
        return _decode_dds_bytes(raw)
    try:
        with Image.open(io.BytesIO(raw)) as image:
            return image.convert("RGBA")
    except Exception:
        return None


@lru_cache(maxsize=4)
def _load_ui_font(size: int = 11, *, bold: bool = False) -> Any:
    from PIL import ImageFont

    candidates: list[Path] = []
    if bold:
        candidates.extend([
            _BUNDLED_FONT_BOLD,
            Path(r"C:\Windows\Fonts\segoeuib.ttf"),
            Path(r"C:\Windows\Fonts\arialbd.ttf"),
            Path(r"C:\Windows\Fonts\tahomabd.ttf"),
        ])
    else:
        candidates.extend([
            Path(r"C:\Windows\Fonts\tahoma.ttf"),
            _BUNDLED_FONT_REGULAR,
            Path(r"C:\Windows\Fonts\segoeui.ttf"),
            Path(r"C:\Windows\Fonts\arial.ttf"),
        ])
    for path in candidates:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


@lru_cache(maxsize=1024)
def _text_masks(font: Any, text: str) -> tuple[Any, Any, int]:
    """Letras e contorno de um texto (1 px entre caracteres), prontos para colorir em qualquer lugar."""
    from PIL import Image, ImageDraw, ImageFilter

    advances = [max(1, int(font.getlength(ch))) + 1 for ch in text]
    letters = Image.new("L", (sum(advances) + 8, 32))
    draw = ImageDraw.Draw(letters)
    draw.fontmode = "1"
    cursor = 4
    for ch, advance in zip(text, advances):
        draw.text((cursor, 16), ch, fill=255, font=font, anchor="lm")
        cursor += advance
    return letters, letters.filter(ImageFilter.MaxFilter(3)), sum(advances)


def _draw_outlined_text(draw: Any, font: Any, x: int, y: int, text: str, color: tuple[int, int, int, int], anchor: str,
    outlined: bool = True,
) -> None:
    """Texto no estilo do jogo: 1 px entre caracteres e contorno preto de 1 px."""
    if not text:
        return
    letters, outline, width = _text_masks(font, text)
    start_x = x - width // 2 if anchor[0] == "m" else x - width if anchor[0] == "r" else x
    if outlined:
        draw.bitmap((start_x - 4, y - 16), outline, fill=(0, 0, 0, 255))
    draw.bitmap((start_x - 4, y - 16), letters, fill=color)


def _make_neutral_portrait(variant: int, size: int = 96) -> Any:
    """Desenha um retrato genérico em silhueta por código (sem fotos nem dados pessoais)."""
    from PIL import Image, ImageDraw

    palettes = (
        ((38, 44, 68), (22, 26, 44), (176, 188, 224), (218, 226, 248)),
        ((64, 38, 48), (38, 20, 28), (216, 178, 188), (244, 218, 224)),
        ((34, 58, 56), (18, 34, 34), (172, 214, 208), (216, 242, 238)),
    )
    top_rgb, bot_rgb, body_rgb, rim_rgb = palettes[variant % len(palettes)]
    image = Image.new("RGBA", (size, size), (0, 0, 0, 255))
    draw = ImageDraw.Draw(image)
    for row in range(size):
        ratio = row / max(1, size - 1)
        rgb = tuple(round(top_rgb[c] * (1.0 - ratio) + bot_rgb[c] * ratio) for c in range(3))
        draw.line([(0, row), (size, row)], fill=(*rgb, 255))

    # Brilho suave atrás da cabeça.
    cx = size // 2
    halo_r = round(size * 0.34)
    halo = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    halo_draw = ImageDraw.Draw(halo)
    halo_draw.ellipse(
        (cx - halo_r, round(size * 0.12), cx + halo_r, round(size * 0.12) + halo_r * 2),
        fill=(*rim_rgb, 36),
    )
    image = Image.alpha_composite(image, halo)
    draw = ImageDraw.Draw(image)

    # Ombros, pescoço e cabeça (silhueta neutra).
    shoulders = (round(size * 0.14), round(size * 0.60), round(size * 0.86), round(size * 1.18))
    draw.ellipse(shoulders, fill=(*body_rgb, 255), outline=(*rim_rgb, 180), width=2)
    neck = (round(size * 0.41), round(size * 0.50), round(size * 0.59), round(size * 0.70))
    draw.rectangle(neck, fill=(*body_rgb, 255))
    head_r = round(size * 0.19)
    head_cy = round(size * 0.36)
    head = (cx - head_r, head_cy - head_r, cx + head_r, head_cy + head_r)
    draw.ellipse(head, fill=(*body_rgb, 255), outline=(*rim_rgb, 210), width=2)
    return image


class _AssetStore:
    """Resolve XMLs (somente do projeto), texturas (projeto -> base Violet) e ícones do jogo."""

    xml_outline = False  # True: contorno só nos textos com FontStyle 1, como o jogo faz

    def __init__(self, project: Project) -> None:
        self.project = project
        self._project_files: dict[str, Path] = {}
        self._texture_cache: dict[str, Any | None] = {}
        self._icon_cache: dict[str, Any | None] = {}
        self._base_disk_files: dict[str, Path] = {}
        self._violet_zip: zipfile.ZipFile | None = None
        self._zip_members: dict[str, str] = {}
        self._itemicon_dir: Path | None = None
        self._itemicon_files: dict[str, Path] = {}
        self.offsets: dict[str, tuple[int, int]] = {}  # canto da imagem recortada, na janela
        self._index_project()
        self._index_base()
        self._index_itemicons()

    def _index_project(self) -> None:
        ui_dir = self.project.ui_dir
        if ui_dir.is_dir():
            for entry in ui_dir.iterdir():
                if entry.is_file():
                    self._project_files[entry.name.lower()] = entry
        if self.project.light:
            for key in self.project.base_files:
                low = key.lower()
                if "/" in low or "\\" in low or low in self.project.deleted or low in self._project_files:
                    continue
                resolved = self.project.resolve(key)
                if resolved.is_file():
                    self._project_files[low] = resolved

    def _index_base(self) -> None:
        from . import theme_engine

        try:
            if theme_engine.modern_base_ready():
                base_dir = theme_engine.modern_base_dir()
                for entry in base_dir.iterdir():
                    if entry.is_file():
                        self._base_disk_files[entry.name.lower()] = entry
        except OSError:
            pass
        if _VIOLET_ZIP_PATH.is_file():
            try:
                self._violet_zip = zipfile.ZipFile(_VIOLET_ZIP_PATH, "r")
                for info in self._violet_zip.infolist():
                    if info.is_dir():
                        continue
                    parts = info.filename.replace("\\", "/").split("/")
                    if len(parts) <= 2:
                        self._zip_members[parts[-1].lower()] = info.filename
            except (OSError, zipfile.BadZipFile):
                self._violet_zip = None

    def _index_itemicons(self) -> None:
        game_dir = self.project.game_dir
        if game_dir is None:
            return
        folder = game_dir / "UI" / "itemicon"
        if not folder.is_dir():
            return
        self._itemicon_dir = folder

    def close(self) -> None:
        if self._violet_zip is not None:
            try:
                self._violet_zip.close()
            except OSError:
                pass
            self._violet_zip = None

    def read_project_xml(self, window_name: str) -> str | None:
        path = self._project_files.get(f"{window_name.lower()}.xml")
        if path is None or not path.is_file():
            return None
        try:
            return path.read_bytes().decode("cp950", "replace")
        except OSError:
            return None

    def read_project_bytes(self, filename: str) -> bytes | None:
        path = self._project_files.get(filename.lower())
        if path is None or not path.is_file():
            return None
        try:
            return path.read_bytes()
        except OSError:
            return None

    def read_violet_base_bytes(self, filename: str) -> bytes | None:
        key = filename.lower()
        if self._violet_zip is not None and key in self._zip_members:
            try:
                return self._violet_zip.read(self._zip_members[key])
            except (OSError, KeyError, zipfile.BadZipFile):
                pass
        disk = self._base_disk_files.get(key)
        if disk is not None and disk.is_file():
            try:
                return disk.read_bytes()
            except OSError:
                pass
        return None

    def texture(self, name: str) -> Any | None:
        key = name.lower()
        if key in self._texture_cache:
            return self._texture_cache[key]
        image = None
        proj_path = self._project_files.get(key)
        if proj_path is not None:
            image = _decode_image_path(proj_path)
        if image is None:
            disk_path = self._base_disk_files.get(key)
            if disk_path is not None:
                image = _decode_image_path(disk_path)
        if image is None and self._violet_zip is not None and key in self._zip_members:
            try:
                raw = self._violet_zip.read(self._zip_members[key])
                image = _decode_dds_bytes(raw) if key.endswith(".dds") else None
            except (OSError, KeyError, zipfile.BadZipFile):
                image = None
        self._texture_cache[key] = image
        return image

    def item_icon(self, icon_name: str) -> Any | None:
        if self._itemicon_dir is None:
            return None
        key = icon_name.lower()
        if key in self._icon_cache:
            return self._icon_cache[key]
        direct = self._itemicon_dir / f"{icon_name}.dds"
        path = direct if direct.is_file() else None
        if path is None and not self._itemicon_files:
            try:
                self._itemicon_files = {
                    entry.stem.lower(): entry
                    for entry in self._itemicon_dir.iterdir()
                    if entry.is_file() and entry.suffix.lower() == ".dds"
                }
            except OSError:
                self._itemicon_files = {}
        if path is None:
            path = self._itemicon_files.get(key)
        image = _decode_image_path(path) if path is not None else None
        if image is not None and image.size != (32, 32):
            from PIL import Image

            image = image.resize((32, 32), Image.LANCZOS)
        self._icon_cache[key] = image
        return image


def _build_slot_icons(store: _AssetStore, window_name: str) -> dict[str, Any]:
    slot_ids = _SLOT_IDS.get(window_name)
    if not slot_ids:
        return {}
    offset = _SLOT_ICON_OFFSET.get(window_name, 0)
    icons: dict[str, Any] = {}
    total = len(SAMPLE_ICON_NAMES)
    for idx, slot_id in enumerate(slot_ids):
        icon = store.item_icon(SAMPLE_ICON_NAMES[(offset + idx) % total])
        if icon is not None:
            icons[slot_id] = icon
    return icons


def _paste_portrait_behind_frame(
    canvas: Any,
    controls: list[Any],
    store: _AssetStore,
    portrait: Any,
    hint_rect: tuple[int, int, int, int],
    origin: tuple[int, int],
    frame_id: str = "2",
) -> None:
    """Coloca o retrato dentro do vão transparente da moldura (controle `frame_id`), se existir."""
    import numpy as np
    from PIL import Image, ImageFilter
    from . import theme_engine

    frame = next((c for c in controls if c.window_id == frame_id), None)
    if frame is None or not frame.states or not frame.texture:
        return
    tex = store.texture(frame.texture)
    if tex is None:
        return
    u_left, u_top, u_w, u_h = frame.states[0]
    if u_w <= 0 or u_h <= 0 or u_left < 0 or u_top < 0 or u_left + u_w > tex.width or u_top + u_h > tex.height:
        return
    cropped = tex.crop((u_left, u_top, u_left + u_w, u_top + u_h))
    alpha = np.asarray(cropped.getchannel("A"))
    fh_img, fw_img = alpha.shape

    fx, fy, fw, fh = hint_rect
    rel_x = fx - frame.rect[0]
    rel_y = fy - frame.rect[1]
    y0, y1 = max(rel_y - 6, 0), min(rel_y + fh + 6, fh_img)
    x0, x1 = max(rel_x - 6, 0), min(rel_x + fw + 6, fw_img)
    if x1 <= x0 or y1 <= y0:
        return

    hole_mask = np.zeros(alpha.shape, dtype=bool)
    hole_mask[y0:y1, x0:x1] = alpha[y0:y1, x0:x1] < 190
    if not hole_mask.any():
        return
    _, labels, stats = theme_engine.connected_components_4(hole_mask)
    cy = min(max(rel_y + fh // 2, 0), fh_img - 1)
    cx = min(max(rel_x + fw // 2, 0), fw_img - 1)
    near = labels[max(cy - 8, 0) : min(cy + 9, fh_img), max(cx - 8, 0) : min(cx + 9, fw_img)]
    positive = near[near > 0]
    if positive.size == 0:
        return
    label_id = int(np.bincount(positive).argmax())
    box_x, box_y, box_w, box_h, _area = stats[label_id]
    # Ignora se o "vão" for o exterior aberto da textura (toca a borda da peça ou é minúsculo/gigante).
    if box_w < 20 or box_h < 20 or box_w > 150 or box_h > 150:
        return
    if box_x <= x0 and box_x == 0 and box_y <= y0 and box_y == 0:
        return
    side = max(box_w, box_h) + 4
    resized = portrait.resize((side, side), Image.LANCZOS)

    ox, oy = origin
    frame_dx = frame.rect[0] - ox
    frame_dy = frame.rect[1] - oy
    px = frame_dx + box_x + box_w // 2 - side // 2
    py = frame_dy + box_y + box_h // 2 - side // 2

    mask = Image.new("L", canvas.size, 0)
    region_mask = Image.fromarray(((labels == label_id) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
    mask.paste(region_mask, (frame_dx, frame_dy))
    temp = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    temp.paste(resized, (px, py))
    canvas.paste(temp, (0, 0), mask)


def _render_window(
    store: _AssetStore,
    font: Any,
    window_name: str,
    *,
    texts: dict[str, str] | None = None,
    items: dict[str, Any] | None = None,
    bars: dict[str, float] | None = None,
    skip_ids: set[str] | None = None,
    only_ids: set[str] | None = None,
    portraits: dict[str, Any] | None = None,
    before_portrait: tuple[Any, tuple[int, int, int, int]] | None = None,
    free_texts: list[tuple[int, int, str, tuple[int, int, int, int]]] | None = None,
) -> tuple[Any | None, tuple[int, int]]:
    """Desenha uma janela a partir do XML do projeto e devolve (PIL.Image RGBA | None, (offset_x, offset_y))."""
    from PIL import Image, ImageDraw
    from . import ui_health as uh

    xml_text = store.read_project_xml(window_name)
    if xml_text is None:
        return None, (0, 0)
    controls = uh._controls(xml_text)
    if not controls:
        return None, (0, 0)

    texts = texts or {}
    items = items or {}
    bars = bars or {}
    skip_ids = skip_ids or set()
    portraits = portraits or {}
    free_texts = free_texts or []

    # Seleciona os controles ativos e calcula a área real necessária (suporta coords negativas ou deslocadas).
    active: list[tuple[Any, int, int, int, int]] = []
    min_x, min_y = 10**9, 10**9
    max_x, max_y = -(10**9), -(10**9)

    for ctrl in controls:
        cid = ctrl.window_id
        if cid in skip_ids or not ctrl.visible or (only_ids is not None and cid not in only_ids):
            continue
        x, y, w, h = ctrl.rect
        if ctrl.is_root:
            x = y = 0
        # Sem filtro `only_ids`, mantém o recorte seguro para ignorar controles fora da janela (como capa.py).
        if only_ids is None and (x < 0 or y < 0 or x >= 1600 or y >= 1100):
            continue
        if abs(x) > 3000 or abs(y) > 3000:
            continue
        draw_w = w
        draw_h = h
        if ctrl.states and (draw_w <= 0 or draw_h <= 0) and not ctrl.is_root:
            draw_w = ctrl.states[0][2]
            draw_h = ctrl.states[0][3]
        active.append((ctrl, x, y, w, h))
        min_x = min(min_x, x)
        min_y = min(min_y, y)
        max_x = max(max_x, x + max(draw_w, 32 if cid in items else 0))
        max_y = max(max_y, y + max(draw_h, 32 if cid in items else 0))

    if not active:
        return None, (0, 0)

    for fx, fy, _ft, _fc in free_texts:
        min_x = min(min_x, fx)
        min_y = min(min_y, fy - 12)
        max_x = max(max_x, fx + 320)
        max_y = max(max_y, fy + 16)

    pad = 80
    origin_x = min_x - pad if min_x < 0 or only_ids is not None else 0
    origin_y = min_y - pad if min_y < 0 or only_ids is not None else 0
    canvas_w = min(_MAX_WINDOW_CANVAS[0], max(1100 if only_ids is None else 200, max_x - origin_x + pad))
    canvas_h = min(_MAX_WINDOW_CANVAS[1], max(900 if only_ids is None else 120, max_y - origin_y + pad))
    if canvas_w <= 0 or canvas_h <= 0:
        return None, (0, 0)

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    if before_portrait is not None:
        portrait_img, hint_rect = before_portrait
        frame_id = "3" if only_ids == {"3"} else "2"
        _paste_portrait_behind_frame(canvas, controls, store, portrait_img, hint_rect, (origin_x, origin_y), frame_id)

    pending_texts: list[tuple[int, int, str, str, tuple[int, int, int, int], bool]] = []

    for ctrl, raw_x, raw_y, w, h in active:
        x = raw_x - origin_x
        y = raw_y - origin_y
        cid = ctrl.window_id
        snippet = xml_text[ctrl.start : ctrl.end]

        if ctrl.states and ctrl.texture and (w > 0 and h > 0 or not ctrl.is_root):
            u_left, u_top, u_w, u_h = ctrl.states[0]
            tex = store.texture(ctrl.texture)
            if tex is not None and u_w > 0 and u_h > 0:
                # O recorte pode começar fora da textura (fundo do Menu e da seleção de personagem):
                # o jogo deixa essa parte transparente, e o crop do Pillow faz o mesmo.
                if u_left < tex.width and u_top < tex.height and u_left + u_w > 0 and u_top + u_h > 0:
                    piece = tex.crop((u_left, u_top, u_left + u_w, u_top + u_h))
                    if w > 0 and h > 0 and (w, h) != piece.size:
                        piece = piece.resize((w, h), Image.NEAREST)
                    _safe_alpha_composite(canvas, piece, x, y)
                    if cid in bars:
                        match = _SOFFSET_RE.search(snippet)
                        if match:
                            ratio = max(0.0, min(1.0, bars[cid]))
                            sx = u_left + int(match.group(1))
                            sy = u_top + int(match.group(2))
                            bar_uv_w = round(u_w * ratio)
                            if bar_uv_w > 0 and 0 <= sx < tex.width and 0 <= sy < tex.height:
                                bar_crop = tex.crop((sx, sy, min(sx + bar_uv_w, tex.width), min(sy + u_h, tex.height)))
                                target_w = round(w * ratio) if w > 0 else bar_uv_w
                                target_h = h if h > 0 else u_h
                                if target_w > 0 and target_h > 0 and bar_crop.size != (target_w, target_h):
                                    bar_crop = bar_crop.resize((target_w, target_h), Image.NEAREST)
                                _safe_alpha_composite(canvas, bar_crop, x, y)

        if cid in portraits and w > 0 and h > 0:
            portrait_img = portraits[cid].resize((w, h), Image.LANCZOS)
            _safe_alpha_composite(canvas, portrait_img, x, y)

        if cid in items and items[cid] is not None:
            icon = items[cid]
            ix = x + (w - icon.width) // 2
            iy = y + (h - icon.height) // 2
            _safe_alpha_composite(canvas, icon, ix, iy)

        if cid in texts:
            color_match = _FONTCOLOR_RE.search(snippet)
            raw_color = int(color_match.group(1)) if color_match else 0xFFFFFF
            rgba = (raw_color & 255, (raw_color >> 8) & 255, (raw_color >> 16) & 255, 255)
            align_match = _TEXTALIGN_RE.search(snippet)
            align = int(align_match.group(1)) if align_match else 1
            is_button = ctrl.style in ("262144", "131072")
            if is_button or (w and align == 1):
                tx, ty, anchor = x + w // 2, y + h // 2, "mm"
            elif w and align == 2:
                tx, ty, anchor = x + w, y + h // 2, "rm"
            else:
                tx = x + 2 if w else x
                ty = y + h // 2
                anchor = ("lm", "mm", "rm")[align if not w else 0]
            outlined = not store.xml_outline or 'FontStyle="1"' in snippet
            pending_texts.append((tx, ty, anchor, texts[cid], rgba, outlined))

    for tx, ty, anchor, label_text, rgba, outlined in pending_texts:
        _draw_outlined_text(draw, font, tx, ty, label_text, rgba, anchor, outlined)

    for fx, fy, label_text, rgba in free_texts:
        _draw_outlined_text(draw, font, fx - origin_x, fy - origin_y, label_text.lstrip("#"), rgba, "lm")

    bbox = canvas.getbbox()
    if bbox is None:
        return None, (0, 0)
    store.offsets[window_name] = (bbox[0] + origin_x, bbox[1] + origin_y)
    return canvas.crop(bbox), store.offsets[window_name]


def _safe_alpha_composite(dest: Any, src: Any, x: int, y: int) -> None:
    """Compõe `src` em `dest` em `(x, y)`, recortando automaticamente nas bordas."""
    dw, dh = dest.size
    sw, sh = src.size
    left = max(0, x)
    top = max(0, y)
    right = min(dw, x + sw)
    bottom = min(dh, y + sh)
    if right <= left or bottom <= top:
        return
    if left == x and top == y and right - left == sw and bottom - top == sh:
        dest.alpha_composite(src, (x, y))
    else:
        clipped = src.crop((left - x, top - y, right - x, bottom - y))
        dest.alpha_composite(clipped, (left, top))


def _render_text_logo(name: str) -> Any:
    """Desenha o nome da UI em destaque com contorno quando `title.dds` é igual ao da base."""
    from PIL import Image, ImageDraw, ImageFilter

    title = (name or "UI").strip() or "UI"
    max_w, max_h = _LOGO_BOX
    words = title.split()
    lines = [title]
    if len(title) > 16 and len(words) >= 2:
        mid = len(words) // 2
        lines = [" ".join(words[:mid]), " ".join(words[mid:])]

    chosen_font = _load_ui_font(62, bold=True)
    for size in range(68, 22, -4):
        font = _load_ui_font(size, bold=True)
        widths = [font.getbbox(line)[2] - font.getbbox(line)[0] for line in lines]
        line_h = font.getbbox("Ag")[3] - font.getbbox("Ag")[1]
        total_h = line_h * len(lines) + max(0, len(lines) - 1) * 10
        if max(widths, default=0) <= max_w - 28 and total_h <= max_h - 28:
            chosen_font = font
            break

    canvas = Image.new("RGBA", (max_w + 40, max_h + 40), (0, 0, 0, 0))
    glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    draw = ImageDraw.Draw(canvas)
    stroke = max(3, round(getattr(chosen_font, "size", 42) / 11))
    line_box = chosen_font.getbbox("Ag")
    line_h = (line_box[3] - line_box[1]) + 10
    start_y = (canvas.height - line_h * len(lines)) // 2 + line_h // 2
    cx = canvas.width // 2

    for idx, line in enumerate(lines):
        ly = start_y + idx * line_h
        glow_draw.text((cx, ly + 3), line, font=chosen_font, fill=(0, 0, 0, 220), anchor="mm", stroke_width=stroke + 3, stroke_fill=(0, 0, 0, 220))
    canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(4)))

    for idx, line in enumerate(lines):
        ly = start_y + idx * line_h
        draw.text(
            (cx, ly),
            line,
            font=chosen_font,
            fill=(255, 244, 214, 255),
            anchor="mm",
            stroke_width=stroke,
            stroke_fill=(24, 18, 36, 255),
        )

    bbox = canvas.getbbox()
    if bbox is None:
        return Image.new("RGBA", (120, 48), (255, 255, 255, 255))
    return canvas.crop(bbox)


def _render_logo(store: _AssetStore, name: str) -> Any:
    """Usa `title.dds` do projeto se diferir da base Violet; senão desenha o nome com contorno."""
    from PIL import Image

    project_bytes = store.read_project_bytes("title.dds")
    base_bytes = store.read_violet_base_bytes("title.dds")
    if project_bytes is not None and (base_bytes is None or project_bytes != base_bytes):
        decoded = _decode_dds_bytes(project_bytes)
        if decoded is not None:
            bbox = decoded.getbbox()
            if bbox is not None:
                cropped = decoded.crop(bbox)
                # O título da base Violet (1619×700) vem esticado na horizontal dentro do DDS;
                # texturas quadradas (512×512) de UIs da comunidade já estão na proporção real.
                if decoded.width > decoded.height * 1.8:
                    ratio_w = max(1, round(cropped.width * 0.455))
                    ratio_h = max(1, round(cropped.height * 1.18))
                    aspect_fixed = cropped.resize((ratio_w, ratio_h), Image.LANCZOS)
                else:
                    aspect_fixed = cropped
                scale = min(_LOGO_BOX[0] / aspect_fixed.width, _LOGO_BOX[1] / aspect_fixed.height)
                return aspect_fixed.resize(
                    (max(1, round(aspect_fixed.width * scale)), max(1, round(aspect_fixed.height * scale))),
                    Image.LANCZOS,
                )
    return _render_text_logo(name)


def _render_all_elements(
    store: _AssetStore, name: str, wanted: tuple[str, ...] = ELEMENT_ORDER,
) -> list[_RenderedElement]:
    from PIL import Image as PILImage
    from . import ui_health as uh

    font = _load_ui_font(11)
    portraits = [_make_neutral_portrait(i) for i in range(3)]
    hud_bars = {"5100": 0.82, "5110": 0.70, "5120": 0.60, "3000": 0.55, "3010": 0.90}
    rendered: dict[str, Any] = {}

    def _safe_render(element_id: str, fn: Any) -> None:
        try:
            image = fn()
        except Exception:
            image = None
        if image is not None and image.width > 0 and image.height > 0:
            rendered[element_id] = image

    # BasicChar
    def _build_basic_char() -> Any | None:
        xml_text = store.read_project_xml("BasicChar")
        if xml_text is None:
            return None
        ctrls = {c.window_id: c for c in uh._controls(xml_text)}
        c2 = ctrls.get("2")
        texts = {"5000": "100", "5010": "Jogador", "5060": "325472/396472", "5070": "54274/77534"}
        plate_ids = {"2", "4", "5000", "5010", "5060", "5070", "5100", "5110", "5120"}
        if "3" in ctrls and "4" in ctrls and ctrls["4"].rect[1] > 200:
            # Placa embaixo da tela: na capa, ela fica ao lado da foto em vez de esticar a peça.
            photo, _ = _render_window(
                store, font, "BasicChar", only_ids={"3"}, before_portrait=(portraits[0], (23, 7, 76, 76)),
            )
            plate, _ = _render_window(store, font, "BasicChar", texts=texts, only_ids=plate_ids, bars=hud_bars)
            if photo is not None and plate is not None:
                joined = PILImage.new("RGBA", (photo.width + 8 + plate.width, max(photo.height, plate.height)))
                joined.alpha_composite(photo, (0, 0))
                joined.alpha_composite(plate, (photo.width + 8, joined.height - plate.height))
                return joined
        before = (portraits[0], (c2.rect[0] + 23, c2.rect[1] + 7, 76, 76)) if c2 is not None else None
        img, _ = _render_window(
            store, font, "BasicChar", texts=texts, only_ids=plate_ids, bars=hud_bars, before_portrait=before,
        )
        return img

    # Target
    def _build_target() -> Any | None:
        xml_text = store.read_project_xml("Target")
        if xml_text is None:
            return None
        ctrls = {c.window_id: c for c in uh._controls(xml_text)}
        c2 = ctrls.get("2")
        # Num modelo do Estúdio o corpo pode começar antes da foto, que o jogo desenha sempre no mesmo lugar.
        ours = c2 is not None and (c2.texture or "").lower().startswith("uiobj-alvo-")
        corner = (21, 9) if ours else (c2.rect[0] + 5, c2.rect[1] + 9) if c2 is not None else (0, 0)
        before = (portraits[1], (*corner, 66, 66)) if c2 is not None else None
        img, _ = _render_window(
            store,
            font,
            "Target",
            texts={"2000": "Alvo", "2020": "100", "3100": "218060/396472", "3200": "69780/77534"},
            only_ids={"2", "2000", "2020", "3100", "3200", "3000", "3010"},
            bars=hud_bars,
            before_portrait=before,
        )
        return img

    # SelectCharacterWnd
    def _build_select_char() -> Any | None:
        img, _ = _render_window(
            store,
            font,
            "SelectCharacterWnd",
            texts={
                "5000": "Servidor",
                "101": "Personagem 1", "102": "Druida", "103": "100", "104": "Kaslow",
                "201": "Personagem 2", "202": "Destruidor", "203": "100", "204": "Kaslow",
                "301": "Personagem 3", "302": "Mago", "303": "100", "304": "Kaslow",
                "305": "1/4",
            },
            skip_ids={"400", "500", "600", "700", "800", "900", "4000", "4100", "410", "411", "412"},
            portraits={"110": portraits[0], "210": portraits[1], "310": portraits[2]},
        )
        return img

    # SelfEquipment
    def _build_self_equipment() -> Any | None:
        texts = {"4001": "Personagem - Druida 100", "2002": "Equip.", "2001": "Fantasia"}
        texts.update({str(10000 + idx): val for idx, val in enumerate(_EQUIP_VALUES)})
        texts.update({str(20000 + idx): lbl for idx, lbl in enumerate(_EQUIP_LABELS)})
        texts.update({str(30014 + idx): res for idx, res in enumerate(_EQUIP_RESISTS)})
        img, _ = _render_window(
            store,
            font,
            "SelfEquipment",
            texts=texts,
            items=_build_slot_icons(store, "SelfEquipment"),
        )
        return img

    # OptimizeRecommendedEvents
    def _build_events() -> Any | None:
        skip = {"11002", *(str(i) for i in range(50000, 50010)), *(str(i) for i in range(51000, 51010))}
        free = [
            (274, 88 + idx * 18, line, (255, 255, 0, 255) if line.startswith("#") else (255, 255, 255, 255))
            for idx, line in enumerate(_EVENT_DESCRIPTION)
        ]
        free.append((490, 232, "1/1", (255, 255, 255, 255)))
        img, _ = _render_window(
            store,
            font,
            "OptimizeRecommendedEvents",
            texts={
                "30000": "Lista de Eventos Recomendados",
                "21000": "Eventos", "21001": "Atividades", "21003": "Runway", "21002": "R.D.",
                "31000": "Hoje", "31001": "Dia", "30001": "Recompensa", "30002": "Evento",
                "32000": "Conclusão:", "32001": "16%", "20007": "Reiniciar o Evento",
                "33000": "Contagem de Almas Estrelas", "33001": "7", "33002": "pedaços",
                "20004": "Fechar", "20006": "Resgatar", "20005": "Comprar",
            },
            items=_build_slot_icons(store, "OptimizeRecommendedEvents"),
            skip_ids=skip,
            free_texts=free,
        )
        if img is None:
            return None
        stars_tex = store.texture("uiobj12.dds")
        if stars_tex is not None and stars_tex.width >= 1582 and stars_tex.height >= 474:
            for k in range(10):
                sx = 1565 if k < 4 else 1549
                sy = 441 if k != 3 else 457
                star = stars_tex.crop((sx, sy, sx + 17, sy + 17))
                _safe_alpha_composite(img, star, 53 + 17 * k, 346)
        ring_tex = store.texture("uiobj06.dds")
        if ring_tex is not None and ring_tex.width >= 627 and ring_tex.height >= 290:
            ring = ring_tex.crop((595, 258, 627, 290))
            for rx, ry in ((76, 103), (113, 148), (76, 193)):
                _safe_alpha_composite(img, ring, rx, ry)
        return img

    # ElfLotteryList
    def _build_alchemy() -> Any | None:
        texts = {
            "1000": "Resultado da Alquimia",
            "3010": "Alq-N", "3020": "Alq-M", "3060": "Alq-S",
            "1010": "Todas as alquimias do jogo são elegíveis para ganhar o prêmio.",
            "1040": "Uma compra ou participação não garante um item específico",
            "1020": "Adoram", "1030": "Floresta", "3040": "Fechar",
        }
        texts.update({str(1110 + 10 * idx): f"Rodada{idx + 1}" for idx in range(5)})
        img, _ = _render_window(
            store,
            font,
            "ElfLotteryList",
            texts=texts,
            items=_build_slot_icons(store, "ElfLotteryList"),
        )
        return img

    # ItemMallHot
    def _build_mall() -> Any | None:
        xml_text = store.read_project_xml("ItemMallHot")
        if xml_text is None:
            return None
        skip = {f"{prefix}12" for prefix in (16, 17, 18)}
        skip.update(c.window_id for c in uh._controls(xml_text) if _MALL_SKIP_RE.fullmatch(c.window_id))
        texts = {
            "9100": "Loja de Itens", "9": "Oferta", "5001": "Popular", "5009": "Barros",
            "5002": "Experiência", "5003": "Utilidade", "5004": "Fabricação", "5005": "Melhoria",
            "5006": "Fantasias", "5007": "Montarias", "5008": "Sprite",
            "301": "Loja de Itens", "302": "Loja de Bônus", "411": "0", "412": "39579",
            "203": "1/1", "204": "Resgatar", "205": "Site", "206": "Pegar tudo",
        }
        for idx in range(len(_MALL_NAMES)):
            texts[str(2501 + idx)] = _MALL_NAMES[idx]
            texts[str(2001 + idx)] = _MALL_PRICES[idx]
            texts[str(1801 + idx)] = "Detalhes"
            texts[str(1701 + idx)] = "Enviar"
            texts[str(1601 + idx)] = "Comprar"
        for idx in range(len(_MALL_OFFERS)):
            texts[str(2551 + idx)] = _MALL_OFFERS[idx]
            texts[str(2051 + idx)] = _MALL_OFFER_PRICES[idx]
            texts[str(1651 + idx)] = "Comprar"
        img, _ = _render_window(
            store,
            font,
            "ItemMallHot",
            texts=texts,
            items=_build_slot_icons(store, "ItemMallHot"),
            skip_ids=skip,
        )
        return img

    # Inventory (sempre vazia)
    def _build_inventory() -> Any | None:
        img, _ = _render_window(
            store,
            font,
            "Inventory",
            texts={"4001": "26685", "4002": "55", "4003": "41", "4004": "Mochila", "5002": "Fechar", "7000": "Organizar"},
        )
        return img

    # ElfInventory (sempre vazia)
    def _build_elf_inventory() -> Any | None:
        img, _ = _render_window(
            store,
            font,
            "ElfInventory",
            texts={"6000": "Mochila do Sprite", "7000": "Fechar"},
        )
        return img

    # Menu
    def _build_menu() -> Any | None:
        img, _ = _render_window(
            store,
            font,
            "Menu",
            items=_build_slot_icons(store, "Menu"),
            skip_ids={"4100"},
        )
        return img

    builders = {
        "BasicChar": _build_basic_char,
        "Target": _build_target,
        "SelectCharacterWnd": _build_select_char,
        "SelfEquipment": _build_self_equipment,
        "OptimizeRecommendedEvents": _build_events,
        "ElfLotteryList": _build_alchemy,
        "ItemMallHot": _build_mall,
        "Inventory": _build_inventory,
        "ElfInventory": _build_elf_inventory,
        "Menu": _build_menu,
        "logo": lambda: _render_logo(store, name),
    }

    for element_id in wanted:
        _safe_render(element_id, builders[element_id])

    return [
        _RenderedElement(element_id, ELEMENT_LABELS[element_id], rendered[element_id])
        for element_id in ELEMENT_ORDER
        if element_id in rendered
    ]


def _preferred_position(element_id: str, w: int, h: int) -> tuple[int, int]:
    """Posição de partida baseada no `LUGAR` de referência, usando o tamanho real (w, h)."""
    if element_id == "BasicChar":
        return (18, 12)
    if element_id == "Target":
        return (480, 12)
    if element_id == "logo":
        return (1488 - w // 2, 8 + (196 - h) // 2)
    if element_id == "SelectCharacterWnd":
        return (18, 114)
    if element_id == "SelfEquipment":
        return (269 + (440 - w) // 2, 114)
    if element_id == "OptimizeRecommendedEvents":
        return (723, 114)
    if element_id == "ElfLotteryList":
        return (1273 + (412 - w) // 2, 224)
    if element_id == "ItemMallHot":
        return (18, 562)
    if element_id == "Inventory":
        return (822, 562)
    if element_id == "ElfInventory":
        return (822, 738)
    if element_id == "Menu":
        return ((SCENE_WIDTH - w) // 2, SCENE_HEIGHT - h - _MARGIN)
    return (_MARGIN, _MARGIN)


def _clamp_to_scene(x: int, y: int, w: int, h: int, margin: int = _MARGIN) -> tuple[int, int]:
    max_x = max(0, SCENE_WIDTH - w)
    max_y = max(0, SCENE_HEIGHT - h)
    lo_x = min(margin, max_x)
    hi_x = max(lo_x, max_x - margin)
    lo_y = min(margin, max_y)
    hi_y = max(lo_y, max_y - margin)
    return (max(lo_x, min(x, hi_x)), max(lo_y, min(y, hi_y)))


def _overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int], gap: int = 0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw + gap and ax + aw + gap > bx and ay < by + bh + gap and ay + ah + gap > by


def _fits_scene(rect: tuple[int, int, int, int]) -> bool:
    x, y, w, h = rect
    return x >= 0 and y >= 0 and x + w <= SCENE_WIDTH and y + h <= SCENE_HEIGHT


def _try_place_at_scale(
    elements: list[_RenderedElement],
    scale: float,
    gap: int,
) -> tuple[dict[str, tuple[int, int, int, int, bool]], int]:
    """Tenta acomodar os elementos na escala `scale` sem sobreposição nem cortes."""
    sizes: dict[str, tuple[int, int]] = {}
    for el in elements:
        sw = max(1, round(el.image.width * scale))
        sh = max(1, round(el.image.height * scale))
        # Se um único elemento for maior que a cena, reduz só esse para caber dentro da cena.
        cap_w = SCENE_WIDTH - 2 * _MARGIN
        cap_h = SCENE_HEIGHT - 2 * _MARGIN
        if sw > cap_w or sh > cap_h:
            fit = min(cap_w / sw, cap_h / sh)
            sw = max(1, round(sw * fit))
            sh = max(1, round(sh * fit))
        sizes[el.element_id] = (sw, sh)

    # Caminho rápido: se o LUGAR direto já cabe sem sobrepor nada, mantém a composição original.
    direct: dict[str, tuple[int, int, int, int]] = {}
    direct_ok = True
    for el in elements:
        sw, sh = sizes[el.element_id]
        px, py = _clamp_to_scene(*_preferred_position(el.element_id, sw, sh), sw, sh)
        rect = (px, py, sw, sh)
        if not _fits_scene(rect) or any(_overlaps(rect, other, gap=0) for other in direct.values()):
            direct_ok = False
            break
        direct[el.element_id] = rect
    if direct_ok:
        return {eid: (*rect, True) for eid, rect in direct.items()}, len(elements)

    # Caso geral: posiciona por prioridade buscando o ponto livre mais próximo do alvo.
    by_id = {el.element_id: el for el in elements}
    ordered_ids = [eid for eid in _LAYOUT_PRIORITY if eid in by_id] + [
        el.element_id for el in elements if el.element_id not in _LAYOUT_PRIORITY
    ]
    placed_rects: list[tuple[int, int, int, int]] = []
    result: dict[str, tuple[int, int, int, int, bool]] = {}
    visible_count = 0

    for eid in ordered_ids:
        sw, sh = sizes[eid]
        pref_x, pref_y = _clamp_to_scene(*_preferred_position(eid, sw, sh), sw, sh)
        pref_rect = (pref_x, pref_y, sw, sh)
        if _fits_scene(pref_rect) and not any(_overlaps(pref_rect, r, gap=gap) for r in placed_rects):
            placed_rects.append(pref_rect)
            result[eid] = (*pref_rect, True)
            visible_count += 1
            continue

        xs = {_MARGIN, SCENE_WIDTH - _MARGIN - sw, pref_x}
        ys = {_MARGIN, SCENE_HEIGHT - _MARGIN - sh, pref_y}
        for rx, ry, rw, rh in placed_rects:
            xs.update((rx, rx + rw + gap, rx - sw - gap))
            ys.update((ry, ry + rh + gap, ry - sh - gap))

        best: tuple[int, int, int] | None = None  # (dist2, x, y)
        for cx in xs:
            if cx < 0 or cx + sw > SCENE_WIDTH:
                continue
            dx = cx - pref_x
            for cy in ys:
                if cy < 0 or cy + sh > SCENE_HEIGHT:
                    continue
                cand = (cx, cy, sw, sh)
                if any(_overlaps(cand, r, gap=gap) for r in placed_rects):
                    continue
                dy = cy - pref_y
                score = dx * dx + dy * dy
                if best is None or score < best[0]:
                    best = (score, cx, cy)

        if best is not None:
            rect = (best[1], best[2], sw, sh)
            placed_rects.append(rect)
            result[eid] = (*rect, True)
            visible_count += 1
        else:
            result[eid] = (pref_x, pref_y, sw, sh, False)

    return result, visible_count


def _layout_elements(elements: list[_RenderedElement]) -> dict[str, tuple[int, int, int, int, bool]]:
    """Escolhe escala e posições iniciais: nenhum corte, nenhuma sobreposição entre visíveis."""
    if not elements:
        return {}

    scales = (1.0, 0.94, 0.88, 0.82, 0.76, 0.70, 0.64)
    best_layout: dict[str, tuple[int, int, int, int, bool]] | None = None
    best_visible = -1

    for scale in scales:
        for gap in (_GAP, 2):
            layout, count = _try_place_at_scale(elements, scale, gap)
            if count == len(elements):
                return layout
            if count > best_visible:
                best_visible = count
                best_layout = layout

    assert best_layout is not None
    return best_layout


def _encode_png_data_url(image: Any) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=1)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _encode_background_data_url() -> str:
    from PIL import Image

    if _BACKGROUND_PATH.is_file():
        raw = _BACKGROUND_PATH.read_bytes()
        try:
            with Image.open(io.BytesIO(raw)) as img:
                if img.size == SCENE_SIZE and img.format == "JPEG":
                    return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
                resized = img.convert("RGB").resize(SCENE_SIZE, Image.LANCZOS)
                out = io.BytesIO()
                resized.save(out, format="JPEG", quality=90)
                return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")
        except Exception:
            pass
    fallback = Image.new("RGB", SCENE_SIZE, (16, 18, 28))
    out = io.BytesIO()
    fallback.save(out, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def build(project: Project, name: str | None = None) -> dict[str, Any]:
    """Monta a cena da capa automática para `project`."""
    from PIL import Image

    display_name = (name or project.name or "UI").strip() or "UI"
    store = _AssetStore(project)
    try:
        rendered = _render_all_elements(store, display_name)
    finally:
        store.close()

    layout = _layout_elements(rendered)
    elements: list[dict[str, Any]] = []
    for item in rendered:
        x, y, w, h, visible = layout[item.element_id]
        image = item.image
        if image.size != (w, h):
            image = image.resize((w, h), Image.LANCZOS)
        elements.append({
            "id": item.element_id,
            "label": item.label,
            "image": _encode_png_data_url(image),
            "x": int(x),
            "y": int(y),
            "w": int(w),
            "h": int(h),
            "visible": bool(visible),
        })

    return {
        "size": [SCENE_WIDTH, SCENE_HEIGHT],
        "background": _encode_background_data_url(),
        "elements": elements,
    }
