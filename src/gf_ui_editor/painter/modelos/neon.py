"""Neon: uma lua crescente acesa; as barras são lâminas finas em gomos que saem dela, soltas no ar."""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from PIL import Image, ImageChops, ImageFilter

from .base import ALVO, EM_CIMA, EMBAIXO, RGB, Barra, Cores, Modelo, luz, mix, modelo
from .navio import Pontos, disco, engrossar, metal, por_foto, tracos
from .traco import BRANCO, PRETO, cargas, degrade, encolher, furar, par_de_barras, pintar, poligono


def tons(c: Cores) -> tuple[RGB, RGB, RGB]:
    """(luz principal, luz de apoio, escuro). O escuro é sempre escuro: sem ele o neon não acende."""
    escuro = mix(c.painel, PRETO, .45) if luz(c.painel) > 34 else mix(c.painel, c.fundo, .3)
    return c.realce, metal(c), escuro


def aceso(corpo: Image.Image, forma: Image.Image, cor: RGB, halo: float = 2.4, forca: float = .55) -> None:
    """Tubo aceso: halo, contorno escuro, a cor e um miolo quase branco."""
    n = 9
    caixa = forma.getbbox()
    x, y = caixa[0]-n, caixa[1]-n
    solta = Image.new("L", (caixa[2]-caixa[0]+2*n, caixa[3]-caixa[1]+2*n))
    solta.paste(forma.crop(caixa), (n, n))
    brilho = solta.filter(ImageFilter.GaussianBlur(halo)).point(lambda v: min(255, round(v*forca*1.7)))
    im = Image.new("RGBA", solta.size)
    pintar(im, cor, brilho)
    pintar(im, cor, solta)
    fundo = solta.filter(ImageFilter.GaussianBlur(1.5)).point(lambda v: max(0, min(255, (v-150)*3)))
    pintar(im, mix(cor, BRANCO, .6), ImageChops.multiply(fundo, solta))
    corpo.alpha_composite(im.crop((max(0, -x), max(0, -y), *im.size)), (max(0, x), max(0, y)))


def crescente(size: tuple[int, int], x: float, y: float, r: float, desvio: Pontos, r2: float) -> Image.Image:
    dx, dy = desvio
    return ImageChops.subtract(disco(size, x, y, r), disco(size, x+dx, y+dy, r2))


def chapa(size: tuple[int, int], pontos: Pontos, c: Cores, fio: RGB) -> Image.Image:
    """Placa escura com linhas de monitor, contorno escuro e um fio aceso que brilha para dentro."""
    _, _, escuro = tons(c)
    forma = poligono(size, pontos)
    miolo = np.asarray(degrade(size, mix(escuro, c.titulo, .5), escuro)).copy()
    miolo[::2] = (miolo[::2]*.86).astype("uint8")
    im = Image.new("RGBA", size)
    pintar(im, mix(escuro, PRETO, .7), forma)
    dentro = encolher(forma, 1)
    pintar(im, Image.fromarray(miolo), dentro)
    luz_ = ImageChops.subtract(dentro, encolher(forma, 2))
    pintar(im, fio, ImageChops.multiply(luz_.filter(ImageFilter.GaussianBlur(2.5)).point(lambda v: min(255, v*2)), dentro))
    pintar(im, fio, luz_)
    return im


def gomos(forma: Image.Image, cor: RGB, passo: int = 8, inclina: float = 0) -> tuple[Image.Image, Image.Image]:
    """Barra de energia: gomos separados por 1 px, inclinados se pedido; a vazia guarda os mesmos gomos apagados.
    Os riscos somem perto do meio, onde fica o número."""
    w, h = forma.size
    y, x = np.mgrid[:h, :w]
    vao = np.floor(x+(y-h/2)*inclina) % passo == 0
    nitido = np.clip((np.abs(x-w/2)-36)/26, .12, 1)[vao][:, None]
    saida = []
    for im, k in zip(par_de_barras(forma, mix(cor, PRETO, .16), mix(cor, BRANCO, .12)), (.45, .52)):
        a = np.asarray(im).copy()
        a[vao, :3] = (a[vao, :3]*(1-(1-k)*nitido)).astype("uint8")
        saida.append(Image.fromarray(a))
    return saida[0], saida[1]


def trilho(corpo: Image.Image, forma: Image.Image, em: tuple[int, int], c: Cores, cor: RGB) -> None:
    """Contorno da barra: escuro, um fio apagado da cor e escuro de novo."""
    x, y = em
    _, _, escuro = tons(c)
    pintar(corpo, mix(escuro, PRETO, .75), engrossar(forma, 3), (x-3, y-3))
    pintar(corpo, mix(escuro, cor, .55), engrossar(forma, 2), (x-2, y-2))
    pintar(corpo, mix(escuro, PRETO, .75), engrossar(forma, 1), (x-1, y-1))


