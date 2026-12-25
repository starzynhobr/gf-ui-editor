"""Modelos da tela C (SelfEquipment): slots em duas colunas em volta de uma cena, nas cores do tema.

`desenhar` devolve a textura inteira: a janela em (0, 0) e o painel da aba Visual em `VISUAL`.
As posições dos controles ficam em `posicoes`; quem escreve o XML é `components.py`.
"""
from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from math import cos, pi, sin
import random
import zipfile

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .modelos.base import Cores, cores, luz, mix
from .modelos.traco import BRANCO, PRETO, degrade, mascara, pintar, poligono

ARQUIVO = "uiobj-personagem-{}.dds"
TAMANHO = (1024, 512)
JANELA = (440, 352)
CENA = (110, 46, 330, 296)  # o miolo entre os atributos: é também o painel da aba Visual
VISUAL = (460, 0, 220, 250)
COLUNAS, LINHAS = (8, 337), (48, 131, 214)
ATRIBUTOS = 30
_LADOS = (116, 292)


def _slots(esquerda: tuple[int, ...], direita: tuple[int, ...]) -> dict[int, tuple[int, int]]:
    return {i: (x, 50+35*k) for x, ids in zip(_LADOS, (esquerda, direita)) for k, i in enumerate(ids)}


EQUIPAMENTO = _slots((3100, 3001, 3002, 3004, 3007, 3010, 3011), (3101, 3003, 3005, 3006, 3008, 3013, 3012))
ROUPA = _slots((5007, 5001, 5006, 5003, 5012, 5010), (5008, 5002, 5005, 5004, 5009, 5011))
# Onde está o ícone de cada slot na uiobj-charsheet.dds da Violet (32x32).
_ICONES = {
    3001: (553, 76), 3002: (553, 126), 3003: (553, 175), 3005: (553, 237), 3004: (505, 112), 3006: (601, 112),
    3007: (505, 156), 3008: (601, 156), 3010: (505, 190), 3013: (601, 190), 3011: (505, 259), 3012: (601, 259),
    5001: (128, 24), 5002: (128, 104), 5003: (80, 104), 5004: (176, 104), 5005: (176, 60), 5006: (80, 61),
    5007: (80, 15), 5008: (176, 15), 5009: (176, 146), 5010: (80, 206), 5011: (176, 206), 5012: (80, 146),
}


@lru_cache(1)
def _violet() -> tuple[Image.Image, Image.Image]:
    """(uiobj-charsheet, elements64) da UI de referência."""
    from .. import cover_studio, theme_engine

    achados = []
    with zipfile.ZipFile(cover_studio._VIOLET_ZIP_PATH) as pacote:
        for nome in ("uiobj-charsheet.dds", "elements64.dds"):
            membro = next(n for n in pacote.namelist() if n.rsplit("/", 1)[-1].lower() == nome)
            achados.append(cover_studio._decode_dds_bytes(pacote.read(membro)))
    return achados[0].convert("RGBA"), achados[1].convert("RGBA")


# ---- cenas: cada uma pinta a janela inteira, com o meio livre para ser visto ---------------
Cena = Callable[[Image.Image, Cores], None]
_CENAS: dict[str, tuple[str, Cena]] = {}


def cena(id: str, nome: str) -> Callable[[Cena], Cena]:
    def marcar(funcao: Cena) -> Cena:
        _CENAS[id] = (nome, funcao)
        return funcao
    return marcar


def _brilho(im: Image.Image, cor: tuple[int, int, int], x: float, y: float, r: float, forca: int) -> None:
    halo = Image.radial_gradient("L").point(lambda v: round(max(0, 255-v*1.42)*forca/255)).resize((int(2*r), int(2*r)), Image.Resampling.BILINEAR)
    forma = Image.new("L", im.size)
    forma.paste(halo, (int(x-r), int(y-r)))
    pintar(im, cor, forma)


