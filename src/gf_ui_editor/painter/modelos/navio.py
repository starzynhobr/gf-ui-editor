"""Navio: a placa é um navio de perfil, com leme na popa, vigias de carga, gurupés na proa e ondas embaixo."""
from __future__ import annotations

from collections.abc import Sequence
from math import cos, pi, sin

import numpy as np
from PIL import Image, ImageChops, ImageFilter

from .base import ALVO, EM_CIMA, EMBAIXO, RGB, Barra, Cores, Modelo, luz, mix, modelo
from .traco import BRANCO, PRETO, cargas, degrade, encolher, furar, mascara, par_de_barras, peca, pintar, poligono

Pontos = Sequence[tuple[float, float]]


# ---- ferramentas que os modelos em relevo dividem (neon, coracao e chifres também usam)
def metal(c: Cores) -> RGB:
    """A borda do tema; onde ela some no fundo, um tom de aço tirado da borda dos slots."""
    visivel = luz(c.borda) >= 40 and abs(luz(c.borda)-luz(c.fundo)) >= 34
    return c.borda if visivel else mix(c.slot_borda, BRANCO, .34)


def curva(pontos: Pontos, fechada: bool = True, n: int = 10) -> list[tuple[float, float]]:
    """Linha suave que passa por todos os pontos (Catmull-Rom)."""
    p = np.array([pontos[-1], *pontos, pontos[0], pontos[1]] if fechada else [pontos[0], *pontos, pontos[-1]], float)
    a, b, d, e = p[:-3, None], p[1:-2, None], p[2:-1, None], p[3:, None]
    t = np.linspace(0, 1, n, endpoint=False)[None, :, None]
    q = .5*(2*b+(d-a)*t+(2*a-5*b+4*d-e)*t**2+(3*b-a-3*d+e)*t**3)
    saida = [(x, y) for x, y in q.reshape(-1, 2).tolist()]
    return saida if fechada else [*saida, tuple(pontos[-1])]


def disco(size: tuple[int, int], x: float, y: float, r: float) -> Image.Image:
    im, a, b = Image.new("L", size), int(x-r), int(y-r)
    n, x, y = int(2*r)+2, x-a, y-b
    im.paste(mascara((n, n), lambda d, k: d.ellipse(((x-r)*k, (y-r)*k, (x+r)*k-1, (y+r)*k-1), fill=255)), (a, b))
    return im


def tracos(size: tuple[int, int], linhas: Sequence[Pontos], largura: float) -> Image.Image:
    """Linhas de pontas redondas."""
    def desenho(d, k):
        r = largura*k/2
        for pts in linhas:
            q = [(x*k, y*k) for x, y in pts]
            d.line(q, fill=255, width=max(1, round(largura*k)), joint="curve")
            for x, y in (q[0], q[-1]):
                d.ellipse((x-r, y-r, x+r, y+r), fill=255)
    return mascara(size, desenho)


def engrossar(forma: Image.Image, n: int) -> Image.Image:
    """A forma n pixels para fora, com canto redondo; a imagem cresce n de cada lado."""
    a = np.pad(np.asarray(forma), n)
    o = a.copy()
    for i in range(-n, n+1):
        for j in range(-n, n+1):
            if (n-1)**2 < i*i+j*j <= n*n+1:  # só a beirada do disco: basta e é bem mais rápido
                o = np.maximum(o, np.roll(a, (i, j), (0, 1)))
    return Image.fromarray(o)


def relevo(forma: Image.Image, tinta: Image.Image | RGB, raio: float = 1.5, forca: float = .55, contorno: RGB | None = PRETO) -> Image.Image:
    """Peça em volume: luz de cima e da esquerda, sombra do outro lado e contorno escuro de 1 px."""
    im, caixa = Image.new("RGBA", forma.size), forma.getbbox()
    base = tinta.convert("RGB") if isinstance(tinta, Image.Image) else Image.new("RGB", forma.size, tinta)
    base, forma = base.crop(caixa), forma.crop(caixa)
    dentro = encolher(forma, 1) if contorno else forma
    alto = np.asarray(Image.fromarray(np.pad(np.asarray(dentro), 8)).filter(ImageFilter.GaussianBlur(raio))).astype("float32")/255
    gy, gx = np.gradient(alto)
    f = np.clip((gx*.7+gy)*raio*2.1, -1, 1)[8:-8, 8:-8, None]*forca
    a = np.asarray(base).astype("float32")
    a = np.where(f >= 0, a+(255-a)*f, a*(1+f)).round().astype("uint8")
    if contorno:
        pintar(im, contorno, forma, caixa[:2])
    pintar(im, Image.fromarray(a), dentro, caixa[:2])
    return im