def lua_de_carga(c: Cores, ligada: bool, n: int = 13) -> Image.Image:
    """Uma crescente pequena; apagada, só a sombra dela."""
    cor, _, escuro = tons(c)
    q, o = (n, n), n/2
    im = Image.new("RGBA", q)
    pintar(im, mix(escuro, PRETO, .6), disco(q, o, o, o))
    pintar(im, mix(escuro, cor, .18 if ligada else .1), disco(q, o, o, o-1))
    pintar(im, mix(cor, BRANCO, .3) if ligada else mix(escuro, cor, .34), crescente(q, o, o, o-1, (2.6, -1), o-2))
    return im


def fio(corpo: Image.Image, linhas: Sequence[Pontos], cor: RGB, largura: float = 1.6) -> None:
    aceso(corpo, tracos(corpo.size, linhas, largura), cor, 2, .4)


def foto_lua(c: Cores, n: int = 88) -> Image.Image:
    """Chapa chanfrada com a crescente abraçando a esquerda e o reflexo da outra cor à direita."""
    cor, apoio, escuro = tons(c)
    q, k, o = (n, n), 11, n/2
    im = chapa(q, [(k, 0), (n-k, 0), (n, k), (n, n-k), (n-k, n), (k, n), (0, n-k), (0, k)], c, mix(escuro, apoio, .75))
    pintar(im, mix(escuro, PRETO, .7), disco(q, o, o, 42.5))
    x = np.linspace(0, 1, n)
    some = Image.fromarray(np.broadcast_to((np.clip((x-.62)*4, 0, 1)*255).astype("uint8"), (n, n)).copy())
    aro = ImageChops.subtract(disco(q, o, o, 41), disco(q, o, o, 38.6))
    aceso(im, ImageChops.multiply(aro, some), apoio, 1.8, .4)
    aceso(im, crescente(q, o, o, 41.6, (5.4, -1.2), 38.2), cor, 2.6, .5)
    for a, b in ((n-9, 6), (n-12, 6), (n-9, 9), (7, n-9), (10, n-9), (7, n-12)):
        im.paste((*(apoio if a == n-9 and b == 9 else cor), 255), (a, b, a+2, b+2))
    buraco = disco(q, o+1.4, o, 35.5)
    pintar(im, mix(escuro, PRETO, .7), engrossar(buraco, 1).crop((1, 1, n+1, n+1)))
    furar(im, buraco)
    return im


@modelo("neon", "Neon", EM_CIMA)
def em_cima(c: Cores) -> Modelo:
    cor, apoio, _ = tons(c)
    L, A = 262, 92
    corpo = Image.new("RGBA", (L, A))
    corpo.alpha_composite(chapa((156, 82), [(0, 0), (144, 0), (156, 12), (156, 82), (128, 82), (124, 78), (92, 78), (88, 82), (0, 82)], c, cor), (102, 4))
    fio(corpo, [[(106, 25), (256, 25)]], cor)
    f_hp = poligono((139, 14), [(0, 0), (133, 0), (139, 6), (139, 14), (0, 14)])
    f_mp = poligono((139, 11), [(0, 0), (133, 0), (139, 6), (139, 11), (0, 11)])
    trilho(corpo, f_hp, (113, 31), c, c.hp)
    trilho(corpo, f_mp, (113, 50), c, c.mp)
    por_foto(corpo, foto_lua(c), disco((88, 88), 45.4, 44, 35), (17, 1))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(113, 31, *gomos(f_hp, c.hp)), "mp": Barra(113, 50, *gomos(f_mp, c.mp)),
            "cargas": Barra(110, 66, *cargas(lambda ligada: lua_de_carga(c, ligada), 15)),
        },
        textos={"nivel": (122, 15), "nome": (190, 15), "hp": (182, 38), "mp": (182, 55)},
        icones={"elemento": (194, 65), "asas": (216, 63), "lider": (12, 0), "estado": (88, 72)},
    )


