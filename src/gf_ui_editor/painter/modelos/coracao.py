"""Coração: um laço enorme com o nível no nó em coração; HP e MP são as fitas, e o nome fica numa gatinha embaixo."""
from __future__ import annotations

from math import cos, pi, sin

import numpy as np
from PIL import Image, ImageChops

from .base import ALVO, EM_CIMA, EMBAIXO, RGB, Barra, Cores, Modelo, mix, modelo
from .navio import Pontos, curva, disco, engrossar, metal, por_foto, relevo, tracos
from .traco import BRANCO, PRETO, cargas, degrade, encolher, furar, mascara, par_de_barras, pintar, poligono


def tons(c: Cores) -> tuple[RGB, RGB, RGB]:
    """(contorno, tecido do laço, renda clara). O tecido é a cor do título avivada, ou o realce se ele for cinza."""
    contorno = mix(c.titulo2, PRETO, .72)
    alto = max(c.titulo)
    if alto-min(c.titulo) < alto*.35:
        tecido = mix(c.realce, PRETO, .12)
    else:
        tecido = tuple(min(255, round(v*max(1, 185/alto))) for v in c.titulo)
    return contorno, tecido, mix(c.realce, BRANCO, .55)


def contorno_coracao(x: float, y: float, larg: float, alt: float, n: int = 72) -> list[tuple[float, float]]:
    """Coração de `larg` por `alt`, com o meio em (x, y)."""
    t = np.linspace(0, 2*pi, n, endpoint=False)
    px = 16*np.sin(t)**3/32
    py = -(13*np.cos(t)-5*np.cos(2*t)-2*np.cos(3*t)-np.cos(4*t))
    py = (py-py.min())/(py.max()-py.min())-.5
    return list(zip(x+px*larg, y+py*alt))


def capsula(w: int, h: int, r: float | None = None) -> Image.Image:
    return mascara((w, h), lambda d, k: d.rounded_rectangle((0, 0, w*k-1, h*k-1), (h/2 if r is None else r)*k, fill=255))


def estampa(size: tuple[int, int], alto: RGB, baixo: RGB, tinta: RGB) -> Image.Image:
    """Degradê com coraçõezinhos bem apagados."""
    im = degrade(size, alto, baixo).convert("RGBA")
    selo = poligono((9, 8), contorno_coracao(4.5, 4, 8, 7, 24))
    for j, y in enumerate(range(3, size[1]-8, 14)):
        for x in range(4+11*(j % 2), size[0]-9, 22):
            pintar(im, tinta, selo, (x, y))
    return im


def renda(size: tuple[int, int], linha: Pontos, passo: float = 7, r: float = 4) -> Image.Image:
    """Babado: bolinhas a cada `passo` px ao longo de uma linha."""
    p = np.array(linha, float)
    d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    n = max(2, round(d[-1]/passo))
    s = np.linspace(0, d[-1], n, endpoint=False)
    pts = list(zip(np.interp(s, d, p[:, 0]), np.interp(s, d, p[:, 1])))
    return mascara(size, lambda q, k: [q.ellipse(((x-r)*k, (y-r)*k, (x+r)*k, (y+r)*k), fill=255) for x, y in pts])