def por_foto(corpo: Image.Image, quadro: Image.Image, buraco: Image.Image, em: tuple[int, int]) -> None:
    """Põe a moldura da foto na placa e reabre o buraco também no que estava por baixo."""
    furar(corpo, buraco, em)
    corpo.alpha_composite(quadro, em)


def berco(corpo: Image.Image, forma: Image.Image, em: tuple[int, int], cor: RGB, aro: int = 1) -> None:
    """Encaixe da barra: contorno escuro, aro em relevo de `aro` px e fundo escuro, na forma da barra."""
    x, y = em
    n = aro+2
    corpo.alpha_composite(relevo(engrossar(forma, n), cor, 1.2), (x-n, y-n))
    pintar(corpo, mix(cor, PRETO, .85), engrossar(forma, 1), (x-1, y-1))


# ---- peças do navio
def tabuas(size: tuple[int, int], c: Cores, alto: int = 13) -> Image.Image:
    """Tábuas deitadas: juntas escuras, um fio de luz embaixo delas e emendas desencontradas."""
    a = np.asarray(degrade(size, c.fundo, c.fundo2)).astype("float32")
    w, h = size
    y, x = np.mgrid[:h, :w]
    fila = y//alto
    a = a*(1+.05*np.sin(x/23+fila*2.1+np.sin(y*1.7)*.8)).astype("float32")[..., None]
    a[y % alto == 0] *= .62
    a[y % alto == 1] *= 1.12
    a[(x+fila*61) % 143 == 0] *= .66
    return Image.fromarray(a.clip(0, 255).astype("uint8"))


def rebites(corpo: Image.Image, pontos: Pontos, cor: RGB, r: float = 2.6) -> None:
    n = 8
    for x, y in pontos:
        corpo.alpha_composite(relevo(disco((n, n), n/2, n/2, r+1), mix(cor, BRANCO, .15), 1, .8), (round(x-n/2), round(y-n/2)))


def ancora(size: int) -> Image.Image:
    """Âncora como máscara quadrada."""
    s = size/16
    arco = [(8*s+6*s*cos(t), 8.4*s+5.6*s*sin(t)) for t in np.linspace(.12*pi, .88*pi, 14)]
    im = tracos((size, size), [[(8*s, 5*s), (8*s, 13.6*s)], [(5*s, 6.4*s), (11*s, 6.4*s)], arco], 1.8*s)
    return ImageChops.lighter(im, ImageChops.subtract(disco((size, size), 8*s, 3.2*s, 2.5*s), disco((size, size), 8*s, 3.2*s, 1*s)))


def moeda(c: Cores, aceso: bool) -> Image.Image:
    n = 13
    cor = c.realce if aceso else mix(c.painel, PRETO, .35)
    im = relevo(disco((n, n), 6.5, 6.5, 6.5), cor, 1.2, .6, mix(c.borda, PRETO, .8))
    pintar(im, mix(cor, PRETO, .62) if aceso else mix(cor, BRANCO, .2), ancora(9), (2, 2))
    return im