def _fundo(im: Image.Image, c: Cores) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Céu em degradê; devolve (longe, perto) para as silhuetas."""
    longe, perto = (mix(c.fundo, c.realce, .22), mix(c.fundo, BRANCO, .3)) if c.claro else (mix(c.fundo, c.realce, .2), mix(c.fundo, PRETO, .5))
    im.paste(degrade(im.size, mix(c.fundo, PRETO, .1 if c.claro else .45), c.fundo, longe))
    return longe, perto


@cena("limpa", "Duas colunas")
def _limpa(im: Image.Image, c: Cores) -> None:
    im.paste(degrade(im.size, c.fundo, c.fundo2))
    losangos = mascara(im.size, lambda d, k: [d.line([(x*k, 0), ((x+s*im.height)*k, im.height*k)], fill=34, width=k)
                                              for s in (-1, 1) for x in range(-360, im.width+360, 24)])
    pintar(im, c.borda, losangos)
    _brilho(im, c.realce, 220, 170, 150, 46)


@cena("lua", "Lua cheia")
def _lua(im: Image.Image, c: Cores) -> None:
    longe, perto = _fundo(im, c)
    sorte = random.Random(7)
    estrelas = [(sorte.uniform(0, 440), sorte.uniform(26, 230), sorte.choice((.5, .7, 1.1))) for _ in range(110)]
    pintar(im, mix(c.realce, BRANCO, .7), mascara(im.size, lambda d, k: [d.ellipse([(x-r)*k, (y-r)*k, (x+r)*k, (y+r)*k], fill=200) for x, y, r in estrelas]))
    _brilho(im, c.realce, 220, 140, 170, 120)
    lua = mascara(im.size, lambda d, k: d.ellipse([(220-62)*k, (140-62)*k, (220+62)*k, (140+62)*k], fill=255))
    clara = mix(c.realce, BRANCO, .72)
    pintar(im, degrade(im.size, clara, clara, mix(clara, c.realce, .5)), lua)
    crateras = [(200, 118, 13), (244, 132, 9), (222, 164, 16), (252, 166, 6), (186, 150, 7), (232, 104, 6)]
    pintar(im, mix(clara, c.realce, .6), mascara(im.size, lambda d, k: [d.ellipse([(x-r)*k, (y-r)*k, (x+r)*k, (y+r)*k], fill=110) for x, y, r in crateras]))
    for base, alto, cor, fase in ((236, 20, mix(longe, perto, .35), .4), (262, 16, mix(longe, perto, .65), 1.9), (284, 12, perto, 3.3)):
        topo = [(x, base-alto*sin(x/47+fase)-alto*.5*sin(x/19+fase*2)) for x in range(-4, 445, 4)]
        pintar(im, cor, poligono(im.size, [*topo, (444, 352), (-4, 352)]))


@cena("circulo", "Círculo mágico")
def _circulo(im: Image.Image, c: Cores) -> None:
    _fundo(im, c)
    x, y = 220, 172
    _brilho(im, c.realce, x, y, 190, 130)

    def traco(d: ImageDraw.ImageDraw, k: int) -> None:
        def anel(r: float, largura: float) -> None:
            d.ellipse([(x-r)*k, (y-r)*k, (x+r)*k, (y+r)*k], outline=255, width=round(largura*k))
        for r, largura in ((112, 2), (106, .8), (88, 1.4), (62, 1), (26, 1.6), (20, .7)):
            anel(r, largura)
        for giro in (0, pi/3):  # hexagrama
            pontos = [((x+88*sin(giro+a))*k, (y-88*cos(giro+a))*k) for a in (0, 2*pi/3, 4*pi/3)]
            d.line([*pontos, pontos[0], pontos[1]], fill=235, width=round(1.4*k))
        for n in range(48):
            a, dentro = 2*pi*n/48, 92 if n % 4 else 89
            d.line([((x+dentro*sin(a))*k, (y-dentro*cos(a))*k), ((x+(98 if n % 2 else 103)*sin(a))*k, (y-(98 if n % 2 else 103)*cos(a))*k)], fill=210, width=round(1.1*k))
        for n in range(6):
            a = pi*n/3+pi/6
            px, py = x+75*sin(a), y-75*cos(a)
            d.ellipse([(px-9)*k, (py-9)*k, (px+9)*k, (py+9)*k], outline=255, width=round(1.2*k))
            d.polygon([(px*k, (py-5)*k), ((px+4)*k, py*k), (px*k, (py+5)*k), ((px-4)*k, py*k)], fill=255)
        for n in range(8):
            a = pi*n/4
            d.polygon([((x+18*sin(a))*k, (y-18*cos(a))*k), ((x+5*sin(a+.7))*k, (y-5*cos(a+.7))*k), ((x+5*sin(a-.7))*k, (y-5*cos(a-.7))*k)], fill=255)
    risco = mascara(im.size, traco)
    pintar(im, c.realce, risco.filter(ImageFilter.GaussianBlur(3)).point(lambda v: min(255, v*2)))
    pintar(im, mix(c.realce, PRETO, .35) if c.claro else mix(c.realce, BRANCO, .6), risco)


@cena("vitral", "Vitral")
def _vitral(im: Image.Image, c: Cores) -> None:
    x, y = 220, 170
    chumbo = mix(c.fundo, PRETO, .82)
    im.paste(chumbo, (0, 0, *im.size))
    tons = [c.titulo, c.realce, c.botao, c.borda, c.enfeite, mix(c.fundo, c.realce, .45)]
    aneis = (0, 22, 48, 80, 118, 170, 290)
    for r, (dentro, fora) in enumerate(zip(aneis, aneis[1:])):
        n = 8 if r < 2 else 16
        for k in range(n):
            a, b = 2*pi*(k+(.5 if r % 2 else 0))/n, 2*pi*(k+1+(.5 if r % 2 else 0))/n
            arco = [a+(b-a)*t/8 for t in range(9)]
            if r % 2:  # pétala
                m = (a+b)/2
                pontos = [(x+dentro*sin(a), y-dentro*cos(a)), (x+(dentro+fora)/2*sin(a), y-(dentro+fora)/2*cos(a)), (x+fora*sin(m), y-fora*cos(m)),
                          (x+(dentro+fora)/2*sin(b), y-(dentro+fora)/2*cos(b)), (x+dentro*sin(b), y-dentro*cos(b))]
            else:
                pontos = [(x+fora*sin(t), y-fora*cos(t)) for t in arco]+[(x+dentro*sin(t), y-dentro*cos(t)) for t in reversed(arco)]
            forma = ImageChops.multiply(poligono(im.size, pontos), Image.new("L", im.size, 255)).filter(ImageFilter.MinFilter(3))
            cor = tons[(r*2+k % (2 if r < 3 else 4)) % len(tons)]
            pintar(im, mix(cor, BRANCO if k % 3 == 0 else PRETO, .16 if k % 3 == 0 else .12), forma)
    _brilho(im, BRANCO, x, y, 120, 84)
    # Mais escuro para fora: os atributos ficam por cima.
    borda = Image.radial_gradient("L").resize(im.size, Image.Resampling.BILINEAR).point(lambda v: min(150, max(0, v-60)))
    pintar(im, c.fundo if c.claro else PRETO, borda)


@cena("templo", "Templo")
def _templo(im: Image.Image, c: Cores) -> None:
    longe, perto = _fundo(im, c)
    _brilho(im, c.realce, 220, 130, 200, 150)
    raios = mascara(im.size, lambda d, k: [d.polygon([(220*k, 60*k), ((220+520*sin(a-.05))*k, (60+520*cos(a-.05))*k), ((220+520*sin(a+.05))*k, (60+520*cos(a+.05))*k)], fill=60)
                                          for a in (-.75, -.45, -.18, .1, .38, .68)])
    pintar(im, mix(c.realce, BRANCO, .5), raios)
    pedra = mix(c.painel, c.borda, .4)
    for fundo, folga, cor in ((26, 54, mix(longe, pedra, .55)), (0, 0, pedra)):
        base = 300-fundo
        vao = 92-folga*.45
        topo = 60+folga
        # Parede com um vão em arco no meio.
        parede = poligono(im.size, [(0, 24), (440, 24), (440, base), (0, base)])
        arco = mascara(im.size, lambda d, k, v=vao, t=topo, b=base: (d.ellipse([(220-v)*k, t*k, (220+v)*k, (t+2*v)*k], fill=255), d.rectangle([(220-v)*k, (t+v)*k, (220+v)*k, b*k], fill=255)))
        if fundo:
            fora = mascara(im.size, lambda d, k, v=vao+9, t=topo-9, b=base: (d.ellipse([(220-v)*k, t*k, (220+v)*k, (t+2*v)*k], fill=255), d.rectangle([(220-v)*k, (t+v)*k, (220+v)*k, b*k], fill=255)))
            parede = fora
        parede = ImageChops.subtract(parede, arco)
        pintar(im, degrade(im.size, mix(cor, BRANCO, .12), cor, mix(cor, PRETO, .4)), parede)
        fio = ImageChops.multiply(ImageChops.subtract(arco.filter(ImageFilter.MaxFilter(7)), arco), parede)
        pintar(im, mix(c.realce, BRANCO, .2), fio.point(lambda v: round(v*.75)))
    for x in (134, 306):  # colunas
        pintar(im, degrade((22, 160), mix(pedra, BRANCO, .35), pedra, mix(pedra, PRETO, .45), horizontal=True), Image.new("L", (22, 160), 255), (x-11, 140))
        for y, larg, alto in ((132, 34, 9), (296, 34, 9)):
            pintar(im, degrade((larg, alto), mix(c.realce, BRANCO, .4), mix(c.realce, PRETO, .4)), Image.new("L", (larg, alto), 255), (x-larg//2, y))
    piso = degrade((440, 52), mix(perto, c.realce, .22), perto)
    im.paste(piso, (0, 300))


# ---- janela ------------------------------------------------------------------------------
def lista() -> list[dict[str, str]]:
    return [{"id": id, "name": nome} for id, (nome, _cena) in _CENAS.items()]


def valido(id: object) -> bool:
    return isinstance(id, str) and id in _CENAS


def arquivo(id: str) -> str:
    return ARQUIVO.format(id)


def _veu(im: Image.Image, r: tuple[int, int, int, int], cor: tuple[int, int, int], alfa: int, borda: tuple[int, int, int] | None = None) -> None:
    v = Image.new("RGBA", im.size)
    ImageDraw.Draw(v).rectangle(r, fill=(*cor, alfa), outline=(*borda, 255) if borda else None)
    im.alpha_composite(v)


def _com_slots(im: Image.Image, slots: dict[int, tuple[int, int]], c: Cores) -> Image.Image:
    folha, _elementos = _violet()
    saida = im.copy()
    tinta = mix(c.slot_borda, BRANCO if luz(c.slot) < 150 else PRETO, .6)
    for i, (x, y) in slots.items():
        _veu(saida, (x-1, y-1, x+32, y+32), c.slot, 176, c.slot_borda)
        if i in _ICONES:
            a, b = _ICONES[i]
            g = np.asarray(folha.crop((a+3, b+3, a+29, b+29)).convert("L")).astype(float)
            baixo, alto = np.percentile(g, (20, 98))
            forma = Image.fromarray((np.clip((g-baixo)/max(1, alto-baixo), 0, 1)*165).astype("uint8"))
            pintar(saida, tinta, forma, (x+3, y+3))
    return saida


@lru_cache(8)
def _pronta(id: str, c: Cores) -> Image.Image:
    w, h = JANELA
    im = Image.new("RGBA", JANELA, (*c.fundo, 255))
    _CENAS[id][1](im, c)
    faixa = degrade((w, 24), c.titulo, c.titulo2).convert("RGBA")
    im.paste(faixa, (0, 0))
    q = ImageDraw.Draw(im)
    q.line((0, 24, w, 24), fill=(*c.realce, 255))
    campo = c.painel
    for x in COLUNAS:
        for y in LINHAS:
            _veu(im, (x, y, x+95, y+78), campo, 214, mix(c.borda, campo, .25))
            q = ImageDraw.Draw(im)
            q.line((x, y, x+22, y), fill=(*c.realce, 255))
            q.line((x, y, x, y+10), fill=(*c.realce, 255))
            q.line((x+73, y+78, x+95, y+78), fill=(*c.realce, 255))
    _veu(im, (4, 300, w-5, h-6), campo, 220, mix(c.borda, campo, .25))
    elementos = _violet()[1]
    for k in range(6):
        im.alpha_composite(elementos.crop((64*k, 0, 64*k+64, 64)).resize((20, 20), Image.Resampling.LANCZOS), (14+70*k, 314))
        _veu(im, (37+70*k, 317, 73+70*k, 332), c.slot if luz(c.slot) < 128 or c.claro else campo, 255, c.slot_borda)
    q = ImageDraw.Draw(im)
    q.rectangle((0, 0, w-1, h-1), outline=(*mix(c.borda, PRETO, .7), 255))
    q.rectangle((1, 1, w-2, h-2), outline=(*c.borda, 255))
    for x, y, sx, sy in ((3, 3, 1, 1), (w-4, 3, -1, 1), (3, h-4, 1, -1), (w-4, h-4, -1, -1)):
        q.line((x, y, x+sx*14, y), fill=(*c.enfeite, 255))
        q.line((x, y, x, y+sy*14), fill=(*c.enfeite, 255))
    im.putalpha(255)
    folha = Image.new("RGBA", TAMANHO)
    folha.paste(_com_slots(im, EQUIPAMENTO, c), (0, 0))
    folha.paste(_com_slots(im, ROUPA, c).crop(CENA), VISUAL[:2])
    return folha


def desenhar(receita: dict, id: str) -> Image.Image:
    return _pronta(id, cores(receita)).copy()


def miniatura(receita: dict, id: str) -> Image.Image:
    w, h = JANELA
    return desenhar(receita, id).crop((0, 0, w, h)).resize((w*3//5, h*3//5), Image.Resampling.LANCZOS)


def posicoes() -> dict[int, tuple[int, ...]]:
    """{controle: (x, y)} ou (x, y, largura, altura)."""
    w, h = JANELA
    x, y, x2, y2 = CENA
    lugares: dict[int, tuple[int, ...]] = {
        1001: (0, 0, w, h), 4999: (x, y, x2-x, y2-y), 3000: (x, y, x2-x, y2-y), 5000: (x, y, x2-x, y2-y),
        4001: (16, 4), 2002: (164, 28), 2001: (221, 28), 9003: (282, 26), 9001: (w-24, 5), 9002: (w-44, 3), 9004: (w-67, 2),
        **EQUIPAMENTO, **ROUPA,
    }
    for k in range(ATRIBUTOS):
        a, b = COLUNAS[k//15], LINHAS[k % 15//5]+5+14*(k % 5)
        lugares[20000+k], lugares[10000+k] = (a+5, b, 42, 13), (a+46, b, 46, 13)
    for k in range(6):
        lugares[40014+k], lugares[30014+k] = (17+70*k, 316), (41+70*k, 318, 28, 13)
    return lugares


__all__ = ["ATRIBUTOS", "JANELA", "VISUAL", "arquivo", "desenhar", "lista", "miniatura", "posicoes", "valido"]
