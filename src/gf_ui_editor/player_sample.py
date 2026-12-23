"""Personagem de exemplo nas janelas que o jogo preenche com dados do jogador.

Nick, nível, HP/MP e os ícones de classe e reencarnação não estão no XML: o cliente os
escreve pelo código (CMiniInfo, MiniInfo.cpp, para o BasicChar.xml). Mostrar um valor
de exemplo ajuda a reservar o espaço certo ao mexer no layout.

Fonte no GrandFantasia.exe:
- FUN_008817c0 escreve o nível no 5000, o nick no 5010 e "%d/%d" de HP e MP no 5060 e 5070;
  põe o ícone da classe no 4010 (FUN_006e6700: um quadro de 16px do main.dds por classe)
  e o de reencarnação no 4011 (main.dds, x = 205 + 24 x reencarnações, y = 511, 20x20).
- CCreateCharacterWnd (FUN_009c19f0) limita a caixa do nome (elemento 6000) a 12 caracteres.

Os preços e o dinheiro também vêm do código, sempre em três textos: ouro, prata e bronze.
O número termina no WindowLeft do controle (TextAlign 2) e fica centralizado no WindowTop.

Nos campos em que o jogador digita o dinheiro o texto começa na esquerda. No correio
(CMailSendWnd, FUN_0076ebb0) o ouro aceita 6 dígitos e até 999999; prata e bronze, 2 e até 99.
Se o texto não cabe na largura, o CEdit rola (FUN_00a18e20) e esconde os primeiros dígitos:
o valor continua inteiro, mas só o fim aparece.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .xml_document import UIElement

NICK_MAX_LENGTH = 12
SAMPLE_NICK = "StarzynhoBR3"  # 12 caracteres: o maior nick que a criação de personagem aceita

# arquivo -> WindowID -> texto
SAMPLE_TEXTS: dict[str, dict[str, str]] = {
    "basicchar.xml": {
        "5000": "100",
        "5010": SAMPLE_NICK,
        "5060": "9999999/9999999",
        "5070": "999999/999999",
    },
    # CTargetWnd (FUN_00885b70): nível no 2020, "%d/%d" de HP e MP no 3100 e 3200. O nome
    # vai no 2000, o único texto do quadro de cima que o código não preenche com número.
    "target.xml": {
        "2000": SAMPLE_NICK,
        "2020": "100",
        "3100": "9999999/9999999",
        "3200": "999999/999999",
    },
}

SAMPLE_COINS = ("999999", "99", "99")  # prata e bronze viram a moeda de cima ao passar de 99


def _rows(first: int, last: int, step: int = 10) -> tuple[tuple[int, int, int], ...]:
    return tuple((gold, gold + 1, gold + 2) for gold in range(first, last + 1, step))


# arquivo -> (ouro, prata, bronze) de cada linha. Iguais nas UIs Violet e Black e nas da
# comunidade; os da casa de leilão, que a Violet não tem, vêm só das da comunidade.
_COINS: dict[str, tuple[tuple[int, int, int], ...]] = {
    "auctionbuy.xml": ((3310, 3311, 3312), *_rows(3500, 3560), *_rows(5510, 5570)),
    "auctionsell.xml": ((3310, 3311, 3312), *_rows(3500, 3570), *_rows(5500, 5570), (3700, 3701, 3702)),
    "buybacklist.xml": _rows(2100, 2200),
    "carvingwnd.xml": ((3010, 3020, 3030),),
    "combine.xml": ((3010, 3020, 3030),),
    "cook.xml": ((22000, 22001, 22002),),
    "crystalcombo.xml": ((3001, 3002, 3003),),
    "elfcollect.xml": ((2005, 2006, 2007),),
    "elfdecompose.xml": ((2007, 2008, 2009),),
    "elfsend.xml": ((2060, 2070, 2080),),
    "elftrain.xml": ((2005, 2006, 2007),),
    "elftrainsend.xml": ((2060, 2070, 2080),),
    "elfwork.xml": ((2005, 2006, 2007),),
    "fellowship_familyaffairs.xml": ((24, 25, 26),),
    "inventory.xml": ((4001, 4002, 4003),),
    "mailread.xml": ((3200, 3201, 3202),),
    "mailsend.xml": ((3100, 3101, 3102),),
    "newstarcombo.xml": ((3001, 3002, 3003),),
    "runerecombo.xml": ((3001, 3002, 3003),),
    "shop.xml": _rows(2100, 2200),
    "spellstorage.xml": _rows(2100, 2200),
    "starcombo.xml": ((3001, 3002, 3003),),
    "starshop.xml": _rows(11020, 13020, 1000),
    "strengthen.xml": ((3010, 3020, 3030),),
    "transport.xml": ((3070, 3050, 3060),),
}
# Campos de digitar o dinheiro, na mesma ordem.
_COIN_FIELDS: dict[str, tuple[tuple[int, int, int], ...]] = {
    "auctionsell.xml": ((6110, 6111, 6112),),
    "elfbet.xml": ((5101, 5102, 5103),),
    "mailsend.xml": ((3200, 3201, 3202),),
    "tradeui.xml": ((5002, 5003, 5004), (5102, 5103, 5104)),
}
DIGIT_WIDTH = 6  # Arial 8 do jogo
for _name, _coin_rows in (*_COINS.items(), *_COIN_FIELDS.items()):
    SAMPLE_TEXTS.setdefault(_name, {}).update(
        (str(window_id), text) for row in _coin_rows for window_id, text in zip(row, SAMPLE_COINS)
    )

# arquivo -> WindowID -> (textura, (x, y, largura, altura))
SAMPLE_ICONS: dict[str, dict[str, tuple[str, tuple[int, int, int, int]]]] = {
    "basicchar.xml": {
        "4010": ("main.dds", (812, 149, 16, 16)),  # classe 0 (Novato)
        "4011": ("main.dds", (229, 511, 20, 20)),  # 1 reencarnação
    },
    # CTargetWnd liga os mesmos 4010/4011 (FUN_00884d50) e põe os mesmos ícones.
    "target.xml": {
        "4010": ("main.dds", (812, 149, 16, 16)),
        "4011": ("main.dds", (229, 511, 20, 20)),
    },
}


def sample_text(xml_name: str, window_id: str) -> str:
    return SAMPLE_TEXTS.get(xml_name.lower(), {}).get(window_id, "")


def field_text(text: str, width: int, outline: bool = False) -> str:
    """O que aparece num campo de digitar: o jogo rola o texto e mostra só o fim que cabe."""
    room = max(width, 0) // (DIGIT_WIDTH + outline)
    return text[-room:] if room else ""


def element_sample(xml_name: str, element: UIElement) -> str:
    """Amostra do controle como o jogo a mostra, já cortada nos campos de digitar."""
    text = sample_text(xml_name, element.window_id)
    if text and element.kind == "text_field" and text.isdigit():
        return field_text(text, element.width, element.text_props.get("FontStyle") == "1")
    return text


def sample_icon(xml_name: str, window_id: str) -> tuple[str, tuple[int, int, int, int]] | None:
    return SAMPLE_ICONS.get(xml_name.lower(), {}).get(window_id)


def has_sample(xml_name: str) -> bool:
    name = xml_name.lower()
    return name in SAMPLE_TEXTS or name in SAMPLE_ICONS