def escotilha(c: Cores, lado: int, foto: int, mira: bool = False) -> Image.Image:
    """Chapa de madeira que cobre a foto quadrada, com um aro de latão redondo aberto no meio."""
    m = metal(c)
    n, r = lado/2, foto/2
    q = (lado, lado)
    e, f = 5, lado-5
    canto = [(e+1, 1), (f-1, 1), (lado-1, e+1), (lado-1, f-1), (f-1, lado-1), (e+1, lado-1), (1, f-1), (1, e+1)]
    im = peca(poligono(q, canto), tabuas(q, c), (mix(c.borda, PRETO, .85), 1), (m, 1))
    rebites(im, [(x, y) for x in (9, lado-9) for y in (9, lado-9)], m)
    im.alpha_composite(relevo(disco(q, n, n, r+6.4), m, 2.2, .6, mix(c.borda, PRETO, .85)))
    pintar(im, mix(m, PRETO, .8), disco(q, n, n, r+.2))
    for k in range(8):
        a = pi/4*k
        pintar(im, mix(m, BRANCO, .55), disco(q, n+(r+3.2)*cos(a), n+(r+3.2)*sin(a), 1.2))
    furar(im, disco(q, n, n, r-1))
    if mira:
        riscos = [[(n+a*(r-9), n+b*(r-9)), (n+a*(r-3), n+b*(r-3))] for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        pintar(im, mix(m, PRETO, .8), tracos(q, riscos, 3))
        pintar(im, mix(m, BRANCO, .4), tracos(q, riscos, 1.2))
    return im


def agua(par: tuple[Image.Image, Image.Image]) -> tuple[Image.Image, Image.Image]:
    """Crista de onda clara correndo no alto da barra cheia."""
    vazia, cheia = par
    a = np.asarray(cheia).copy()
    x = np.arange(a.shape[1])
    y = np.round(2.2+np.sin(x/4.2)).astype(int)
    a[y, x, :3] = (a[y, x, :3]*.62+255*.38).astype("uint8")
    a[y-1, x, :3] = (a[y-1, x, :3]*.86).astype("uint8")
    return vazia, Image.fromarray(a)


@modelo("navio", "Navio", EM_CIMA)
def em_cima(c: Cores) -> Modelo:
    """Escotilha com a foto, HP numa luneta e MP numa garrafa deitada."""
    m, tinta = metal(c), mix(c.borda, PRETO, .85)
    L, A = 262, 92
    corpo = Image.new("RGBA", (L, A))
    placa = poligono((160, 22), [(0, 0), (152, 0), (146, 11), (152, 22), (0, 22)])
    corpo.alpha_composite(peca(placa, tabuas((160, 22), c, 11), (tinta, 1), (m, 1)), (98, 2))
    # Luneta: três canos, cada um com anel, e a boca larga na ponta.
    canos = [(0, 3, 90, 23), (86, 2, 146, 24), (143, 0, 156, 26)]
    luneta = mascara((160, 26), lambda d, k: [d.rounded_rectangle((a*k, b*k, x*k-1, y*k-1), 2*k, fill=255) for a, b, x, y in canos])
    corpo.alpha_composite(relevo(luneta, m, 2.4, .6, tinta), (100, 23))
    for x in (113, 180, 191, 238):
        pintar(corpo, mix(m, PRETO, .5), Image.new("L", (1, 20), 255), (x, 26))
    f_hp = mascara((142, 14), lambda d, k: d.rounded_rectangle((-20*k, 0, 142*k-1, 14*k-1), 7*k, fill=255))
    # Garrafa: corpo, ombro, gargalo e rolha.
    f_mp = poligono((142, 11), [(0, 0), (120, 0), (129, 3), (142, 3), (142, 8), (129, 8), (120, 11), (0, 11)])
    rolha = mascara((10, 11), lambda d, k: d.rounded_rectangle((0, 0, 10*k-1, 11*k-1), 2*k, fill=255))
    corpo.alpha_composite(relevo(rolha, mix(c.fundo, m, .5), 1.5, .5, tinta), (249, 53))
    berco(corpo, f_mp, (108, 53), mix(c.mp, BRANCO, .35))
    pintar(corpo, mix(m, PRETO, .85), engrossar(f_hp, 1), (107, 28))
    por_foto(corpo, escotilha(c, 90, 74), disco((90, 90), 45, 45, 36), (16, 0))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(108, 29, *par_de_barras(f_hp, c.hp)), "mp": Barra(108, 53, *agua(par_de_barras(f_mp, c.mp))),
            "cargas": Barra(110, 71, *cargas(lambda aceso: moeda(c, aceso), 15)),
        },
        textos={"nivel": (122, 13), "nome": (190, 13), "hp": (178, 36), "mp": (174, 58)},
        icones={"elemento": (192, 70), "asas": (212, 68), "lider": (8, 0), "estado": (90, 74)},
    )


