"""Cristal: uma gema com o nome, coroada de cristais, que dispara o HP e o MP como duas lascas compridas."""
from __future__ import annotations

from collections.abc import Callable
from math import hypot

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .base import ALVO, EM_CIMA, EMBAIXO, FOTO, RGB, Barra, Cores, Modelo, luz, mix, modelo
from .traco import BRANCO, PRETO, calha, cargas, degrade, furar, mascara, metal, par_de_barras, pintar, poligono, por

Ponto = tuple[float, float]
Pontos = list[Ponto]
Pincel = Callable[..., None]
LUZ = (-.55, -.835)  # de cima e da esquerda


def tinta(c: Cores) -> RGB:
    return mix(metal(c), PRETO, .86)


def tom(c: Cores, v: float, h: float) -> RGB:
    """Luz `v` (-1 a 1) sobre a mistura das duas cores do cristal: 0 é a borda do tema, 1 a outra."""
    m = metal(c)
    longe = sum(abs(a-b) for a, b in zip(m, c.realce)) > 150
    outra = c.realce if longe else mix(c.titulo, BRANCO, .22)
    cor = mix(m, outra, max(0, min(1, h)))
    return mix(cor, BRANCO, min(1, v)*.85) if v > 0 else mix(cor, PRETO, min(1, -v)*.8)


def vidro_escuro(c: Cores) -> tuple[RGB, RGB]:
    if luz(c.fundo) >= 150:
        return mix(c.titulo2, PRETO, .1), mix(c.titulo2, PRETO, .38)
    return c.fundo, c.fundo2


def facetado(im: Image.Image, area: tuple[int, int, int, int], desenho: Callable[[Pincel], None]) -> None:
    """Muitas facetas de uma vez: `desenho(p)` chama p(pontos, cor[, largura da linha]) e a borda sai suave."""
    k, (x0, y0, w, h) = 4, area
    tela = Image.new("RGBA", (w*k, h*k))
    d = ImageDraw.Draw(tela)

    def p(pontos: Pontos, cor: RGB, linha: float = 0) -> None:
        q = [((x-x0)*k, (y-y0)*k) for x, y in pontos]
        if linha:
            d.line(q, fill=(*cor, 255), width=round(linha*k), joint="curve")
        else:
            d.polygon(q, fill=(*cor, 255))
    desenho(p)
    im.alpha_composite(tela.convert("RGBa").resize((w, h), Image.Resampling.BOX).convert("RGBA"), (x0, y0))


def lasca(p: Pincel, c: Cores, b: Ponto, t: Ponto, w: float, h: float = 0, ombro: float = .6, base: float = .7) -> None:
    """Prisma de quartzo de `b` até a ponta `t`: dois lados do corpo e a ponta facetada. `h` é o matiz."""
    dx, dy = t[0]-b[0], t[1]-b[1]
    n = (-dy/hypot(dx, dy), dx/hypot(dx, dy))
    n = n if n[0]*LUZ[0]+n[1]*LUZ[1] >= 0 else (-n[0], -n[1])  # o lado +1 é o iluminado
    f = lambda u, v: (b[0]+dx*u+n[0]*w*v, b[1]+dy*u+n[1]*w*v)  # noqa: E731
    brilho = n[0]*LUZ[0]+n[1]*LUZ[1]
    quilha, fim = .22, min(.97, ombro+(1-ombro)*.3)
    contorno = [f(0, base), f(ombro, 1), f(1, 0), f(ombro+.02, -1), f(0, -base)]
    p([*contorno, contorno[0], contorno[1]], tinta(c), 2.2)
    p(contorno, tom(c, 0, h))
    p([f(0, base), f(ombro, 1), f(fim, quilha), f(0, quilha*base)], tom(c, .12+.4*brilho, h))
    p([f(0, quilha*base), f(fim, quilha), f(ombro+.02, -1), f(0, -base)], tom(c, -.15-.5*brilho, h+.18))
    p([f(ombro, 1), f(1, 0), f(fim, quilha)], tom(c, .55+.35*brilho, h))
    p([f(fim, quilha), f(1, 0), f(ombro+.02, -1)], tom(c, -.2*brilho, h))
    p([f(.03, quilha*base), f(fim, quilha), f(.97, 0)], tom(c, .85, h), .7)


