"""Do desenho de um modelo para a textura e a posição de cada controle do jogo."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json

from PIL import Image

from ..receita import normalizar
from .base import ALVO, EMBAIXO, FOTO, FOTO_ALVO, REGISTROS, Modelo, cores

LARGURA = 1024
PLACA_EMBAIXO = "4"  # com a placa embaixo, o controle 2 vira a área do clique (hud_layout)
VAZIO = "vazio"  # recorte transparente, para a peça que só recebe o clique
FORA = 10000  # fora de qualquer tela: é assim que se esconde o que o jogo insiste em mostrar


@dataclass(frozen=True)
class Montado:
    textura: Image.Image
    tamanho: tuple[int, int]
    modelo: Modelo
    recortes: dict[str, tuple[int, int, int, int]]
    # controle -> {"at": (x, y)[, "crop": recorte, "offset": passo até a versão cheia, "size": (l, a)]}
    controles: dict[str, dict]


def arquivo(onde: str, id: str) -> str:
    return f"uiobj-{'alvo' if onde == ALVO else 'placa'}-{'b-' if onde == EMBAIXO else ''}{id}.dds"


def _textura(modelo: Modelo) -> tuple[Image.Image, dict[str, tuple[int, int, int, int]]]:
    """Empilha as peças. Cada barra leva a cheia logo abaixo da vazia, com 1 px de folga."""
    pares = [("corpo", modelo.corpo, None)] + ([("moldura", modelo.moldura, None)] if modelo.moldura else [])
    pares.append((VAZIO, Image.new("RGBA", (8, 8)), None))
    pares += [(nome, b.vazia, b.cheia) for nome, b in modelo.barras.items()]
    recortes, x, y, linha = {}, 0, 0, 0
    lugares = []
    for nome, im, cheia in sorted(pares, key=lambda p: -(p[1].height*(2 if p[2] else 1))):
        alto = im.height*2+1 if cheia else im.height
        if cheia is not None and cheia.size != im.size:
            raise ValueError(f"{nome}: a barra vazia e a cheia precisam do mesmo tamanho")
        if x+im.width > LARGURA:
            x, y, linha = 0, y+linha+2, 0
        recortes[nome] = (x, y, im.width, im.height)
        lugares.append((im, (x, y)))
        if cheia is not None:
            lugares.append((cheia, (x, y+im.height+1)))
        x, linha = x+im.width+2, max(linha, alto)
    altura = 64
    while altura < y+linha:
        altura *= 2
    textura = Image.new("RGBA", (LARGURA, altura))
    for im, em in lugares:
        textura.paste(im.convert("RGBA"), em)
    return textura, recortes


def _placa(m: Modelo, rec: dict, embaixo: bool) -> dict[str, dict]:
    w, h = m.corpo.size
    barra = lambda nome: {"at": (m.barras[nome].x, m.barras[nome].y), "crop": rec[nome], "offset": (0, rec[nome][3]+1)}  # noqa: E731
    i = m.icones
    cx, cy = (m.barras["cargas"].x, m.barras["cargas"].y) if "cargas" in m.barras else (FORA, FORA)
    s: dict[str, dict] = {
        PLACA_EMBAIXO if embaixo else "2": {"at": (0, 0), "crop": rec["corpo"]}, "5100": barra("hp"), "5110": barra("mp"),
        "5120": barra("cargas") if "cargas" in m.barras else {"at": (FORA, FORA)},
        "5000": {"at": m.textos["nivel"]}, "5010": {"at": m.textos["nome"]},
        "5060": {"at": m.textos["hp"]}, "5070": {"at": m.textos["mp"]},
        # A outra barra do mesmo lugar das cargas (o jogo mostra uma ou outra).
        "5131": {"at": (cx, cy+3)}, "5130": {"at": (cx+6, cy+3)}, "5132": {"at": (cx+9, cy+3)},
        "1000": {"at": i.get("lider", (w-24, h-18))},
        "4020": {"at": i.get("estado", (w-42, h-18))}, "4030": {"at": i.get("estado", (w-42, h-18))},
        "4010": {"at": i.get("elemento", (w-60, h-18))}, "4011": {"at": i.get("asas", (w-82, h-20))},
    }
    if m.buffs:
        x, y, passo = m.buffs
        s |= {str(8000+100*r+k+1): {"at": (x+passo*k, y+passo*r)} for r in (0, 1) for k in range(10)}
    else:
        s |= {str(8000+100*r+k+1): {"at": (FORA+40*k, 90+40*r), "fixo": True} for r in (0, 1) for k in range(10)}
    # Junto da foto, no canto da tela: com a placa embaixo eles não descem.
    lado = m.moldura_em[0]+m.moldura.width+3 if embaixo and m.moldura else w+3
    px, py = i.get("pet", (lado, 1))
    vx, vy = i.get("vip", (lado, 38))
    fixo = {
        "9000": (px, py), "9050": (px+51, py+12), "9010": (px+5, py+24), "9060": (px+51, py+27),
        "10000": i.get("extra", (lado+22, 38)),
        "8300": (vx, vy), "8301": (vx, vy), "8200": (vx, vy+18), "8202": (vx, vy+18), "8201": (vx, vy+36), "8203": (vx, vy+36),
    }
    s |= {k: {"at": v, "fixo": True} for k, v in fixo.items()}
    if embaixo and m.moldura:
        s["3"] = {"at": m.moldura_em, "crop": rec["moldura"], "fixo": True}
    return s


def _alvo(m: Modelo, rec: dict) -> dict[str, dict]:
    ox, oy = m.corpo_em
    w, h = m.corpo.size
    p = lambda x, y: (x+ox, y+oy)  # noqa: E731
    i, t = m.icones, m.textos
    s: dict[str, dict] = {
        "2": {"at": (ox, oy), "crop": rec["corpo"]}, "3": {"at": (FORA, 0)},
        "2020": {"at": p(*t["nivel"])}, "2000": {"at": p(*t["nome"])}, "3100": {"at": p(*t["hp"])}, "3200": {"at": p(*t["mp"])},
        "2010": {"at": p(w//2, h+8)},
        "4010": {"at": p(*i.get("elemento", (w-18, h+2)))}, "4011": {"at": p(*i.get("asas", (w-40, h)))},
        "4000": {"at": p(*i.get("estado", (w-58, h+2)))},
    }
    for controle, nome in (("3000", "hp"), ("3010", "mp"), ("3020", "terceira")):
        b = m.barras.get(nome)
        s[controle] = {"at": p(b.x, b.y), "crop": rec[nome], "offset": (0, rec[nome][3]+1)} if b else {"at": (FORA, 0)}
    s["3300"] = {"at": p(*t["terceira"])} if "terceira" in t else {"at": (FORA, 0)}
    # Os buffs do alvo o jogo põe a partir do 1020: (x + 16k, y + 8).
    bx, by, _ = m.buffs or (72, h, 16)
    s["1020"] = {"at": p(bx, by-8)}
    s |= {str(9000+k): {"at": p(bx+17*k, by+18)} for k in range(4)}
    return s


@lru_cache(48)
def _montar(onde: str, id: str, chave: str) -> Montado:
    m = REGISTROS[(onde, id)].desenhar(cores(json.loads(chave)))
    textura, rec = _textura(m)
    controles = _alvo(m, rec) if onde == ALVO else _placa(m, rec, onde == EMBAIXO)
    return Montado(textura, m.corpo.size, m, rec, controles)


def montar(onde: str, id: str, recipe: object) -> Montado:
    r = normalizar(recipe)
    # Só o que `cores()` lê: mexer na trama ou nos slots não redesenha os modelos.
    return _montar(onde, id, json.dumps({k: r[k] for k in r if k not in ("images", "pattern")}, sort_keys=True))


def miniatura(onde: str, id: str, recipe: object, foto: Image.Image | None = None) -> Image.Image:
    """O modelo montado, sem textos, para a pessoa escolher."""
    d = montar(onde, id, recipe)
    m = d.modelo
    w, h = d.tamanho
    im = Image.new("RGBA", (w, h))
    if foto is not None and onde != EMBAIXO:
        x, y, l, a = FOTO if onde != ALVO else (FOTO_ALVO[0]-m.corpo_em[0], FOTO_ALVO[1]-m.corpo_em[1], *FOTO_ALVO[2:])
        im.paste(foto.resize((l, a)), (x, y))
    im.alpha_composite(m.corpo)
    for nome, b in m.barras.items():
        im.alpha_composite(b.vazia, (b.x, b.y))
        parte = {"hp": .82, "mp": .7, "cargas": .6}.get(nome, .5)
        im.alpha_composite(b.cheia.crop((0, 0, round(b.cheia.width*parte), b.cheia.height)), (b.x, b.y))
    return im