@modelo("navio", "Navio", ALVO)
def alvo(c: Cores) -> Modelo:
    """Mira de luneta e uma bandeira ao vento, com costura e rabo de andorinha."""
    m, tinta = metal(c), mix(c.borda, PRETO, .85)
    L, A = 270, 84
    corpo = Image.new("RGBA", (L, A))
    x = np.arange(56, 267)
    onda = 1.3*np.sin(x/17)
    borda = [(a, 9+o) for a, o in zip(x, onda)]+[(250, 36)]+[(a, 64+o) for a, o in zip(x[::-1], onda[::-1])]
    pano = poligono((L, A), borda)
    tecido = np.asarray(degrade((L, A), c.titulo, c.titulo2)).astype(float)
    dobra = 1+.13*np.sin(np.arange(L)/17+.6)+.05*np.sin(np.arange(L)/6.1)
    tecido = Image.fromarray((tecido*dobra[None, :, None]).clip(0, 255).astype("uint8"))
    corpo.alpha_composite(peca(pano, tecido, (tinta, 1), (m, 1)))
    costura = ImageChops.subtract(encolher(pano, 4), encolher(pano, 5))
    falha = np.asarray(costura).copy()
    falha[:, np.arange(L) % 7 > 3] = 0
    pintar(corpo, mix(c.titulo2, c.realce, .7), Image.fromarray(falha))
    fim = lambda w, h: mascara((w, h), lambda d, k: d.rounded_rectangle((-20*k, 0, w*k-1, h*k-1), h*k/2, fill=255))  # noqa: E731
    f_hp, f_mp, f_3 = fim(156, 13), fim(156, 9), fim(140, 3)
    for forma, y in ((f_hp, 27), (f_mp, 44)):
        berco(corpo, forma, (82, y), m)
    pintar(corpo, tinta, engrossar(f_3, 1), (81, 56))
    por_foto(corpo, escotilha(c, 76, 64, mira=True), disco((76, 76), 38, 38, 31), (0, 4))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(82, 27, *par_de_barras(f_hp, c.hp)), "mp": Barra(82, 44, *agua(par_de_barras(f_mp, c.mp))),
            "terceira": Barra(82, 57, *par_de_barras(f_3, c.exp)),
        },
        textos={"nivel": (96, 18), "nome": (164, 18), "hp": (160, 34), "mp": (160, 48), "terceira": (232, 58)},
        icones={"elemento": (227, 68), "asas": (205, 66), "estado": (247, 68)},
        buffs=(82, 68, 16),
    )


def leme(c: Cores, n: int = 88) -> Image.Image:
    """Roda de leme com oito malaguetas; o meio é um disco liso para o nível."""
    m, tinta = metal(c), mix(c.borda, PRETO, .85)
    madeira = mix(c.fundo, m, .45)
    q, o = (n, n), n/2
    raio = lambda k, a, b: [(o+a*cos(pi/4*k), o+a*sin(pi/4*k)), (o+b*cos(pi/4*k), o+b*sin(pi/4*k))]  # noqa: E731
    im = relevo(tracos(q, [raio(k, 14, 38) for k in range(8)], 5), madeira, 1.4, .6, tinta)
    im.alpha_composite(relevo(tracos(q, [raio(k, 36.5, 40.5) for k in range(8)], 6.4), mix(madeira, m, .4), 1.5, .6, tinta))
    aro = ImageChops.subtract(disco(q, o, o, 32), disco(q, o, o, 22.5))
    im.alpha_composite(relevo(aro, m, 2.4, .6, tinta))
    for k in range(8):
        a = pi/4*k
        pintar(im, mix(m, PRETO, .6), disco(q, o+27.2*cos(a), o+27.2*sin(a), 1.5))
    im.alpha_composite(relevo(disco(q, o, o, 17), m, 2, .6, tinta))
    im.alpha_composite(peca(disco(q, o, o, 14), degrade(q, c.titulo, c.titulo2), (tinta, 1)))
    return im