def aro(p: Pincel, c: Cores, fora: Pontos, dentro: Pontos, partes: list[int]) -> None:
    """Lapidação entre dois polígonos: cada lado vira triângulos com inclinações diferentes."""
    n = len(fora)
    x0, x1 = min(a for a, _ in fora), max(a for a, _ in fora)
    p([*fora, fora[0], fora[1]], tinta(c), 2.4)
    meio = lambda a, b, t: (a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t)  # noqa: E731
    for i in range(n):
        a0, a1, b0, b1 = fora[i], fora[(i+1) % n], dentro[i], dentro[(i+1) % n]
        dx, dy = a1[0]-a0[0], a1[1]-a0[1]
        v = (dy*LUZ[0]-dx*LUZ[1])/hypot(dx, dy)
        for j in range(partes[i]):
            a, b = meio(a0, a1, j/partes[i]), meio(a0, a1, (j+1)/partes[i])
            e, f = meio(b0, b1, j/partes[i]), meio(b0, b1, (j+1)/partes[i])
            m, h = meio(e, f, .5), (a[0]-x0)/(x1-x0)*.9
            p([a, b, m], tom(c, .08+.5*v+((i*3+j*2) % 3-1)*.1, h))
            p([a, m, e], tom(c, .25+.45*v, h-.12))
            p([b, m, f], tom(c, -.2+.45*v, h+.2))
            p([a, m, b], tom(c, .4+.4*v, h), .5)
    p([*fora, fora[0]], tom(c, .5, 0), .8)
    p([*dentro, dentro[0], dentro[1]], tom(c, .5, .5), 2.6)
    p([*dentro, dentro[0], dentro[1]], tinta(c), 1.2)


def caco(im: Image.Image, c: Cores, pontos: Pontos, *facetas: tuple[Pontos, int]) -> None:
    """Vidro escuro com reflexos retos e bastante apagados, para o texto."""
    por(im, pontos, vidro_escuro(c), (tinta(c), 1), (tom(c, -.15, .3), 1))
    dentro = poligono(im.size, pontos).filter(ImageFilter.MinFilter(5))
    luzes = mascara(im.size, lambda d, k: [d.polygon([(x*k, y*k) for x, y in f], fill=forca) for f, forca in facetas])
    pintar(im, tom(c, .4, .2), ImageChops.multiply(luzes, dentro))


def prisma(im: Image.Image, c: Cores, x: int, y: int, size: tuple[int, int], pontos: Pontos, cor: RGB, matiz: float) -> Barra:
    """Barra lapidada, já com o encaixe no corpo."""
    w, h = size
    forma = poligono(size, pontos)
    vazia, cheia = par_de_barras(forma, cor)
    if h > 5:
        for tinta_, forca, desvio in ((PRETO, 44, 0), (BRANCO, 58, 13)):
            facetas = mascara(size, lambda d, k: [d.polygon([(a*k, h*k), ((a+13)*k, h*k), ((a+13+h*.4)*k, h*.36*k)], fill=forca)
                                                  if not desvio else d.polygon([(a*k, 0), ((a+9)*k, 0), ((a+5)*k, h*.36*k), ((a-4)*k, h*.36*k)], fill=forca)
                                                  for a in range(desvio, w, 28)])
            pintar(cheia, tinta_, ImageChops.multiply(facetas, forma))
    calha(im, forma, x, y, tom(c, .1, matiz), tinta(c))
    return Barra(x, y, vazia, cheia)