def laco(c: Cores, w: int, h: int, no: float) -> Image.Image:
    """Laço fofo de duas alças, com pregas; `no` é o tamanho do nó."""
    contorno, tecido, _ = tons(c)
    q, o = (w, h), h*.46
    m = w/2
    im = Image.new("RGBA", q)
    alca = [(m, o-h*.1), (m*.62, h*.06), (m*.2, h*.02), (m*.02, h*.2), (m*.1, o), (m*.02, h*.76), (m*.22, h*.93), (m*.62, h*.84), (m, o+h*.1)]
    volume = max(1.4, h/18)
    esquerda = relevo(poligono(q, curva(alca)), degrade(q, mix(tecido, BRANCO, .22), mix(tecido, PRETO, .12)), volume, .5, contorno)
    dentro = poligono(q, curva([(m*.78, o), (m*.4, h*.24), (m*.2, h*.3), (m*.27, o), (m*.2, h*.68), (m*.4, h*.7)]))
    pintar(esquerda, degrade(q, mix(tecido, PRETO, .42), mix(tecido, PRETO, .25)), dentro)
    pregas = [curva([(m*.96, o-h*.02), (m*.76, h*.27), (m*.52, h*.17)], False), curva([(m*.96, o+h*.02), (m*.78, h*.65), (m*.54, h*.78)], False)]
    pintar(esquerda, mix(tecido, PRETO, .38), tracos(q, pregas, max(1, h/44)))
    im.alpha_composite(esquerda)
    im.alpha_composite(esquerda.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
    if no:
        im.alpha_composite(relevo(mascara(q, lambda d, k: d.rounded_rectangle(((m-no/2)*k, (o-no*.6)*k, (m+no/2)*k, (o+no*.6)*k), no*.35*k, fill=255)), mix(tecido, BRANCO, .12), 1.4, .6, contorno))
    return im


def coracao_de_carga(c: Cores, aceso: bool) -> Image.Image:
    contorno, _, _ = tons(c)
    q = (15, 14)
    cor = mix(c.exp, BRANCO, .12) if aceso else mix(c.painel, metal(c), .22)
    im = relevo(poligono(q, contorno_coracao(7.5, 7, 15, 14, 40)), cor, 1.5, .5, contorno)
    pintar(im, mix(cor, BRANCO, .8 if aceso else .22), disco(q, 4.7, 4.4, 1.4))
    return im


def fita(corpo: Image.Image, forma: Image.Image, em: tuple[int, int], c: Cores) -> None:
    """Trilho da barra: contorno, um fio claro e o fundo escuro, tudo arredondado."""
    contorno, _, claro = tons(c)
    x, y = em
    pintar(corpo, contorno, engrossar(forma, 4), (x-4, y-4))
    pintar(corpo, mix(claro, c.titulo, .12), engrossar(forma, 3), (x-3, y-3))
    pintar(corpo, contorno, engrossar(forma, 1), (x-1, y-1))


def brilhante(par: tuple[Image.Image, Image.Image]) -> tuple[Image.Image, Image.Image]:
    """Risco de brilho de bala, na parte de cima da barra cheia."""
    vazia, cheia = par
    w, h = cheia.size
    risco = Image.new("L", cheia.size)
    risco.paste(capsula(w-10, max(2, h//6)).point(lambda v: v//2), (5, 2))
    cheia = cheia.copy()
    pintar(cheia, BRANCO, ImageChops.multiply(risco, encolher(cheia.getchannel("A"), 2)))
    return vazia, cheia


def moldura(c: Cores, n: int, furo: Pontos) -> tuple[Image.Image, Image.Image]:
    """(quadro, buraco): almofada estampada, renda e filete em volta do recorte."""
    contorno, tecido, claro = tons(c)
    q = (n, n)
    fora = capsula(n, n, 15)
    im = Image.new("RGBA", q)
    pintar(im, contorno, fora)
    pintar(im, metal(c), encolher(fora, 1))
    pintar(im, estampa(q, mix(c.fundo, BRANCO, .08), c.fundo2, mix(c.fundo, c.realce, .22)), encolher(fora, 3))
    buraco = poligono(q, furo)
    babado = ImageChops.multiply(renda(q, [*furo, furo[0]], 8, 6), encolher(fora, 3))
    pintar(im, contorno, ImageChops.multiply(engrossar(babado, 1).crop((1, 1, n+1, n+1)), encolher(fora, 2)))
    pintar(im, claro, babado)
    pintar(im, tecido, engrossar(buraco, 3).crop((3, 3, n+3, n+3)))
    pintar(im, contorno, engrossar(buraco, 1).crop((1, 1, n+1, n+1)))
    furar(im, buraco)
    return im, buraco


def foto_coracao(c: Cores) -> tuple[Image.Image, Image.Image]:
    im, buraco = moldura(c, 90, contorno_coracao(45, 46.5, 70, 63))
    im.alpha_composite(laco(c, 36, 20, 8), (27, 3))
    return im, buraco


def placa(c: Cores, w: int, h: int, faixa: int) -> Image.Image:
    """Cartão arredondado com a faixa do nome no alto."""
    contorno, _, claro = tons(c)
    q = (w, h)
    fora = capsula(w, h, 11)
    im = Image.new("RGBA", q)
    pintar(im, contorno, fora)
    pintar(im, mix(claro, c.titulo, .15), encolher(fora, 1))
    miolo = encolher(fora, 2)
    pintar(im, estampa(q, c.painel, mix(c.painel, PRETO, .18), mix(c.painel, c.titulo, .28)), miolo)
    topo = Image.new("L", q)
    topo.paste(miolo.crop((0, 0, w, faixa)))
    pintar(im, degrade(q, mix(c.titulo, BRANCO, .1), c.titulo2, c.titulo2, c.titulo2), topo)
    pintar(im, mix(claro, c.exp, .35), ImageChops.multiply(miolo, _linha(q, faixa)))
    return im


def _linha(size: tuple[int, int], y: int) -> Image.Image:
    im = Image.new("L", size)
    im.paste(255, (0, y, size[0], y+1))
    return im


@modelo("coracao", "Coração", EM_CIMA)
def em_cima(c: Cores) -> Modelo:
    """Foto recortada em coração, com renda e lacinho; barras de bala ao lado."""
    L, A = 264, 92
    corpo = Image.new("RGBA", (L, A))
    corpo.alpha_composite(placa(c, 172, 86, 21), (92, 3))
    f_hp, f_mp = capsula(140, 14), capsula(140, 11)
    fita(corpo, f_hp, (115, 30), c)
    fita(corpo, f_mp, (115, 51), c)
    quadro, buraco = foto_coracao(c)
    por_foto(corpo, quadro, buraco, (16, 1))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(115, 30, *brilhante(par_de_barras(f_hp, c.hp))), "mp": Barra(115, 51, *brilhante(par_de_barras(f_mp, c.mp))),
            "cargas": Barra(114, 68, *cargas(lambda aceso: coracao_de_carga(c, aceso), 16)),
        },
        textos={"nivel": (124, 14), "nome": (192, 14), "hp": (185, 37), "mp": (185, 56)},
        icones={"elemento": (212, 68), "asas": (232, 66), "lider": (8, 0), "estado": (89, 74)},
    )


@modelo("coracao", "Coração", ALVO)
def alvo(c: Cores) -> Modelo:
    """Foto recortada em flor, com o laço embaixo."""
    contorno, _, _ = tons(c)
    L, A = 266, 86
    corpo = Image.new("RGBA", (L, A))
    corpo.alpha_composite(placa(c, 202, 64, 20), (64, 6))
    f_hp, f_mp, f_3 = capsula(164, 13), capsula(164, 9), capsula(134, 3)
    fita(corpo, f_hp, (88, 31), c)
    fita(corpo, f_mp, (88, 50), c)
    pintar(corpo, contorno, engrossar(f_3, 1), (91, 63))
    flor = [(38+(25+5.5*abs(cos(3*t)))*sin(t), 38-(25+5.5*abs(cos(3*t)))*cos(t)) for t in np.linspace(0, 2*pi, 90, endpoint=False)]
    quadro, buraco = moldura(c, 76, flor)
    por_foto(corpo, quadro, buraco, (0, 4))
    corpo.alpha_composite(laco(c, 36, 20, 8), (20, 66))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(88, 31, *brilhante(par_de_barras(f_hp, c.hp))), "mp": Barra(88, 50, *brilhante(par_de_barras(f_mp, c.mp))),
            "terceira": Barra(92, 64, *par_de_barras(f_3, c.exp)),
        },
        textos={"nivel": (96, 17), "nome": (168, 17), "hp": (170, 38), "mp": (170, 55), "terceira": (242, 64)},
        icones={"elemento": (226, 73), "asas": (204, 71), "estado": (246, 73)},
        buffs=(84, 73, 16),
    )


