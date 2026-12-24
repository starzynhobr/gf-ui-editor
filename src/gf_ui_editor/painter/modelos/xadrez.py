"""Xadrez: um castelo de tabuleiro, com peões de guarda na muralha e o nome na torre do meio."""
from __future__ import annotations


import numpy as np
from PIL import Image, ImageChops, ImageFilter

from .base import ALVO, EM_CIMA, EMBAIXO, RGB, Barra, Cores, Modelo, luz, mix, modelo
from .traco import BRANCO, PRETO, calha, cargas, degrade, encolher, furar, mascara, metal, par_de_barras, peca, pintar, poligono, por

Pontos = list[tuple[float, float]]
CASA = 6


def tinta(c: Cores) -> RGB:
    return mix(metal(c), PRETO, .84)


def pedra(c: Cores) -> tuple[RGB, RGB]:
    """Casas clara e escura das torres, sempre escuras o bastante para o texto branco."""
    a = c.titulo if luz(c.titulo) < 150 else mix(c.titulo, PRETO, .3)
    return mix(a, metal(c), .12), mix(mix(a, c.titulo2, .6), PRETO, .32)


def placa(c: Cores) -> tuple[RGB, RGB]:
    """Casas do fundo dos textos: escuras e quase iguais, para não brigar com as letras."""
    a = pedra(c)[0]
    b = mix(c.fundo2, PRETO, .12) if luz(c.fundo2) < 150 else mix(a, PRETO, .22)
    return mix(b, a, .3), b