def carga(c: Cores, aceso: bool) -> Image.Image:
    """Losango lapidado em quatro facetas."""
    im = Image.new("RGBA", (13, 13))
    q = [(6.5, .8), (12.2, 6.5), (6.5, 12.2), (.8, 6.5)]

    def desenho(p: Pincel) -> None:
        p([(6.5, 0), (13, 6.5), (6.5, 13), (0, 6.5)], tinta(c))
        for i, v in enumerate((.25, -.45, -.1, .75)):
            cor = mix(c.realce, BRANCO if v > 0 else PRETO, abs(v)*.8) if aceso else mix(mix(c.painel, c.slot_borda, .5), BRANCO if v > 0 else PRETO, abs(v)*.4)
            p([q[i], q[(i+1) % 4], (6.5, 6.5)], cor)
    facetado(im, (0, 0, 13, 13), desenho)
    return im


def octogono(cx: float, cy: float, a: float, b: float, n: float) -> Pontos:
    return [(cx-a+n, cy-b), (cx+a-n, cy-b), (cx+a, cy-b+n), (cx+a, cy+b-n), (cx+a-n, cy+b), (cx-a+n, cy+b), (cx-a, cy+b-n), (cx-a, cy-b+n)]


GARRAS = (((40, 66), (3, 80), 5, .3), ((44, 70), (9, 93), 7.5, .2), ((40, 60), (5, 66), 4, .1), ((40, 28), (5, 20), 4.5, 0),
          ((46, 32), (13, 6), 7.5, .1), ((76, 32), (109, 6), 7.5, .6), ((78, 64), (110, 92), 7.5, .8), ((84, 60), (112, 79), 4.5, 1),
          ((58, 74), (31, 95), 5, .4), ((64, 74), (92, 95), 5, .9))
COROA = (((47, 21), (31, 7), 4.6, 0), ((75, 21), (91, 7), 4.6, 1), ((53, 22), (44.5, 3), 4.8, .1), ((69, 22), (77.5, 3), 4.8, .8), ((61, 24), (61, 1), 5.6, .2))


def gema(im: Image.Image, c: Cores) -> None:
    """Moldura da foto do jogador (centro em x = 61): gema lapidada, garras e coroa."""
    def desenho(p: Pincel) -> None:
        for b, t, w, h in GARRAS:
            lasca(p, c, b, t, w, h)
        aro(p, c, octogono(61, 49.5, 44, 41, 21), octogono(61, 49, 33, 33, 17), [3, 2, 3, 2, 3, 2, 3, 2])
    facetado(im, (0, 0, 114, 96), desenho)
    forrar(im, c, *FOTO)
    furar(im, poligono(im.size, octogono(61, 49, 32.6, 32.6, 16.8)))

    def alto(p: Pincel) -> None:
        for b, t, w, h in COROA:
            lasca(p, c, b, t, w, h, .5, .6)
        faixa = [(42, 17), (80, 17), (76, 22), (61, 26), (46, 22), (42, 17), (80, 17)]
        p(faixa, tinta(c), 2.2)
        p(faixa[:5], tom(c, .15, 0))
        p([(61, 17), (80, 17), (76, 22), (61, 26)], tom(c, -.35, .5))
        p([(43, 17.4), (79, 17.4)], tom(c, .9, 0), .9)
        for q, v in (([(61, 15), (67, 20.5), (61, 26), (55, 20.5)], -1), ([(61, 16), (65.8, 20.5), (61, 25), (56.2, 20.5)], 0),
                     ([(61, 16), (61, 20.5), (56.2, 20.5)], .8), ([(61, 20.5), (65.8, 20.5), (61, 25)], -.5)):
            p(q, tom(c, v, 1) if v > -1 else tinta(c))
    facetado(im, (24, 0, 76, 30), alto)


def forrar(im: Image.Image, c: Cores, x: int, y: int, w: int, h: int) -> None:
    """Escurece por baixo os vãos entre os cristais, por onde sobraria um canto da foto."""
    fundo = Image.new("RGBA", im.size)
    fundo.paste((*tinta(c), 255), (x, y, x+w, y+h))
    fundo.alpha_composite(im)
    im.paste(fundo)


