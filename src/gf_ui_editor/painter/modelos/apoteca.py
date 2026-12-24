"""Apoteca: telhado curvo de pavilhão com lanternas nas pontas; HP em seda e MP em cabaça, pendurados por cordões."""
from __future__ import annotations

from math import ceil, cos, pi, sin

import numpy as np
from PIL import Image, ImageChops, ImageFilter

from .base import ALVO, EM_CIMA, EMBAIXO, RGB, Barra, Cores, Modelo, luz, mix, modelo
from .traco import BRANCO, PRETO, calha, cargas, degrade, encolher, furar, mascara, metal, par_de_barras, peca, pintar, poligono, por

Pontos = list[tuple[float, float]]


def ouro(c: Cores) -> tuple[RGB, RGB, RGB, RGB]:
    """(claro, meio, sombra, contorno) do metal."""
    m = metal(c)
    return mix(m, BRANCO, .55), m, mix(m, PRETO, .42), mix(m, PRETO, .84)


def laca(c: Cores) -> tuple[RGB, RGB, RGB]:
    """Madeira laqueada, na cor dos botões do tema."""
    return mix(c.botao, BRANCO, .3), c.botao, mix(c.botao, PRETO, .5)


def seda_de_fundo(c: Cores) -> tuple[RGB, RGB]:
    if luz(c.fundo) >= 150:
        return mix(c.titulo2, PRETO, .12), mix(c.titulo2, PRETO, .34)
    return c.fundo, c.fundo2


def disco(cx: float, cy: float, r: float, ry: float | None = None) -> Pontos:
    return [(cx+r*cos(a), cy+(ry or r)*sin(a)) for a in (k*pi/32 for k in range(64))]


def caixa(x: float, y: float, w: float, h: float, corte: float = 0) -> Pontos:
    n = corte
    return [(x+n, y), (x+w-n, y), (x+w, y+n), (x+w, y+h-n), (x+w-n, y+h), (x+n, y+h), (x, y+h-n), (x, y+n)]


def seda(w: int, h: int, cor: RGB, dois: bool = False) -> tuple[Image.Image, Image.Image, Image.Image]:
    """(forma, vazia, cheia) de uma faixa com ponta em rabo de andorinha e brilho em diagonal."""
    n = h*.45
    forma = poligono((w, h), [(0, 0), (w, 0), (w-n, h/2), (w, h), (0, h), *([(n, h/2)] if dois else [])])
    vazia, cheia = par_de_barras(forma, cor)
    fios = mascara((w, h), lambda d, k: [d.line([(x*k, h*k), ((x+h)*k, 0)], fill=70, width=2*k) for x in range(-h, w, 26)])
    pintar(cheia, BRANCO, ImageChops.multiply(fios, forma))
    return forma, vazia, cheia


def cabaca(w: int, h: int, c: Cores, bojos: list[tuple[int, int, float]], lacos: list[int], gargalo: float = 2.2) -> tuple[Image.Image, Image.Image, Image.Image]:
    """(forma, vazia, cheia) de uma cabaça deitada; `bojos` = (centro, meia largura, meia altura)."""
    x = np.arange(0, w+1)
    meia = np.full(w+1, gargalo)
    for cx, rx, ry in bojos:
        meia = np.maximum(meia, ry*np.sqrt(np.clip(1-(np.abs(x-cx)/rx)**3, 0, 1)))
    forma = poligono((w, h), [*zip(x, h/2-meia), *zip(x[::-1], (h/2+meia)[::-1])])
    vazia, cheia = par_de_barras(forma, c.mp)
    crista = [(int(a), float(h/2-meia[a]+2.4+.6*sin(a/3.4))) for a in range(w) if meia[a] > 4]
    pontos = mascara((w, h), lambda d, k: [d.rectangle([a*k, b*k, (a+1)*k, (b+1)*k], fill=130) for a, b in crista])
    pintar(cheia, BRANCO, pontos)
    claro, cor, escuro = laca(c)
    for im in (vazia, cheia):  # o cordão da cintura não esvazia
        for a in lacos:
            faixa = Image.new("L", (w, h))
            faixa.paste(forma.crop((a-2, 0, a+3, h)), (a-2, 0))
            pintar(im, degrade((w, h), claro, claro, cor, escuro), faixa)
    return forma, vazia, cheia