@modelo("neon", "Neon", ALVO)
def alvo(c: Cores) -> Modelo:
    """Visor hexagonal com cantoneiras e placa de terminal."""
    cor, apoio, escuro = tons(c)
    L, A = 262, 84
    corpo = Image.new("RGBA", (L, A))
    corpo.alpha_composite(chapa((190, 65), [(0, 0), (177, 0), (190, 13), (190, 65), (146, 65), (142, 61), (98, 61), (94, 65), (0, 65)], c, cor), (72, 7))
    fio(corpo, [[(80, 26), (260, 26)]], cor)
    f_hp = poligono((166, 13), [(0, 0), (160, 0), (166, 6), (166, 13), (0, 13)])
    f_mp = poligono((166, 9), [(0, 0), (161, 0), (166, 5), (166, 9), (0, 9)])
    f_3 = Image.new("L", (136, 3), 255)
    trilho(corpo, f_hp, (87, 31), c, c.hp)
    trilho(corpo, f_mp, (87, 48), c, c.mp)
    pintar(corpo, mix(escuro, PRETO, .75), Image.new("L", (138, 5), 255), (86, 60))
    n, o, k = 76, 38, 10
    q = (n, n)
    foto = chapa(q, [(k, 0), (n-k, 0), (n, k), (n, n-k), (n-k, n), (k, n), (0, n-k), (0, k)], c, mix(escuro, apoio, .6))
    hexa = lambda r: poligono(q, [(o, o-r*1.06), (o+r*.9, o-r*.54), (o+r*.9, o+r*.54), (o, o+r*1.06), (o-r*.9, o+r*.54), (o-r*.9, o-r*.54)])  # noqa: E731
    pintar(foto, mix(escuro, PRETO, .7), hexa(35.5))
    aceso(foto, ImageChops.subtract(hexa(34.5), hexa(31.6)), cor, 2.4, .5)
    b = 3
    cantos = [[(b, 23), (b, k+2), (k+2, b), (23, b)]]
    cantos += [[(n-1-x, y) for x, y in cantos[0]], [(x, n-1-y) for x, y in cantos[0]], [(n-1-x, n-1-y) for x, y in cantos[0]]]
    fio(foto, cantos, cor, 1.5)
    fio(foto, [[(1, o), (5, o)], [(n-6, o), (n-2, o)]], apoio, 1.6)
    buraco = hexa(30.6)
    furar(foto, buraco)
    por_foto(corpo, foto, buraco, (0, 4))
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(87, 31, *gomos(f_hp, c.hp)), "mp": Barra(87, 48, *gomos(f_mp, c.mp)),
            "terceira": Barra(87, 61, *par_de_barras(f_3, c.exp)),
        },
        textos={"nivel": (98, 17), "nome": (166, 17), "hp": (170, 38), "mp": (170, 53), "terceira": (240, 62)},
        icones={"elemento": (222, 74), "asas": (200, 72), "estado": (242, 74)},
        buffs=(82, 74, 16),
    )


@modelo("neon", "Neon", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    cor, apoio, escuro = tons(c)
    L, A = 716, 86
    q = (L, A)
    corpo = Image.new("RGBA", q)
    x0, y0 = 43, 43
    # As lâminas começam na curva da lua e acabam em diagonal; as fatias soltas são o rastro delas.
    lua = lambda w, h, x, y, r: disco((w, h), x0-x, y0-y, r)  # noqa: E731
    lamina = lambda w, h: poligono((w, h), [(0, 0), (w, 0), (w-h, h), (0, h)])  # noqa: E731
    f_nome = ImageChops.subtract(lamina(196, 20), lua(196, 20, 70, 2, 48))
    f_hp = ImageChops.subtract(lamina(548, 18), lua(548, 18, 80, 31, 50))
    f_mp = ImageChops.subtract(lamina(400, 13), lua(400, 13, 74, 58, 50))
    placa = Image.new("RGBA", (196, 20))
    pintar(placa, mix(escuro, PRETO, .7), f_nome)
    pintar(placa, degrade((196, 20), mix(escuro, c.titulo, .75), escuro), encolher(f_nome, 1))
    corpo.alpha_composite(placa, (70, 2))
    fio(corpo, [[(90, 24), (244, 24), (252, 16), (560, 16)]], cor, 1.6)
    trilho(corpo, f_hp, (80, 31), c, c.hp)
    trilho(corpo, f_mp, (74, 58), c, c.mp)
    for x, y, h, w, tinta in ((632, 31, 18, 14, c.hp), (650, 31, 18, 8, c.hp), (662, 31, 18, 4, c.hp), (478, 58, 13, 10, c.mp), (491, 58, 13, 5, c.mp)):
        fatia = poligono((w+h, h), [(h, 0), (h+w, 0), (w, h), (0, h)])
        pintar(corpo, mix(escuro, PRETO, .75), engrossar(fatia, 1), (x-1, y-1))
        pintar(corpo, mix(tinta, escuro, .15), fatia, (x, y))
    # A lua: crescente grossa, aro fino da outra cor e o disco escuro do nível no meio.
    pintar(corpo, mix(escuro, PRETO, .7), crescente(q, x0, y0, 42.5, (12, -5), 34))
    aro = ImageChops.subtract(disco(q, x0+3, y0, 30), disco(q, x0+3, y0, 28.4))
    pintar(corpo, mix(escuro, PRETO, .5), disco(q, x0+3, y0, 26))
    pintar(corpo, degrade(q, c.titulo, escuro), disco(q, x0+3, y0, 24.6))
    aceso(corpo, aro, apoio, 2, .35)
    aceso(corpo, crescente(q, x0, y0, 41, (12, -5), 35.4), cor, 3, .6)
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(80, 31, *gomos(f_hp, c.hp, 12, 1)), "mp": Barra(74, 58, *gomos(f_mp, c.mp, 12, 1)),
            "cargas": Barra(520, 57, *cargas(lambda ligada: lua_de_carga(c, ligada, 15), 19)),
        },
        textos={"nivel": (46, 43), "nome": (166, 12), "hp": (354, 40), "mp": (274, 64)},
        icones={"lider": (270, -2), "estado": (294, -1), "elemento": (314, -1), "asas": (334, -5)},
        buffs=(270, -42, 18),
        moldura=foto_lua(c),
        moldura_em=(17, 1),
    )