@modelo("navio", "Navio", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    m, tinta = metal(c), mix(c.borda, PRETO, .85)
    L, A = 724, 90
    q = (L, A)
    corpo = Image.new("RGBA", q)
    conves = lambda x: 31+4*sin(pi*(x-214)/300) if x < 514 else 31-((x-514)/150)**2*17  # noqa: E731
    xs, corrimao = range(214, 665, 6), range(214, 648, 6)
    # Gurupés (o mastro deitado da proa), estai e bandeirola.
    corpo.alpha_composite(relevo(poligono((114, 40), [(0, 25), (109, 1), (111, 5), (2, 38)]), mix(c.fundo, m, .45), 1.6, .6, tinta), (610, 0))
    # Amurada: corrimão com balaústres vazados.
    postes = [[(x, conves(x)-9), (x, conves(x)+2)] for x in range(226, 652, 12)]
    corpo.alpha_composite(relevo(ImageChops.lighter(tracos(q, postes, 3), tracos(q, [[(x, conves(x)-10) for x in corrimao]], 4)), m, 1.2, .55, tinta))
    # Casco: castelo de popa alto, convés em curva e proa que sobe e recua até a água.
    popa = [(48, 8), (212, 8), (214, conves(214))]
    proa = curva([(664, 11), (654, 34), (634, 58), (604, 84)], False)
    casco = poligono(q, [*popa, *[(x, conves(x)) for x in xs], *proa, (66, 84), (54, 50)])
    corpo.alpha_composite(peca(casco, tabuas(q, c), (tinta, 1), (m, 1)))
    # Cinta pintada que acompanha o convés e o friso do castelo.
    cinta = poligono(q, [(214, conves(214)+2), *[(x, conves(x)+2) for x in xs if x < 655], (652, conves(652)+6), *[(x, conves(x)+5) for x in reversed(xs) if x < 652]])
    pintar(corpo, c.realce, cinta)
    corpo.alpha_composite(relevo(poligono((178, 6), [(0, 0), (178, 0), (175, 6), (3, 6)]), m, 1.5, .6, tinta), (40, 4))
    nome = mascara((130, 18), lambda d, k: d.rounded_rectangle((0, 0, 130*k-1, 18*k-1), 4*k, fill=255))
    corpo.alpha_composite(peca(nome, degrade((130, 18), c.titulo, c.titulo2), (tinta, 1), (m, 1)), (82, 14))
    ferro = ancora(24)
    corpo.alpha_composite(relevo(engrossar(ferro, 1), mix(m, BRANCO, .1), 1.2, .6, tinta), (616, 29))
    # Barras: a ponta direita acompanha a curva da proa.
    f_hp = poligono((384, 17), [(3, 0), (384, 0), (374, 17), (3, 17), (0, 14), (0, 3)])
    f_mp = poligono((364, 13), [(3, 0), (364, 0), (354, 13), (3, 13), (0, 10), (0, 3)])
    berco(corpo, f_hp, (226, 42), m)
    berco(corpo, f_mp, (226, 65), m)
    # O mar, por cima do fundo do casco.
    x = np.arange(20, 668, 2)
    fim = np.clip(np.minimum(x-20, 666-x)/34, 0, 1)
    mar = poligono((L, 12), [*zip(x, 11-fim*(5.6-2.2*np.sin(x/7.5))), (666, 12), (20, 12)])
    pintar(corpo, tinta, mar, (0, 77))
    pintar(corpo, degrade((L, 12), c.mp, mix(c.mp, PRETO, .45)), mar, (0, 78))
    pintar(corpo, mix(c.mp, BRANCO, .65), ImageChops.subtract(mar, ImageChops.offset(mar, 0, 1)), (0, 78))
    corpo.alpha_composite(leme(c), (0, 0))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(226, 42, *par_de_barras(f_hp, c.hp)), "mp": Barra(226, 65, *agua(par_de_barras(f_mp, c.mp))),
            "cargas": Barra(98, 45, *cargas(lambda aceso: vigia(c, aceso), 20)),
        },
        textos={"nivel": (44, 44), "nome": (147, 23), "hp": (416, 50), "mp": (406, 71)},
        icones={"lider": (232, 8), "estado": (258, 9), "elemento": (282, 9), "asas": (304, 7)},
        buffs=(226, -40, 18),
        moldura=escotilha(c, 90, 74),
        moldura_em=(16, 0),
    )


def vigia(c: Cores, aceso: bool) -> Image.Image:
    """Vigia redonda do castelo; acesa, tem luz dentro."""
    m, q = metal(c), (17, 17)
    im = relevo(disco(q, 8.5, 8.5, 8.5), m, 1.5, .6, mix(c.borda, PRETO, .85))
    pintar(im, mix(c.painel, PRETO, .75), disco(q, 8.5, 8.5, 5.6))
    if aceso:
        pintar(im, degrade(q, mix(c.realce, BRANCO, .6), c.realce), disco(q, 8.5, 8.5, 4.8))
    pintar(im, mix(m, PRETO, .7) if aceso else mix(m, PRETO, .5), tracos(q, [[(8.5, 3.5), (8.5, 13.5)], [(3.5, 8.5), (13.5, 8.5)]], 1.1))
    return im