@modelo("coracao", "Coração", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    contorno, tecido, claro = tons(c)
    L, A = 740, 90
    q, m = (L, A), L//2
    corpo = Image.new("RGBA", q)
    # Fitas: trilho comprido com ponta em rabo de andorinha e babado de renda por baixo.
    w = 282
    lado = Image.new("RGBA", (m, A))
    ponta = poligono((m, A), [(0, 14), (60, 14), (60, 44), (0, 44), (13, 29)])
    lado.alpha_composite(relevo(ponta, degrade((m, A), mix(tecido, BRANCO, .1), mix(tecido, PRETO, .2)), 1.6, .5, contorno))
    babado = renda((m, A), [(30, 43), (m-40, 43)], 12, 7)
    pintar(lado, contorno, engrossar(babado, 1).crop((1, 1, m+1, A+1)))
    pintar(lado, claro, babado)
    furinhos = mascara((m, A), lambda d, k: [d.ellipse(((x-1.3)*k, 44.4*k, (x+1.3)*k, 47*k), fill=255) for x in np.arange(30, m-40, 300/25)])
    pintar(lado, mix(tecido, PRETO, .1), furinhos)
    faixa = mascara((m, A), lambda d, k: d.rounded_rectangle((18*k, 12*k, (m+20)*k, 44*k), 14*k, fill=255))
    lado.alpha_composite(relevo(faixa, degrade((m, A), mix(tecido, BRANCO, .18), tecido, mix(tecido, PRETO, .3)), 1.8, .45, contorno))
    corpo.alpha_composite(lado)
    corpo.alpha_composite(lado.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (m, 0))
    # As barras entram por baixo do laço: a ponta de dentro acompanha a curva da alça.
    no_laco = laco(c, 156, 66, 0)
    f_hp = mascara((w, 18), lambda d, k: d.rounded_rectangle((0, 0, (w+20)*k, 18*k-1), 9*k, fill=255))
    alca = Image.new("L", f_hp.size)
    alca.paste(no_laco.getchannel("A"), (m-78-27, -19))
    f_hp = ImageChops.subtract(f_hp, alca)
    f_mp = f_hp.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    fita(corpo, f_hp, (27, 19), c)
    fita(corpo, f_mp, (L-27-w, 19), c)
    # Placa do nome: cartão com orelhinhas, pendurado no laço.
    corpo.alpha_composite(no_laco, (m-78, 0))
    corpo.alpha_composite(gatinha(c), (m-72, 48))
    q_no = (46, 42)
    no = poligono(q_no, contorno_coracao(23, 21, 46, 41))
    corpo.alpha_composite(relevo(no, metal(c), 1.5, .5, contorno), (m-23, 5))
    miolo = relevo(encolher(no, 3), degrade(q_no, mix(c.hp, BRANCO, .15), mix(c.hp, PRETO, .2)), 2.4, .45, contorno)
    pintar(miolo, mix(c.hp, BRANCO, .75), tracos(q_no, [curva([(9, 14), (11, 9.5), (15, 8)], False)], 2.2))
    corpo.alpha_composite(miolo, (m-23, 5))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(27, 19, *brilhante(par_de_barras(f_hp, c.hp))), "mp": Barra(L-27-w, 19, *brilhante(par_de_barras(f_mp, c.mp))),
            "cargas": Barra(196, 56, *cargas(lambda aceso: coracao_de_carga(c, aceso), 18)),
        },
        textos={"nivel": (m, 24), "nome": (m, 75), "hp": (163, 28), "mp": (L-163, 28)},
        icones={"lider": (452, 55), "estado": (476, 56), "elemento": (496, 56), "asas": (516, 54)},
        buffs=(28, -40, 18),
        moldura=foto_coracao(c)[0],
        moldura_em=(16, 1),
    )


def gatinha(c: Cores) -> Image.Image:
    """Cartão do nome com duas orelhas de gato."""
    contorno, tecido, claro = tons(c)
    q = (144, 42)
    forma = capsula(144, 25, 11)
    inteira = Image.new("L", q)
    inteira.paste(forma, (0, 15))
    orelha = curva([(6, 26), (5, 8), (8, 1), (15, 4), (32, 17), (30, 26)])
    orelhas = poligono(q, orelha)
    orelhas = ImageChops.lighter(orelhas, orelhas.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
    inteira = ImageChops.lighter(inteira, orelhas)
    im = Image.new("RGBA", q)
    pintar(im, contorno, inteira)
    pintar(im, claro, encolher(inteira, 1))
    pintar(im, degrade(q, c.titulo, c.titulo, c.titulo2), encolher(inteira, 3))
    rosa = poligono(q, curva([(9, 17), (9, 8), (12, 7), (20, 14), (19, 17)]))
    pintar(im, mix(claro, tecido, .35), ImageChops.lighter(rosa, rosa.transpose(Image.Transpose.FLIP_LEFT_RIGHT)))
    return im