def agulha(im: Image.Image, c: Cores, x: int, y: int, w: int) -> None:
    """Fio de gelo que afina para a direita."""
    pintar(im, degrade((w, 2), tom(c, .5, 0), tom(c, .1, .5), tom(c, -.4, 1), horizontal=True), poligono((w, 2), [(0, 0), (w, 0), (w, 1), (0, 2)]), (x, y))


@modelo("cristal", "Cristal", EM_CIMA)
def em_cima(c: Cores) -> Modelo:
    im = Image.new("RGBA", (292, 96))
    caco(im, c, [(88, 6), (260, 3), (291, 30), (283, 56), (287, 84), (190, 87), (178, 83), (88, 85)],
         ([(88, 3), (200, 3), (140, 42)], 26), ([(200, 3), (262, 3), (236, 36)], 12), ([(262, 3), (292, 30), (284, 56), (236, 36)], 32),
         ([(140, 42), (236, 36), (190, 90)], 14), ([(88, 60), (140, 42), (160, 90), (88, 90)], 20))
    agulha(im, c, 104, 22, 152)
    agulha(im, c, 104, 62, 128)
    hp = prisma(im, c, 110, 26, (170, 14), [(0, 0), (160, 0), (170, 5.5), (154, 14), (0, 14)], c.hp, .9)
    mp = prisma(im, c, 110, 46, (160, 11), [(0, 0), (145, 0), (160, 7), (154, 11), (0, 11)], c.mp, 0)
    gema(im, c)
    return Modelo(
        corpo=im,
        barras={"hp": hp, "mp": mp, "cargas": Barra(116, 68, *cargas(lambda aceso: carga(c, aceso), 14))},
        textos={"nivel": (128, 14), "nome": (196, 14), "hp": (190, 33), "mp": (184, 51)},
        icones={"elemento": (198, 66), "asas": (219, 64), "lider": (14, 1), "estado": (89, 73)},
    )


