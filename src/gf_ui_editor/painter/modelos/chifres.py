"""Chifres: um elmo no meio com dois chifres enormes; HP e MP correm por dentro deles até quase a ponta."""
from __future__ import annotations

from collections.abc import Sequence
from math import cos, pi, sin

import numpy as np
from PIL import Image, ImageChops

from .base import ALVO, EM_CIMA, EMBAIXO, RGB, Barra, Cores, Modelo, mix, modelo
from .navio import Pontos, berco, curva, disco, engrossar, metal, por_foto, relevo, tracos
from .traco import BRANCO, PRETO, cargas, degrade, encolher, furar, par_de_barras, pintar, poligono


def tons(c: Cores) -> tuple[RGB, RGB, RGB]:
    """(contorno, metal, osso do chifre)."""
    m = metal(c)
    return mix(m, PRETO, .86), m, mix(m, BRANCO, .3)


def escamas(size: tuple[int, int], alto: RGB, baixo: RGB, passo: tuple[int, int] = (14, 8)) -> Image.Image:
    """Degradê com escamas de serpente em fio fino."""
    w, h = size
    pw, ph = passo
    a = np.asarray(degrade(size, alto, baixo)).astype("float32")
    y, x = np.mgrid[:h, :w]
    u = ((x+(y//ph % 2)*pw/2) % pw-pw/2+.5)/(pw/2)
    perto = np.abs(y % ph-(ph-1)*(1-np.abs(u)**1.7))
    f = np.clip(1.25-perto, 0, 1)[..., None]*.16
    return Image.fromarray((a+(255-a)*f).astype("uint8"))


def chapa(size: tuple[int, int], pontos: Pontos, c: Cores) -> Image.Image:
    """Lâmina de escamas com filete de metal e um respiro escuro por dentro dele."""
    contorno, m, _ = tons(c)
    forma = poligono(size, pontos)
    im = relevo(forma, m, 1.3, .5, contorno)
    pintar(im, mix(c.titulo2, PRETO, .55), encolher(forma, 2))
    pintar(im, escamas(size, c.titulo, c.titulo2), encolher(forma, 3))
    return im


def gema(c: Cores, w: int, h: int, cor: RGB | None = None) -> Image.Image:
    """Losango facetado num aro de metal."""
    contorno, m, _ = tons(c)
    cor = cor or c.realce
    q, x, y = (w, h), w/2, h/2
    los = lambda n: [(x, n), (w-n, y), (x, h-n), (n, y)]  # noqa: E731
    im = relevo(poligono(q, los(0)), m, 1.2, .55, contorno)
    pintar(im, contorno, poligono(q, los(2.6)))
    d = 3.6
    facetas = ((((x, d), (d, y), (x, y)), mix(cor, BRANCO, .55)), (((x, d), (w-d, y), (x, y)), mix(cor, BRANCO, .15)),
               (((x, h-d), (d, y), (x, y)), mix(cor, PRETO, .2)), (((x, h-d), (w-d, y), (x, y)), mix(cor, PRETO, .5)))
    for pontos, tinta in facetas:
        pintar(im, tinta, poligono(q, pontos))
    return im


def gema_de_carga(c: Cores, acesa: bool) -> Image.Image:
    contorno, m, _ = tons(c)
    if acesa:
        return gema(c, 14, 14)
    q = (14, 14)
    los = lambda n: poligono(q, [(7, n), (14-n, 7), (7, 14-n), (n, 7)])  # noqa: E731
    im = Image.new("RGBA", q)
    pintar(im, contorno, los(0))
    pintar(im, mix(m, PRETO, .2), los(1.2))
    pintar(im, mix(c.painel, PRETO, .55), los(2.8))
    return im


def _costas(eixo: Pontos, grosso: Sequence[float]) -> tuple[np.ndarray, ...]:
    """(meio, tangente, raio, um lado, outro lado) de uma peça que segue uma linha com grossura variável."""
    p = np.array(curva(eixo, False, 16))
    t = np.gradient(p, axis=0)
    t /= np.maximum(np.hypot(*t.T), 1e-6)[:, None]
    normal = np.stack([-t[:, 1], t[:, 0]], -1)
    r = np.interp(np.linspace(0, 1, len(p)), np.linspace(0, 1, len(grosso)), grosso)[:, None]/2
    return p, t, r, p+normal*r, p-normal*r


def corno(size: tuple[int, int], eixo: Pontos, grosso: Sequence[float]) -> Image.Image:
    *_, a, b = _costas(eixo, grosso)
    return poligono(size, [*map(tuple, a), *map(tuple, b[::-1])])


def chifre(size: tuple[int, int], eixo: Pontos, grosso: Sequence[float], c: Cores, aneis: tuple[float, float] | None = (.1, .9), n: int = 14) -> Image.Image:
    """Chifre em volta de uma linha, que vai da raiz à ponta, com sulcos atravessados."""
    contorno, _, osso = tons(c)
    p, t, r, a, b = _costas(eixo, grosso)
    forma = corno(size, eixo, grosso)
    tinta = degrade(size, mix(osso, BRANCO, .2), mix(osso, PRETO, .22))
    im = relevo(forma, tinta, max(1.4, max(grosso)/9), .62, contorno)
    if aneis:
        riscos = []
        for k in np.linspace(*aneis, n):
            i = min(len(p)-2, int(k*(len(p)-1)))
            meio = p[i]+t[i]*r[i]*.45
            riscos.append(curva([tuple(a[i]), tuple(meio), tuple(b[i])], False, 6))
        sulco = ImageChops.multiply(tracos(size, riscos, 1.3), encolher(forma, 1))
        pintar(im, mix(osso, PRETO, .62), sulco.point(lambda v: v*3//4))
        pintar(im, mix(osso, BRANCO, .6), ImageChops.multiply(ImageChops.offset(sulco, 1, 1), encolher(forma, 2)).point(lambda v: v//3))
    return im


def espelho(im: Image.Image) -> Image.Image:
    return im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)


def serpente(c: Cores, n: int, r: float) -> tuple[Image.Image, Image.Image]:
    """(aro, buraco): a serpente que morde a própria cauda em volta da foto, com a cabeça embaixo."""
    contorno, m, _ = tons(c)
    q, o = (n, n+4), n/2
    y, x = np.mgrid[:n+4, :n]+.5
    d, ang = np.hypot(x-o, y-o), np.arctan2(y-o, x-o)
    aro = ImageChops.subtract(disco(q, o, o, r+9), disco(q, o, o, r))
    # Escamas em espinha: dois riscos por gomo que se juntam no dorso.
    v = (d-r-4.5)/4.5
    fase = (ang*(r+4.5)-np.abs(v)*3.4) % (2*pi*(r+4.5)/34)
    tinta = np.asarray(Image.new("RGB", q, m)).astype("float32")*np.where(fase < 1.3, .5, np.where(fase < 2.6, 1.16, 1))[..., None]
    im = relevo(aro, Image.fromarray(tinta.clip(0, 255).astype("uint8")), 2.2, .6, contorno)
    # Cabeça de perfil, de boca na cauda, e os dois olhos.
    y0 = o+r+4.5
    cabeca = poligono(q, curva([(o-17, y0), (o-9, y0-5.5), (o+1, y0-7.5), (o+10, y0-5.5), (o+14, y0), (o+10, y0+5.5), (o+1, y0+7.5), (o-9, y0+5.5)]))
    im.alpha_composite(relevo(cabeca, mix(m, BRANCO, .12), 2, .6, contorno))
    for s in (-1, 1):
        pintar(im, contorno, disco(q, o+1, y0+3.4*s, 2.2))
        pintar(im, mix(c.realce, BRANCO, .35), disco(q, o+1, y0+3.4*s, 1.4))
        pintar(im, mix(m, PRETO, .6), disco(q, o-10, y0+1.5*s, .9))
    return im, ImageChops.subtract(disco(q, o, o, r-1), engrossar(cabeca, 1).crop((1, 1, n+1, n+5)))


def fundo_da_foto(size: tuple[int, int], x: int, y: int, lado: int, c: Cores, em_cima: bool = False) -> Image.Image:
    """Placa de escamas que tapa a foto quadrada inteira, com lóbulos nos cantos de baixo (e nos de cima, se pedido)."""
    q, f = size, lado+2
    lobo = curva([(x-5, y+f-24), (x+4, y+f-26), (x+27, y+f-1), (x+24, y+f+4), (x+9, y+f+3), (x-3, y+f-9)])
    forma = ImageChops.lighter(poligono(q, lobo), poligono(q, [(2*x+lado-a, b) for a, b in lobo]))
    if em_cima:
        for pontos in (lobo, [(2*x+lado-a, b) for a, b in lobo]):
            forma = ImageChops.lighter(forma, poligono(q, [(a, 2*y+lado-b) for a, b in pontos]))
    forma.paste(255, (x-1, y-1, x+lado+1, y+lado+1))
    contorno, m, _ = tons(c)
    im = relevo(forma, m, 1.3, .5, contorno)
    pintar(im, mix(c.titulo2, PRETO, .55), encolher(forma, 2))
    pintar(im, escamas(q, c.titulo, c.titulo2), encolher(forma, 3))
    return im


def foto_chifres(c: Cores) -> tuple[Image.Image, Image.Image]:
    """Moldura da foto: (desenho, buraco), com o centro da foto em (50, 45)."""
    q = (100, 94)
    im = fundo_da_foto(q, 12, 7, 76, c)
    aro, dentro = serpente(c, 90, 34.5)
    im.alpha_composite(aro, (5, 0))
    # Chifres: raiz dos lados do aro, sobem e quase se tocam em cima.
    lado = chifre(q, [(9, 42), (6, 28), (12, 15), (24, 6), (42, 3)], [13, 14, 13, 9, 1], c, (.2, .74), 6)
    raiz = poligono(q, [(1, 36), (16, 37), (15, 46), (3, 47)])
    lado.alpha_composite(relevo(raiz, mix(c.titulo, BRANCO, .15), 1.4, .5, tons(c)[0]))
    im.alpha_composite(lado)
    im.alpha_composite(espelho(lado))
    im.alpha_composite(gema(c, 15, 19), (43, 0))
    buraco = Image.new("L", q)
    buraco.paste(dentro, (5, 0))
    buraco = ImageChops.subtract(buraco, poligono(q, [(50.5, 0), (58, 9.5), (50.5, 19), (43, 9.5)]))
    furar(im, buraco)
    return im, buraco


def lamina(w: int, h: int, n: int) -> Image.Image:
    """Barra que termina em fio de lâmina: o dorso desce em curva até a ponta."""
    return poligono((w, h), [(0, 0), (w-n, 0), *[(w-n+n*t, (h-1)*t**1.8) for t in np.linspace(0, 1, 12)], (w, h), (0, h)])


def cauda(w: int, h: int, n: int) -> Image.Image:
    """Barra que afina dos dois lados, como a cauda da serpente."""
    t = np.linspace(0, 1, 12)
    cima = [(w-n+n*k, h/2*(1-(1-k)**.7)) for k in t]
    return poligono((w, h), [(0, 0), *cima, *[(x, h-y) for x, y in cima[::-1]], (0, h)])


def escamada(par: tuple[Image.Image, Image.Image], meio: int) -> tuple[Image.Image, Image.Image]:
    """Riscos de escama na barra cheia, que somem perto do número."""
    vazia, cheia = par
    a = np.asarray(cheia).copy()
    h, w = a.shape[:2]
    y, x = np.mgrid[:h, :w]
    f = (np.floor(x+np.abs(y-h/2+.5)*1.1) % 8 == 0)*np.clip((np.abs(x-meio)-36)/24, 0, 1)*.34
    a[..., :3] = (a[..., :3]*(1-f[..., None])).astype("uint8")
    return vazia, Image.fromarray(a)


@modelo("chifres", "Chifres", EM_CIMA)
def em_cima(c: Cores) -> Modelo:
    """Foto cercada pela serpente e pelos chifres; nome em ponta de lança, HP em lâmina, MP em cauda."""
    _, m, _ = tons(c)
    L, A = 270, 96
    corpo = Image.new("RGBA", (L, A))
    corpo.alpha_composite(chapa((168, 23), [(0, 0), (156, 0), (168, 11.5), (156, 23), (0, 23)], c), (92, 2))
    corpo.alpha_composite(chapa((112, 21), [(0, 0), (100, 0), (112, 10.5), (100, 21), (0, 21)], c), (84, 70))
    f_hp, f_mp = lamina(150, 14, 22), cauda(150, 11, 30)
    berco(corpo, f_hp, (113, 30), m)
    berco(corpo, f_mp, (113, 52), m)
    quadro, buraco = foto_chifres(c)
    por_foto(corpo, quadro, buraco, (11, 0))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(113, 30, *par_de_barras(f_hp, c.hp)), "mp": Barra(113, 52, *escamada(par_de_barras(f_mp, c.mp), 66)),
            "cargas": Barra(114, 74, *cargas(lambda acesa: gema_de_carga(c, acesa), 14)),
        },
        textos={"nivel": (126, 14), "nome": (192, 14), "hp": (180, 37), "mp": (179, 57)},
        icones={"elemento": (200, 73), "asas": (220, 71), "lider": (0, 0), "estado": (94, 80)},
    )


@modelo("chifres", "Chifres", ALVO)
def alvo(c: Cores) -> Modelo:
    """Olho de serpente com a foto na íris, e a placa em lâmina."""
    contorno, m, _ = tons(c)
    L, A = 282, 84
    q = (L, A)
    corpo = Image.new("RGBA", q)
    lado = [(262, 7), (268, 20), (276, 34), (281, 45), (270, 65), (70, 65), (70, 7)]
    corpo.alpha_composite(chapa(q, lado, c))
    f_hp, f_mp, f_3 = lamina(150, 13, 18), cauda(150, 9, 26), Image.new("L", (124, 3), 255)
    berco(corpo, f_hp, (109, 28), m)
    berco(corpo, f_mp, (109, 46), m)
    pintar(corpo, contorno, Image.new("L", (126, 5), 255), (108, 58))
    n, x0, y0 = 104, 52, 42
    olho = fundo_da_foto((n, A), 19, 9, 66, c, em_cima=True)
    t = np.linspace(-1, 1, 40)
    cilio = lambda a, b: [(x0+a*k, y0-b*(1-abs(k)**2.25)) for k in t]+[(x0+a*k, y0+b*(1-abs(k)**2.25)) for k in t[::-1]]  # noqa: E731
    amendoa = poligono((n, A), cilio(51.5, 37))
    olho.alpha_composite(relevo(amendoa, m, 1.8, .55, contorno))
    iris = poligono((n, A), cilio(45.5, 33.5))
    pintar(olho, contorno, iris)
    miolo = encolher(iris, 1)
    pintar(olho, degrade((n, A), mix(c.realce, BRANCO, .2), mix(c.realce, PRETO, .45)), miolo)
    raios = [[(x0, y0), (x0+50*cos(a+b), y0+50*sin(a+b))] for b in (0, pi) for a in np.linspace(-.6, .6, 9)]
    pintar(olho, mix(c.realce, PRETO, .62), ImageChops.multiply(tracos((n, A), raios, 1.3), miolo))
    aro = ImageChops.subtract(disco((n, A), x0, y0, 36), disco((n, A), x0, y0, 30.5))
    olho.alpha_composite(relevo(aro, m, 1.9, .6, contorno))
    # Pupila em fenda: só as duas pontas, para a foto ficar livre.
    fendas = ImageChops.lighter(*(poligono((n, A), [(x0-3.4, y0+31.5*s), (x0+3.4, y0+31.5*s), (x0, y0+21*s)]) for s in (-1, 1)))
    buraco = ImageChops.subtract(disco((n, A), x0, y0, 30), fendas)
    pintar(olho, contorno, fendas)
    furar(olho, buraco)
    por_foto(corpo, olho, buraco, (0, 0))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(109, 28, *par_de_barras(f_hp, c.hp)), "mp": Barra(109, 46, *escamada(par_de_barras(f_mp, c.mp), 71)),
            "terceira": Barra(109, 59, *par_de_barras(f_3, c.exp)),
        },
        textos={"nivel": (118, 18), "nome": (190, 18), "hp": (182, 35), "mp": (180, 50), "terceira": (250, 60)},
        icones={"elemento": (238, 68), "asas": (216, 67), "estado": (258, 68)},
        buffs=(104, 68, 16),
        corpo_em=(2, 0),
    )


def elmo(c: Cores) -> Image.Image:
    """Elmo de frente: testa em bico, olhos acesos em fenda e um losango na testa para o nível."""
    contorno, m, _ = tons(c)
    q, x = (104, 60), 52
    dos_dois = lambda pts: [(x-a, b) for a, b in pts]+[(x+a, b) for a, b in reversed(pts)]  # noqa: E731
    calota = poligono(q, dos_dois([(0, 0), (20, 4), (38, 12), (46, 26), (42, 44), (30, 59), (20, 52), (14, 45), (0, 54)]))
    im = relevo(calota, degrade(q, mix(c.titulo, BRANCO, .12), c.titulo2), 3, .5, contorno)
    bico = poligono(q, dos_dois([(0, 0), (20, 4), (38, 12), (47, 26), (43, 34), (26, 33), (9, 41), (0, 58)]))
    im.alpha_composite(relevo(bico, m, 2.4, .55, contorno))
    for s in (-1, 1):
        fenda = poligono(q, [(x+11*s, 46.5), (x+31*s, 36.5), (x+36*s, 38), (x+27*s, 45), (x+14*s, 49)])
        pintar(im, contorno, engrossar(fenda, 1).crop((1, 1, 105, 61)))
        pintar(im, degrade(q, c.realce, mix(c.realce, BRANCO, .5)), fenda)
        pintar(im, mix(m, PRETO, .5), tracos(q, [curva([(x+27*s, 8), (x+34*s, 17), (x+36*s, 29)], False)], 1.2))
    placa = poligono(q, [(x, 2), (x+25, 19), (x, 36), (x-25, 19)])
    im.alpha_composite(relevo(placa, mix(m, BRANCO, .25), 1.2, .5, contorno))
    pintar(im, contorno, encolher(placa, 2))
    pintar(im, degrade(q, c.titulo, mix(c.titulo2, PRETO, .3)), encolher(placa, 3))
    return im


@modelo("chifres", "Chifres", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    contorno, m, _ = tons(c)
    L, A = 760, 90
    meio = L//2
    corpo = Image.new("RGBA", (L, A))
    # Um lado inteiro (chifre e serpente); o outro é o espelho.
    q = (meio, 80)
    lado = Image.new("RGBA", q)
    cobra, grossa = [(300, 68), (262, 72), (232, 64), (204, 70), (178, 65), (146, 69)], [9, 9, 8, 6, 4, 1]
    lado.alpha_composite(chifre(q, cobra, grossa, c, None))
    pintar(lado, c.titulo, corno(q, cobra, [max(0, g-4) for g in grossa]))
    eixo, grosso = [(352, 31), (296, 37), (214, 41), (128, 39), (66, 30), (28, 15), (8, 0)], [32, 34, 33, 32, 27, 14, 1]
    lado.alpha_composite(chifre(q, eixo, grosso, c, (.04, .95), 34))
    dentro = corno(q, eixo, [max(0, g-14) for g in grosso])
    dentro.paste(0, (330, 0, meio, 80))
    dentro.paste(0, (0, 0, 50, 80))
    x, y, x1, y1 = dentro.getbbox()
    f_hp = dentro.crop((x, y, x1, y1))
    berco(lado, f_hp, (x, y), mix(m, PRETO, .35))
    corpo.alpha_composite(lado)
    corpo.alpha_composite(espelho(lado), (meio, 0))
    ponta = [(0, 11), (14, 0), (170, 0), (184, 11), (170, 22), (14, 22)]
    corpo.alpha_composite(chapa((184, 22), ponta, c), (meio-92, 56))
    corpo.alpha_composite(elmo(c), (meio-52, 0))
    f_mp = espelho(f_hp)
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(x, y, *na_forma(f_hp, c.hp)), "mp": Barra(L-x1, y, *na_forma(f_mp, c.mp)),
            "cargas": Barra(meio-40, 76, *cargas(lambda acesa: gema_de_carga(c, acesa), 16)),
        },
        textos={"nivel": (meio, 19), "nome": (meio, 67), "hp": (196, 41), "mp": (L-196, 41)},
        icones={"lider": (622, 66), "estado": (646, 67), "elemento": (666, 67), "asas": (686, 65)},
        buffs=(60, -40, 18),
        moldura=foto_chifres(c)[0],
        moldura_em=(11, 0),
    )


def na_forma(forma: Image.Image, cor: RGB) -> tuple[Image.Image, Image.Image]:
    """Barra cujo volume segue a curva da forma, em vez de linhas retas."""
    q = forma.size
    cheia = relevo(forma, degrade(q, mix(cor, PRETO, .08), mix(cor, BRANCO, .12), horizontal=True), 3.2, .5, None)
    vazia = relevo(forma, degrade(q, mix(cor, PRETO, .88), mix(cor, PRETO, .78)), 3, .3, None)
    return vazia, cheia