def tabuleiro(size: tuple[int, int], a: RGB, b: RGB, casa: int = CASA, x0: int = 0, y0: int = 0) -> Image.Image:
    """Casas alternadas, mais claras em cima."""
    y, x = np.mgrid[:size[1], :size[0]]
    par = ((x-x0)//casa+(y-y0)//casa) % 2 == 0
    t = np.where(par[..., None], a, b)*np.linspace(1.22, .8, size[1])[:, None, None]
    return Image.fromarray(t.clip(0, 255).astype("uint8"))


def blocos(size: tuple[int, int], *caixas: tuple[int, int, int, int]) -> Image.Image:
    """União de retângulos (x, y, largura, altura)."""
    im = Image.new("L", size)
    for x, y, w, h in caixas:
        im.paste(255, (x, y, x+w, y+h))
    return im


def ameias(x: int, y: int, w: int, dente: int, vao: int, h: int) -> list[tuple[int, int, int, int]]:
    """Dentes de muralha que começam e terminam cheios, em `w` = n*(dente+vao)+dente."""
    return [(k, y, dente, h) for k in range(x, x+w-dente+1, dente+vao)]


def construir(im: Image.Image, c: Cores, forma: Image.Image, miolo: Image.Image) -> None:
    """Pedra com contorno, fio de metal e luz nas quinas de cima."""
    m, preto = metal(c), tinta(c)
    im.alpha_composite(peca(forma, miolo, (preto, 1), (mix(m, PRETO, .25), 1)))
    dentro = encolher(forma, 1)
    pintar(im, mix(m, BRANCO, .42), ImageChops.subtract(dentro, ImageChops.offset(dentro, 0, 1)))


def barra(w: int, h: int, cor: RGB, casa: int = 4) -> tuple[Image.Image, Image.Image, Image.Image]:
    """(forma, vazia, cheia): as últimas colunas viram casas de tabuleiro, em degraus."""
    y, x = np.mgrid[:h, :w]
    forma = Image.fromarray(np.where(x < w-y//casa*casa, 255, 0).astype("uint8"))
    vazia, cheia = par_de_barras(forma, cor)
    par = (x//casa+y//casa) % 2 == 0
    fim = np.clip((x//casa*casa-(w-casa*11))/(casa*11), 0, 1)
    for im, tom, forca in ((cheia, PRETO, .62), (vazia, mix(cor, BRANCO, .2), .3)):
        pintar(im, tom, ImageChops.multiply(Image.fromarray((par*fim*forca*255).astype("uint8")), forma))
    return forma, vazia, cheia


PEAO = [(4.3, 6), (3.4, 4.2), (4.2, 2), (6, 1.2), (7.8, 2), (8.6, 4.2), (7.7, 6), (9.2, 6.6), (9.2, 7.8), (7.6, 8), (8.2, 11),
        (10, 12.6), (10.8, 14), (10.8, 16), (1.2, 16), (1.2, 14), (2, 12.6), (3.8, 11), (4.4, 8), (2.8, 7.8), (2.8, 6.6)]


def peao(c: Cores, aceso: bool) -> Image.Image:
    im = Image.new("RGBA", (12, 17))
    cor = mix(c.realce, BRANCO, .15) if aceso else mix(c.painel, c.slot_borda, .85)
    forma = poligono(im.size, PEAO)
    pintar(im, tinta(c), forma.filter(ImageFilter.MaxFilter(3)))
    pintar(im, degrade(im.size, mix(cor, BRANCO, .5 if aceso else .1), cor, mix(cor, PRETO, .4)), forma)
    return im


def coroa(im: Image.Image, c: Cores, x: int, y: int) -> None:
    """Coroa de três pontas com pérolas; (x, y) é o meio da base."""
    pontas = [(-10.5, -8.4), (0, -11.5), (10.5, -8.4)]

    def desenho(d, k):
        d.polygon([((14+a)*k, (16+b)*k) for a, b in ((-8.4, 0), pontas[0], (-4.7, -4.2), pontas[1], (4.7, -4.2), pontas[2], (8.4, 0))], fill=255)
        for a, b in pontas:
            d.ellipse([(12.2+a)*k, (14.2+b)*k, (15.8+a)*k, (17.8+b)*k], fill=255)
    forma = mascara((28, 18), desenho)
    cor = mix(c.realce, BRANCO, .1)
    pintar(im, tinta(c), forma.filter(ImageFilter.MaxFilter(3)), (x-14, y-16))
    pintar(im, degrade((28, 18), mix(cor, BRANCO, .6), cor, mix(cor, PRETO, .3)), forma, (x-14, y-16))


def torre(im: Image.Image, c: Cores) -> None:
    """A torre da foto do jogador (centro em x = 61), com o furo em brasão."""
    w, h = im.size
    m = metal(c)
    corpo = [(15, 7, 92, 13), (19, 18, 84, 62), (16, 79, 90, 6), (12, 84, 98, 11)]
    dentes = [(15, 2, 13, 8), (36, 2, 11, 8), (75, 2, 11, 8), (94, 2, 13, 8)]
    a, b = pedra(c)
    construir(im, c, blocos((w, h), *corpo, *dentes), tabuleiro((w, h), a, b, CASA, 1, 3))
    for y, cor in ((17, tinta(c)), (18, mix(m, PRETO, .3)), (83, tinta(c)), (84, mix(m, BRANCO, .3)), (89, c.realce), (90, mix(c.realce, PRETO, .6))):
        n = 45 if y > 83 else 40
        im.paste((*cor, 255), (61-n, y, 61+n, y+1))

    def brasao(n: float) -> Pontos:
        t = np.linspace(0, 1, 26)
        lado = [((34.5+n)*(1-u**2.1), 47+(35+n)*u) for u in t]
        return [(61-34.5-n, 14-n), (61+34.5+n, 14-n), *((61+d, y) for d, y in lado), *((61-d, y) for d, y in reversed(lado))]
    for n, cor in ((4, tinta(c)), (3, mix(m, PRETO, .2)), (2.2, (mix(c.realce, BRANCO, .35), c.realce, mix(c.realce, PRETO, .25))), (1, tinta(c))):
        por(im, brasao(n), cor)
    furar(im, poligono((w, h), brasao(0)))
    coroa(im, c, 61, 16)


def solta(im: Image.Image, cor: RGB, preto: RGB, x: int, y: int, n: int) -> None:
    """Casa que se desprende do tabuleiro."""
    im.paste((*preto, 255), (x, y, x+n, y+n))
    im.paste((*cor, 255), (x+1, y+1, x+n-1, y+n-1))
    if n > 4:
        im.paste((*mix(cor, BRANCO, .45), 255), (x+1, y+1, x+n-1, y+2))


@modelo("xadrez", "Xadrez", EM_CIMA)
def em_cima(c: Cores) -> Modelo:
    im = Image.new("RGBA", (290, 96))
    m, preto = metal(c), tinta(c)
    # A placa se desfaz em casas para a direita.
    fim = [270, 276, 264, 270, 258, 264, 252, 258, 246, 252, 240, 246, 240]
    forma = blocos(im.size, *((98, 4+CASA*k, x-98, CASA) for k, x in enumerate(fim)))
    clara, escura = placa(c)
    construir(im, c, forma, tabuleiro(im.size, clara, escura, CASA, 0, 4))
    for x, y, n, forte in ((283, 5, 6, 0), (279, 14, 4, 1), (275, 20, 7, 1), (284, 29, 4, 1), (268, 57, 6, 1), (276, 52, 4, 0), (262, 67, 7, 0), (272, 66, 4, 1), (256, 80, 5, 1)):
        solta(im, c.realce if forte else mix(m, PRETO, .2), preto, x, y, n)
    fio = degrade((160, 1), c.realce, c.realce, mix(escura, c.realce, .2), horizontal=True)
    im.paste(fio, (108, 22))
    torre(im, c)
    hp, mp = barra(160, 14, c.hp), barra(150, 11, c.mp)
    calha(im, hp[0], 112, 26, mix(m, PRETO, .15), preto)
    calha(im, mp[0], 112, 45, mix(m, PRETO, .15), preto)
    return Modelo(
        corpo=im,
        barras={
            "hp": Barra(112, 26, *hp[1:]), "mp": Barra(112, 45, *mp[1:]),
            "cargas": Barra(110, 62, *cargas(lambda aceso: peao(c, aceso), 13)),
        },
        textos={"nivel": (124, 13), "nome": (192, 13), "hp": (186, 33), "mp": (180, 50)},
        icones={"elemento": (183, 62), "asas": (204, 60), "lider": (13, 1), "estado": (88, 71)},
    )


@modelo("xadrez", "Xadrez", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    w, h = 720, 88
    im = Image.new("RGBA", (w, h))
    m, preto = metal(c), tinta(c)
    a, b = pedra(c)
    # Muralha: ameias em cima e, embaixo, casas que rareiam até o meio.
    muro = [(50, 38, 620, 38), *ameias(56, 32, 608, 8, 12, 8)]
    pes = [(x, 74+CASA*r, CASA, CASA) for r, n in ((0, 17), (1, 9)) for k in range(n) for x in (62+CASA*(2*k+r), w-68-CASA*(2*k+r))]
    clara, escura = placa(c)
    construir(im, c, blocos((w, h), *muro), tabuleiro((w, h), clara, escura, CASA, 2, 2))
    for x, y, l, _ in pes:
        solta(im, mix(m, PRETO, .3), preto, x, y, l)
    # Torres das pontas: base larga, corpo e coroamento com três dentes.
    lado = [(4, 14, 56, 13), *ameias(4, 8, 56, 12, 10, 8), (9, 25, 46, 50), (5, 73, 54, 7), (1, 79, 62, 9)]
    for espelho in (False, True):
        t = Image.new("RGBA", (64, h))
        construir(t, c, blocos(t.size, *lado), tabuleiro(t.size, a, b, CASA, 2, 2))
        for y, x0, cor in ((24, 5, preto), (25, 10, mix(m, PRETO, .3)), (78, 6, preto), (79, 3, mix(m, BRANCO, .3)), (83, 5, c.realce)):
            t.paste((*cor, 255), (x0, y, 64-x0, y+1))
        im.alpha_composite(t.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if espelho else t, (w-64 if espelho else 0, 0))
    # Brasão do nível à esquerda e a coroa à direita.
    for x in (32, w-32):
        por(im, [(x-17, 33), (x+17, 33), (x+17, 52), (x+11, 62), (x, 70), (x-11, 62), (x-17, 52)],
            (mix(c.painel, PRETO, .1), mix(c.painel, PRETO, .45)), (preto, 1), (c.realce, 1), (preto, 1))
    coroa(im, c, w-32, 54)
    # Torre do nome.
    t = Image.new("RGBA", (152, 41))
    construir(t, c, blocos(t.size, (6, 8, 140, 32), *ameias(6, 2, 140, 12, 20, 8), (0, 34, 152, 7)), tabuleiro(t.size, a, b, CASA, 4, 2))
    im.alpha_composite(t, (284, 0))
    por(im, [(297, 11), (423, 11), (423, 30), (297, 30)], (escura, mix(escura, PRETO, .3)), (preto, 1), (mix(m, PRETO, .3), 1))
    im.paste((*c.realce, 255), (288, 37, 432, 38))
    hp, mp = barra(588, 16, c.hp), barra(560, 11, c.mp)
    calha(im, hp[0], 66, 43, mix(m, PRETO, .1), preto)
    calha(im, mp[0], 66, 63, mix(m, PRETO, .1), preto)
    quadro = Image.new("RGBA", (112, 96))
    torre(quadro, c)
    return Modelo(
        corpo=im,
        barras={
            "hp": Barra(66, 43, *hp[1:]), "mp": Barra(66, 63, *mp[1:]),
            "cargas": Barra(94, 15, *cargas(lambda aceso: peao(c, aceso), 20)),
        },
        textos={"nivel": (32, 48), "nome": (360, 20), "hp": (360, 51), "mp": (360, 68)},
        icones={"lider": (452, 14), "estado": (480, 14), "elemento": (504, 14), "asas": (528, 11)},
        buffs=(66, -40, 18),
        moldura=quadro.crop((10, 0, 112, 96)), moldura_em=(10, 0),
    )


@modelo("xadrez", "Xadrez", ALVO)
def alvo(c: Cores) -> Modelo:
    im = Image.new("RGBA", (284, 84))
    w, h = im.size
    m, preto = metal(c), tinta(c)
    a, b = pedra(c)
    # Placa em cabeça de bispo, com a fenda.
    t = np.linspace(0, 1, 24)
    curva = [(236+38*u, 38-32*(1-u**1.9)) for u in t]
    forma = poligono((w, h), [(60, 6), *curva, *((x, 76-y) for x, y in reversed(curva)), (60, 70)])
    clara, escura = placa(c)
    construir(im, c, forma, tabuleiro((w, h), clara, escura, CASA, 0, 4))
    dentro = encolher(forma, 1)
    for desvio, cor in ((1.6, mix(m, BRANCO, .3)), (0, preto)):
        fenda = mascara((w, h), lambda d, k: d.line([((250+desvio)*k, (37+desvio)*k), ((272+desvio)*k, (15+desvio)*k)], fill=255, width=round(2.4*k)))
        pintar(im, cor, ImageChops.multiply(fenda, dentro))
    por(im, [(278+5*x, 38+5*y) for x, y in ((0, -1), (.7, -.7), (1, 0), (.7, .7), (0, 1), (-.7, .7), (-1, 0), (-.7, -.7))],
        (mix(c.realce, BRANCO, .5), c.realce), (preto, 1))
    im.paste(degrade((150, 1), c.realce, c.realce, mix(escura, c.realce, .2), horizontal=True), (84, 24))
    # Casa do tabuleiro com a janela de oito lados.
    casa = [(3, 5), (73, 5), (75, 7), (75, 77), (73, 79), (3, 79), (1, 77), (1, 7)]
    construir(im, c, poligono((w, h), casa), tabuleiro((w, h), a, b, CASA, 2, 6))

    def oito(n: float) -> Pontos:
        g, k = 31+n, 14+n*.41
        return [(38-k, 42-g), (38+k, 42-g), (38+g, 42-k), (38+g, 42+k), (38+k, 42+g), (38-k, 42+g), (38-g, 42+k), (38-g, 42-k)]
    for n, cor in ((4.2, preto), (3.2, mix(m, PRETO, .2)), (2.2, (mix(c.realce, BRANCO, .35), c.realce, mix(c.realce, PRETO, .25))), (1, preto)):
        por(im, oito(n), cor)
    furar(im, poligono((w, h), oito(0)))
    hp, mp, fio = barra(162, 13, c.hp), barra(152, 10, c.mp), Image.new("L", (140, 3), 255)
    calha(im, hp[0], 84, 28, mix(m, PRETO, .15), preto)
    calha(im, mp[0], 84, 46, mix(m, PRETO, .15), preto)
    calha(im, fio, 84, 61, preto)
    return Modelo(
        corpo=im,
        barras={"hp": Barra(84, 28, *hp[1:]), "mp": Barra(84, 46, *mp[1:]), "terceira": Barra(84, 61, *par_de_barras(fio, c.exp))},
        textos={"nivel": (96, 16), "nome": (160, 16), "hp": (160, 34), "mp": (155, 51), "terceira": (241, 62)},
        icones={"asas": (215, 3), "elemento": (235, 7), "estado": (252, 72)},
        buffs=(82, 73, 16),
    )