@modelo("cristal", "Cristal", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    im = Image.new("RGBA", (740, 88))
    raios = (((60, 26), (40, 3), 6.5, .05), ((172, 26), (194, 4), 6.5, .6), ((84, 26), (74, 1), 7.5, .1), ((148, 26), (160, 1), 7.5, .5), ((116, 28), (116, 0), 9, .2),
             ((50, 38), (8, 24), 6, 0), ((50, 54), (10, 70), 6, .3), ((50, 46), (1, 46), 8, .1),
             ((64, 66), (48, 87), 6, .3), ((90, 66), (82, 87), 5.5, .4), ((142, 66), (150, 87), 5.5, .8), ((168, 66), (186, 87), 6, 1))

    def desenho(p: Pincel) -> None:
        # As duas lascas compridas passam por trás da gema.
        lasca(p, c, (150, 58.5), (640, 58.5), 11, .1, .87, 1)
        lasca(p, c, (150, 35.5), (738, 35.5), 14, .6, .88, 1)
        for b, t, w, h in raios:
            lasca(p, c, b, t, w, h)
        for b, t, w, h in (((676, 17), (712, 11), 3.4, .7), ((668, 58), (700, 62), 3.6, .3), ((714, 52), (732, 55), 2.4, .8), ((640, 12), (658, 9), 2.4, .2)):
            lasca(p, c, b, t, w, h, .45, .15)
        aro(p, c, [(34, 46), (58, 19), (178, 19), (202, 46), (178, 73), (58, 73)], [(43, 46), (62, 25), (174, 25), (193, 46), (174, 67), (62, 67)], [2, 6, 2, 2, 6, 2])
    facetado(im, (0, 0, 740, 88), desenho)
    caco(im, c, [(43, 46), (62, 25), (174, 25), (193, 46), (174, 67), (62, 67)],
         ([(43, 46), (62, 25), (120, 25), (90, 46)], 26), ([(120, 25), (174, 25), (193, 46), (150, 46)], 14), ([(90, 46), (150, 46), (120, 67)], 10))
    agulha(im, c, 62, 46, 112)
    hp = prisma(im, c, 197, 27, (480, 17), [(0, 0), (446, 0), (480, 8.5), (446, 17), (16, 17)], c.hp, .9)
    mp = prisma(im, c, 195, 52, (396, 13), [(12, 0), (370, 0), (396, 6.5), (370, 13), (0, 13)], c.mp, 0)
    quadro = Image.new("RGBA", (114, 96))
    gema(quadro, c)
    return Modelo(
        corpo=im,
        barras={"hp": hp, "mp": mp, "cargas": Barra(90, 50, *cargas(lambda aceso: carga(c, aceso), 16))},
        textos={"nome": (118, 36), "nivel": (74, 56), "hp": (420, 35), "mp": (400, 58)},
        icones={"lider": (222, 72), "estado": (246, 72), "elemento": (267, 72), "asas": (288, 68)},
        buffs=(214, -40, 18),
        moldura=quadro.crop((2, 0, 112, 96)), moldura_em=(2, 0),
    )


@modelo("cristal", "Cristal", ALVO)
def alvo(c: Cores) -> Modelo:
    im = Image.new("RGBA", (294, 90))
    caco(im, c, [(68, 8), (242, 6), (264, 11), (293, 38), (262, 62), (176, 69), (164, 72), (68, 70)],
         ([(68, 6), (170, 6), (124, 40)], 28), ([(170, 6), (242, 6), (206, 38)], 12), ([(206, 38), (264, 10), (293, 38)], 32),
         ([(124, 40), (206, 38), (170, 74)], 16), ([(68, 42), (124, 40), (136, 74), (68, 74)], 22))
    agulha(im, c, 94, 24, 150)
    hp = prisma(im, c, 94, 28, (176, 13), [(0, 0), (160, 0), (176, 6.5), (163, 13), (0, 13)], c.hp, .9)
    mp = prisma(im, c, 94, 46, (164, 10), [(0, 0), (157, 0), (164, 2.5), (147, 10), (0, 10)], c.mp, 0)
    fio = prisma(im, c, 94, 61, (126, 3), [(0, 0), (126, 0), (120, 3), (0, 3)], c.exp, .6)
    garras = (((24, 30), (-8, 7), 8.5, 0), ((20, 40), (-6, 25), 4.5, .1), ((30, 20), (12, 2), 7, .05), ((52, 30), (82, 6), 8.5, .4), ((46, 20), (63, 2), 7, .3),
              ((52, 54), (81, 79), 8.5, .95), ((46, 64), (62, 86), 6.5, .8), ((24, 54), (-8, 79), 8.5, .45), ((30, 64), (13, 87), 6.5, .6), ((20, 46), (-6, 60), 4.5, .25))

    def hexagono(a: float, b: float) -> Pontos:
        return [(48, 42-a), (48+a, 42-b), (48+a, 42+b), (48, 42+a), (48-a, 42+b), (48-a, 42-b)]

    def desenho(p: Pincel) -> None:
        for b, t, w, h in garras:
            lasca(p, c, (b[0]+10, b[1]), (t[0]+10, t[1]), w, h)
        aro(p, c, hexagono(37, 20), hexagono(29.5, 17), [2, 3, 2, 2, 3, 2])
    facetado(im, (0, 0, 96, 90), desenho)
    forrar(im, c, 15, 9, 66, 66)
    furar(im, poligono(im.size, hexagono(29.1, 16.8)))
    return Modelo(
        corpo=im,
        barras={"hp": hp, "mp": mp, "terceira": fio},
        textos={"nivel": (108, 15), "nome": (170, 15), "hp": (174, 34), "mp": (168, 51), "terceira": (238, 62)},
        icones={"asas": (225, 4), "elemento": (246, 9), "estado": (262, 70)},
        buffs=(94, 74, 16),
        corpo_em=(6, 0),
    )