def telhado(im: Image.Image, c: Cores, cx: int, meia: int, cume: int, alto: float, baixo: float, subida: float, telha: int) -> None:
    """Telhado de pagode: cumeeira reta, caimento curvo e beirais que sobem nas pontas."""
    claro, m, sombra, preto = ouro(c)
    d = np.linspace(-meia, meia, 121)
    a = np.abs(d)
    beiral = baixo-subida*(a/meia)**4
    topo = np.minimum(alto+(baixo-alto)*.62*np.clip((a-cume)/(meia-cume), 0, 1)**.6, beiral-3.4)
    forma = poligono(im.size, [*zip(cx+d, topo), *zip((cx+d)[::-1], beiral[::-1])])
    cor = c.titulo if luz(c.titulo) < 150 else mix(c.titulo, PRETO, .25)
    x = np.abs(np.arange(im.width)-cx) % telha
    tons = np.array([mix(cor, PRETO, .5), cor, mix(cor, BRANCO, .3), cor, mix(cor, PRETO, .2)], float)
    faixa = tons[np.minimum(x*5//telha, 4)]
    h = ceil(baixo)
    luzes = np.concatenate([np.linspace(1.25, .8, h), np.full(im.height-h, .8)])
    arte = Image.fromarray((faixa[None]*luzes[:, None, None]).clip(0, 255).astype("uint8"))
    pintar(im, preto, forma.filter(ImageFilter.MaxFilter(3)))
    pintar(im, arte, forma)
    pintar(im, sombra, ImageChops.subtract(forma, ImageChops.offset(forma, 0, -4)))
    pintar(im, m, ImageChops.subtract(forma, ImageChops.offset(forma, 0, -3)))
    pintar(im, claro, ImageChops.subtract(forma, ImageChops.offset(forma, 0, 1)))
    # Uma bolinha na ponta de cada fileira de telhas.
    pingos = [(cx+s*t, baixo-subida*(t/meia)**4-1.6) for t in range(telha//2, meia-3, telha) for s in (-1, 1)]
    pintar(im, claro, mascara(im.size, lambda dd, k: [dd.ellipse([(px-1.2)*k, (py-1.2)*k, (px+1.2)*k, (py+1.2)*k], fill=255) for px, py in pingos]))
    for s in (-1, 1):  # volutas da cumeeira
        por(im, disco(cx+s*cume, alto, 2.8), (claro, m), (preto, 1))


def flor(c: Cores, aceso: bool, n: int = 13) -> Image.Image:
    """Flor de ameixeira de cinco pétalas."""
    k = n/13
    im = Image.new("RGBA", (n, n))
    cor = mix(c.realce, BRANCO, .3) if aceso else mix(c.painel, c.slot_borda, .5)
    m = n/2
    forma = mascara((n, n), lambda d, z: [d.ellipse([(m+3.1*k*cos(a)-2.5*k)*z, (m+3.1*k*sin(a)-2.5*k)*z, (m+3.1*k*cos(a)+2.5*k)*z, (m+3.1*k*sin(a)+2.5*k)*z], fill=255)
                                         for a in (pi*(.4*i-.5) for i in range(5))])
    pintar(im, ouro(c)[3], forma.filter(ImageFilter.MaxFilter(3)))
    pintar(im, degrade((n, n), mix(cor, BRANCO, .45 if aceso else .1), mix(cor, PRETO, .22)), forma)
    por(im, disco(m, m, 1.9*k), mix(c.hp, PRETO, .15) if aceso else mix(cor, PRETO, .45))
    return im


def lanterna(im: Image.Image, c: Cores, cx: float, y: float, r: float, ry: float, cor: RGB, franja: float) -> None:
    """Lanterna de papel: gomos, duas tampas de metal e franja; `y` é o topo."""
    claro, m, sombra, preto = ouro(c)
    cy, t = y+3+ry, r*.45
    por(im, [(cx-2, cy+ry), (cx+2, cy+ry), (cx+1, cy+ry+franja), (cx-1, cy+ry+franja)], (m, laca(c)[1]))
    por(im, disco(cx, cy, r, ry), (mix(cor, BRANCO, .22), cor, mix(cor, PRETO, .45)), (preto, 1))
    gomos = mascara(im.size, lambda d, k: [d.ellipse([(cx-g)*k, (cy-ry+1)*k, (cx+g)*k, (cy+ry-1)*k], outline=110, width=round(.8*k)) for g in (r*.36, r*.74)])
    pintar(im, preto, gomos)
    for a in (y, cy+ry-2):
        por(im, caixa(cx-t, a, 2*t, 4, 1), (claro, m, sombra), (preto, 1))


def carga(c: Cores, aceso: bool) -> Image.Image:
    im = Image.new("RGBA", (13, 17))
    lanterna(im, c, 6.5, 0, 6.2, 5, mix(c.realce, c.hp, .35) if aceso else mix(c.painel, c.slot_borda, .3), 4)
    if aceso:
        pintar(im, mix(c.realce, BRANCO, .7), mascara(im.size, lambda d, k: d.ellipse([4.2*k, 5*k, 8.8*k, 11*k], fill=190)))
    return im


def trelica(im: Image.Image, c: Cores, x: int, y: int, w: int, h: int, fundo: RGB, fio: RGB) -> None:
    """Parede de treliça: quadrinhos dentro de uma grade, a partir do centro."""
    v, u = np.mgrid[:h, :w]
    a, b = (np.abs(u-w//2)-1) % 8, (np.abs(v-h//2)-1) % 8
    t = np.broadcast_to(np.array(fundo, "uint8"), (h, w, 3)).copy()
    t[np.maximum(np.abs(a-4), np.abs(b-4)) == 1] = mix(fundo, fio, .55)
    t[(a == 0) | (b == 0)] = fio
    im.alpha_composite(peca(poligono((w, h), caixa(0, 0, w, h, 1)), Image.fromarray(t), (ouro(c)[3], 1), (laca(c)[0], 1)), (x, y))


def pavilhao(im: Image.Image, c: Cores) -> None:
    """Moldura da foto do jogador (centro em x = 61): porta da lua sob o telhado."""
    claro, m, sombra, preto = ouro(c)
    vivo, cor, fundo = laca(c)
    parede = mix(c.titulo2, PRETO, .45)
    trelica(im, c, 19, 9, 85, 80, parede, mix(parede, m, .42))
    aros = ((41.6, preto), (40.6, (claro, m, sombra)), (39.4, (vivo, cor, fundo)), (36.4, (fundo, cor, vivo)), (35.4, (sombra, m, claro)), (34.2, preto))
    for r, tom in aros:
        por(im, disco(61, 47, r), tom)
    for k in range(12):
        a = pi*(k+.5)/6
        por(im, disco(61+37.9*cos(a), 47+37.9*sin(a), 1.3), claro)
    furar(im, poligono(im.size, disco(61, 47, 33.3)))
    por(im, caixa(14, 86, 94, 9, 1), (vivo, cor, fundo), (preto, 1))
    for x in (17, 101):
        im.paste(degrade((4, 7), claro, m, sombra), (x, 87))
    # Lótus no meio do degrau.
    petala = mix(c.realce, BRANCO, .35)
    for dx, alto, larg in ((-10, 6, 5), (10, 6, 5), (-5.5, 10, 5), (5.5, 10, 5), (0, 13, 5)):
        x = 61+dx
        por(im, [(61+dx*.4, 95), (x-larg, 91-alto*.35), (x+dx*.25, 94-alto), (x+larg, 91-alto*.35)], (mix(petala, BRANCO, .4), mix(petala, laca(c)[1], .45)), (preto, 1))
    telhado(im, c, 61, 51, 19, 3, 15, 10, 4)
    por(im, disco(61, 3.5, 3.4), (mix(c.realce, BRANCO, .5), m), (preto, 1))


@modelo("apoteca", "Apoteca", EM_CIMA)
def em_cima(c: Cores) -> Modelo:
    im = Image.new("RGBA", (288, 96))
    claro, m, sombra, preto = ouro(c)
    vivo, cor, fundo = laca(c)
    # Rolo de seda aberto, com a vareta e o nó na ponta.
    seda1, seda2 = seda_de_fundo(c)
    por(im, caixa(92, 4, 184, 64), (seda1, seda2), (preto, 1), (cor, 2), (sombra, 1))
    losangos = mascara((172, 54), lambda d, k: [d.line([(x*k, 0), ((x+s*81)*k, 54*k)], fill=26, width=k) for s in (-1, 1) for x in range(-96, 270, 18)])
    pintar(im, m, losangos, (98, 9))
    por(im, caixa(273, 5, 9, 62), (vivo, cor, fundo), (preto, 1))
    im.paste(degrade((7, 60), vivo, cor, fundo, horizontal=True), (274, 6))
    for y in (2, 9, 59, 65):
        n = 5 if y in (2, 65) else 3
        por(im, caixa(272, y, 11, n+1, 1), m, (preto, 1))
        im.paste(degrade((7, n-1), claro, m, sombra, horizontal=True), (274, y+1))
    por(im, [(277.5, 70), (283, 75.5), (277.5, 81), (272, 75.5)], (vivo, cor), (preto, 1))
    por(im, [(276, 80), (279, 80), (280, 90), (275, 90)], (m, cor), (preto, 1))
    im.paste(degrade((156, 1), m, m, seda1, horizontal=True), (110, 23))
    hp = seda(158, 14, c.hp)
    mp = cabaca(158, 13, c, [(48, 48, 6.5), (120, 22, 5.6)], [97])
    calha(im, hp[0], 110, 26, m, preto)
    calha(im, mp[0], 110, 46, m, preto)
    pavilhao(im, c)
    return Modelo(
        corpo=im,
        barras={
            "hp": Barra(110, 26, *hp[1:]), "mp": Barra(110, 46, *mp[1:]),
            "cargas": Barra(110, 71, *cargas(lambda aceso: carga(c, aceso), 15)),
        },
        textos={"nivel": (124, 14), "nome": (194, 14), "hp": (186, 33), "mp": (158, 52)},
        icones={"elemento": (196, 72), "asas": (217, 70), "lider": (0, 18), "estado": (90, 72)},
    )


@modelo("apoteca", "Apoteca", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    im = Image.new("RGBA", (740, 88))
    claro, m, sombra, preto = ouro(c)
    vivo, cor, fundo = laca(c)
    hp = seda(604, 16, c.hp, dois=True)
    mp = cabaca(440, 15, c, [(56, 56, 6.4), (220, 102, 7.5), (384, 56, 6.4)], [115, 325], 2.6)
    # Cordões: do telhado à seda e da seda à cabaça.
    for x, y0, y1 in ((150, 30, 44), (590, 30, 44), (265, 60, 70), (475, 60, 70)):
        im.paste((*preto, 255), (x-2, y0, x+2, y1))
        im.paste((*m, 255), (x-1, y0, x+1, y1))
    calha(im, hp[0], 68, 44, m, preto)
    calha(im, mp[0], 150, 69, m, preto)
    for x in (150, 590, 265, 475):
        y = 41 if x in (150, 590) else 64.5
        por(im, disco(x, y, 3), (vivo, cor), (preto, 1))
    # Lanternas das pontas: o nível numa, a flor na outra.
    papel = cor if luz(cor) < 130 else mix(cor, PRETO, .25)
    for x in (31, 709):
        im.paste((*preto, 255), (x-1, 16, x+2, 32))
        im.paste((*m, 255), (x, 16, x+1, 32))
        t = Image.new("RGBA", (46, 60))
        lanterna(t, c, 23.5, 0, 21, 18, papel, 17)
        im.alpha_composite(t, (x-23, 28))
    im.alpha_composite(flor(c, True, 21), (699, 38))
    telhado(im, c, 370, 366, 104, 6, 36, 29, 8)
    # Placa do nome, pendurada na cumeeira.
    por(im, caixa(292, 1, 156, 33, 3), (vivo, cor, fundo), (preto, 1), (m, 1))
    seda2 = seda_de_fundo(c)[1]
    por(im, caixa(297, 6, 146, 23, 1), (mix(seda2, PRETO, .25), seda2), (preto, 1), (sombra, 1))
    for x in (292, 448):
        por(im, disco(x, 17.5, 4), (claro, sombra), (preto, 1))
    quadro = Image.new("RGBA", (114, 96))
    pavilhao(quadro, c)
    return Modelo(
        corpo=im,
        barras={
            "hp": Barra(68, 44, *hp[1:]), "mp": Barra(150, 69, *mp[1:]),
            "cargas": Barra(66, 69, *cargas(lambda aceso: flor(c, aceso), 15)),
        },
        textos={"nivel": (31, 49), "nome": (370, 17), "hp": (370, 52), "mp": (370, 76)},
        icones={"lider": (598, 68), "estado": (619, 68), "elemento": (636, 68), "asas": (653, 66)},
        buffs=(70, -40, 18),
        moldura=quadro.crop((8, 0, 114, 96)), moldura_em=(8, 0),
    )


@modelo("apoteca", "Apoteca", ALVO)
def alvo(c: Cores) -> Modelo:
    im = Image.new("RGBA", (284, 84))
    claro, m, sombra, preto = ouro(c)
    vivo, cor, fundo = laca(c)
    # Frente de gaveta de boticário: madeira com veios, etiqueta e puxador.
    madeira = mix(cor, PRETO, .5)
    tabua = degrade((222, 65), mix(madeira, BRANCO, .06), mix(madeira, PRETO, .25))
    forma = poligono((222, 65), caixa(0, 0, 222, 65, 4))
    veios = mascara((222, 65), lambda d, k: [d.line([(x*k, (y+2*sin(x/23+y))*k) for x in range(0, 223, 6)], fill=60, width=round(.9*k)) for y in range(4, 65, 5)])
    pintar(tabua := tabua.convert("RGBA"), PRETO, veios)
    im.alpha_composite(peca(forma, tabua, (preto, 1), (vivo, 1), (madeira, 1), (mix(madeira, PRETO, .5), 1)), (60, 6))
    for y, s in ((10, 1), (66, -1)):  # cantoneiras em nuvem
        por(im, [(278, y), (278, y+s*13), (275, y+s*8), (271, y+s*9), (270, y+s*5), (265, y+s*5), (262, y)], (claro, m) if s > 0 else (m, sombra), (preto, 1))
    seda2 = seda_de_fundo(c)[1]
    por(im, caixa(82, 9, 134, 16, 1), (seda2, mix(seda2, PRETO, .2)), (preto, 1), (m, 1))
    hp = seda(164, 13, c.hp)
    mp = cabaca(164, 11, c, [(82, 82, 5.5)], [])
    fio = Image.new("L", (132, 3), 255)
    calha(im, hp[0], 84, 29, m, preto)
    calha(im, mp[0], 84, 46, m, preto)
    calha(im, fio, 84, 62, preto)
    puxador = mascara(im.size, lambda d, k: d.ellipse([255*k, 34*k, 271*k, 50*k], outline=255, width=round(2.4*k)))
    pintar(im, preto, puxador.filter(ImageFilter.MaxFilter(3)))
    pintar(im, degrade(im.size, claro, claro, m, sombra), puxador)
    por(im, disco(263, 34, 5), (claro, sombra), (preto, 1))
    # Janela em flor de ameixeira.
    trelica(im, c, 1, 5, 74, 74, fundo, mix(fundo, m, .6))

    def petalas(n: float) -> Image.Image:
        return mascara(im.size, lambda d, k: [d.ellipse([(38+15.4*cos(a)-16.6-n)*k, (42.6+15.4*sin(a)-16.6-n)*k, (38+15.4*cos(a)+16.6+n)*k, (42.6+15.4*sin(a)+16.6+n)*k], fill=255)
                                              for a in (pi*(.4*i-.5) for i in range(5))])
    quadrado = encolher(poligono(im.size, caixa(1, 5, 74, 74, 1)), 1)
    folha = mix(c.titulo, BRANCO, .15)
    for n, tom in ((5.2, preto), (4.2, degrade(im.size, mix(folha, BRANCO, .4), folha, mix(folha, PRETO, .3))), (2.2, degrade(im.size, claro, claro, m)), (1, preto)):
        pintar(im, tom, ImageChops.multiply(petalas(n), quadrado))
    furar(im, petalas(0))
    return Modelo(
        corpo=im,
        barras={"hp": Barra(84, 29, *hp[1:]), "mp": Barra(84, 46, *mp[1:]), "terceira": Barra(84, 62, *par_de_barras(fio, c.exp))},
        textos={"nivel": (98, 17), "nome": (160, 17), "hp": (163, 35), "mp": (166, 51), "terceira": (234, 63)},
        icones={"asas": (218, 6), "elemento": (240, 9), "estado": (252, 73)},
        buffs=(84, 73, 16),
    )
