"""Cartas: envelope aberto com lacre de cera; o HP é uma fita de cetim e o MP, uma caneta-tinteiro."""
from __future__ import annotations

from math import cos, pi, sin

from PIL import Image, ImageChops, ImageFilter

from .base import ALVO, EM_CIMA, EMBAIXO, RGB, Barra, Cores, Modelo, luz, mix, modelo
from .traco import BRANCO, PRETO, calha, cargas, degrade, furar, mascara, metal, par_de_barras, pintar, poligono, por

Pontos = list[tuple[float, float]]


def tons(c: Cores) -> tuple[RGB, RGB, RGB, RGB]:
    """(tinta do contorno, papel, papel na sombra, metal)."""
    m = metal(c)
    papel = mix(mix(c.realce, m, .3), BRANCO, .72)
    return mix(m, PRETO, .82), papel, mix(papel, m, .38), m


def carta(c: Cores) -> tuple[RGB, RGB]:
    """Fundo dos textos: o do tema ou, em tema claro, o do título, onde o branco se lê melhor."""
    return (c.titulo, c.titulo2) if luz(c.fundo) >= 150 else (c.fundo, c.fundo2)


def disco(cx: float, cy: float, r: float, ondas: float = 0) -> Pontos:
    return [(cx+(r+ondas*sin(5*a+1))*cos(a), cy+(r+ondas*sin(5*a+1))*sin(a)) for a in (k*pi/32 for k in range(64))]


def caixa(x: float, y: float, w: float, h: float, corte: float = 0) -> Pontos:
    n = corte
    return [(x+n, y), (x+w-n, y), (x+w, y+n), (x+w, y+h-n), (x+w-n, y+h), (x+n, y+h), (x, y+h-n), (x, y+n)]


def fita(w: int, h: int) -> Image.Image:
    return poligono((w, h), [(0, 0), (w, 0), (w-h*.55, h/2), (w, h), (0, h)])


def cetim(forma: Image.Image, cor: RGB) -> tuple[Image.Image, Image.Image]:
    """Barra com dobras macias de tecido."""
    vazia, cheia = par_de_barras(forma, cor)
    w, h = forma.size
    dobras = mascara((w, h), lambda d, k: [
        d.polygon([(x*k, h*k), ((x+7)*k, h*k), ((x+7+h*.7)*k, 0), ((x+h*.7)*k, 0)], fill=46) for x in range(-6, w, 23)])
    pintar(cheia, BRANCO, ImageChops.multiply(dobras, forma))
    return vazia, cheia


def traco(im: Image.Image, cor: RGB, largura: float, *linhas: Pontos) -> None:
    pintar(im, cor, mascara(im.size, lambda d, k: [d.line([(x*k, y*k) for x, y in p], fill=255, width=round(largura*k)) for p in linhas]))


def tarja(im: Image.Image, c: Cores, fora: Pontos, dentro: Pontos) -> None:
    """Listras de correio aéreo entre os dois contornos."""
    anel = ImageChops.subtract(poligono(im.size, fora), poligono(im.size, dentro))
    x0, x1, h = min(p[0] for p in fora), max(p[0] for p in fora), im.height
    for fase, cor in ((0, mix(c.hp, PRETO, .12)), (7, mix(c.mp, PRETO, .3))):
        listras = mascara(im.size, lambda d, k: [
            d.polygon([(x*k, h*k), ((x+4)*k, h*k), ((x+4+h*.6)*k, 0), ((x+h*.6)*k, 0)], fill=255)
            for x in range(int(x0-h*.6)//14*14+fase, int(x1), 14)])
        pintar(im, cor, ImageChops.multiply(listras, anel))


def lacre(im: Image.Image, c: Cores, x: float, y: float, r: float, aceso: bool = True) -> None:
    """Cera com a borda irregular e uma estrela de quatro pontas prensada."""
    tinta, papel, _, _ = tons(c)
    cera = mix(c.hp, PRETO, .18) if aceso else mix(c.painel, c.slot_borda, .45)
    por(im, disco(x, y, r, r*.07), tinta)
    por(im, disco(x, y, r-1, r*.07), (mix(cera, BRANCO, .3), cera, mix(cera, PRETO, .35)))
    por(im, disco(x, y, r*.6), (mix(cera, PRETO, .45), mix(cera, PRETO, .1)))
    a, b = r*.52, r*.17
    por(im, [(x, y-a), (x+b, y-b), (x+a, y), (x+b, y+b), (x, y+a), (x-b, y+b), (x-a, y), (x-b, y-b)],
        mix(papel, c.realce, .35) if aceso else mix(cera, BRANCO, .2))


def carga(c: Cores, aceso: bool) -> Image.Image:
    im = Image.new("RGBA", (13, 13))
    lacre(im, c, 6.5, 6.5, 6.2, aceso)
    return im


def caneta(im: Image.Image, c: Cores, x: int, y: int, w: int, h: int, bico: int) -> tuple[Image.Image, Image.Image]:
    """Corpo da caneta em volta da barra de MP, com anel e pena à direita."""
    tinta, _, _, m = tons(c)
    claro, escuro = mix(m, BRANCO, .55), mix(m, PRETO, .4)
    forma = Image.new("L", (w, h), 255)
    calha(im, forma, x, y, m, tinta)
    fim, meio = x+w, y+h/2
    por(im, [(fim+3, y-1), (fim+9, y), (fim+bico, meio), (fim+9, y+h), (fim+3, y+h+1)], (claro, m, escuro), (tinta, 1))
    por(im, [(fim+6, y+2), (fim+9, y+2), (fim+bico-6, meio-.6), (fim+6, meio-.6)], claro)
    traco(im, tinta, .9, [(fim+12, meio), (fim+bico-3, meio)])
    por(im, disco(fim+12, meio, 1.7), tinta)
    por(im, caixa(fim, y-3, 6, h+6, 1), (claro, m, escuro), (tinta, 1))
    por(im, caixa(x-5, y-3, 6, h+6, 1), (claro, m, escuro), (tinta, 1))
    return par_de_barras(forma, c.mp)


def picote(x: float, y: float, w: float, h: float, n: int, m: int, size: tuple[int, int]) -> Image.Image:
    """Papel de selo: retângulo com a borda mordida em toda a volta."""
    def desenho(d, k):
        d.rectangle([x*k, y*k, (x+w)*k-1, (y+h)*k-1], fill=255)
        pontos = [(x+w*i/n, b) for i in range(n+1) for b in (y, y+h)] + [(a, y+h*i/m) for i in range(m+1) for a in (x, x+w)]
        for a, b in pontos:
            d.ellipse([(a-1.5)*k, (b-1.5)*k, (a+1.5)*k, (b+1.5)*k], fill=0)
    return mascara(size, desenho)


def selo(im: Image.Image, c: Cores, x: int, y: int, lado: int, raio: float) -> None:
    """Selo postal com janela em arco, aberta para a foto."""
    tinta, papel, papel2, m = tons(c)
    n = round(lado/5.6)
    forma = picote(x, y, lado, lado, n, n, im.size)
    pintar(im, tinta, forma.filter(ImageFilter.MaxFilter(3)))
    pintar(im, degrade(im.size, papel, papel2), forma)
    cor = mix(c.titulo, c.botao, .35)
    por(im, caixa(x+4, y+4, lado-8, lado-8), (mix(cor, BRANCO, .12), mix(cor, PRETO, .25)), (mix(cor, PRETO, .5), 1))
    cx, cy = x+lado/2, y+lado/2
    raios = [[(cx+raio*cos(a), cy+raio*sin(a)), (cx+lado*.62*cos(a), cy+lado*.62*sin(a))] for a in (pi*(1+k/12) for k in range(1, 12) if k not in (5, 6, 7))]
    quadro = Image.new("RGBA", im.size)
    traco(quadro, mix(cor, BRANCO, .38), .8, *raios)
    pintar(im, quadro, poligono(im.size, caixa(x+5, y+5, lado-10, lado-10)))

    def arco(r: float) -> Pontos:
        return [(cx+r*cos(a), cy+r*sin(a)) for a in (pi*(1+k/24) for k in range(25))]+[(cx+r, cy+r), (cx-r, cy+r)]
    por(im, arco(raio+2.6), tinta)
    por(im, arco(raio+1.9), (mix(m, BRANCO, .6), m))
    por(im, arco(raio+.6), tinta)
    furar(im, poligono(im.size, arco(raio)))


@modelo("cartas", "Cartas", EM_CIMA)
def em_cima(c: Cores) -> Modelo:
    im = Image.new("RGBA", (288, 92))
    tinta, papel, papel2, m = tons(c)
    # A carta sai do envelope, com a borda direita rasgada.
    rasgo = [(270+2.2*sin(y*1.7)+1.6*sin(y*.61), y) for y in range(4, 64, 3)]
    por(im, [(92, 3), (270, 3), *rasgo, (268, 63), (92, 63)], carta(c), (tinta, 1), (papel2, 1))
    traco(im, mix(m, papel, .4), 1, [(108, 22.5), (262, 22.5)])
    # Envelope, tarja e dobras apontando para a foto.
    fora, dentro = caixa(17, 2, 88, 88, 3), caixa(22, 7, 78, 78, 1)
    por(im, fora, (papel, papel2), (tinta, 1))
    tarja(im, c, caixa(18, 3, 86, 86, 2.5), dentro)
    traco(im, mix(papel2, PRETO, .3), .8, [(22, 7), (100, 85)], [(100, 7), (22, 85)], [*dentro, dentro[0]])
    # Medalhão da foto e o lacinho com o broche.
    claro, escuro = mix(m, BRANCO, .6), mix(m, PRETO, .45)
    for r, cor in ((40, tinta), (39, (claro, m, escuro)), (36.8, (escuro, m, claro)), (35, tinta)):
        por(im, disco(61, 45, r), cor)
    furar(im, poligono(im.size, disco(61, 45, 34)))
    azul = mix(c.mp, PRETO, .12)
    for s in (-1, 1):
        por(im, [(61, 9), (61+s*14, 2.5), (61+s*17, 9), (61+s*13, 15)], (mix(azul, BRANCO, .4), mix(azul, PRETO, .3)), (tinta, 1))
    por(im, disco(61, 8.5, 6.5), (claro, escuro), (tinta, 1))
    por(im, disco(61, 8.5, 3.8), (mix(c.enfeite, BRANCO, .5), mix(c.enfeite, PRETO, .3)), (tinta, 1))
    forma = fita(166, 14)
    calha(im, forma, 110, 26, m, tinta)
    return Modelo(
        corpo=im,
        barras={
            "hp": Barra(110, 26, *cetim(forma, c.hp)), "mp": Barra(112, 46, *caneta(im, c, 112, 46, 134, 11, 38)),
            "cargas": Barra(110, 69, *cargas(lambda aceso: carga(c, aceso), 15)),
        },
        textos={"nivel": (122, 13), "nome": (194, 13), "hp": (188, 33), "mp": (179, 51)},
        icones={"elemento": (192, 68), "asas": (211, 66), "lider": (15, 1), "estado": (88, 73)},
    )


@modelo("cartas", "Cartas", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    im = Image.new("RGBA", (760, 86))
    tinta, papel, papel2, m = tons(c)
    # Fita do HP: a ponta dobrada passa por trás e termina em rabo de andorinha.
    atras = mix(c.hp, PRETO, .5)
    por(im, [(3, 44), (64, 44), (64, 63), (3, 63), (14, 53.5)], (atras, mix(atras, PRETO, .35)), (tinta, 1), (m, 1))
    por(im, [(46, 54), (64, 54), (64, 63)], mix(atras, PRETO, .6))
    banda = Image.new("L", (252, 18), 255)
    calha(im, banda, 46, 35, m, tinta)
    mp = caneta(im, c, 466, 37, 226, 14, 62)
    # Envelope aberto: aba erguida, carta com o nome e o bolso da frente.
    por(im, [(300, 36), (300, 33), (370, 2), (380, 0), (390, 2), (460, 33), (460, 36)], (papel2, mix(papel2, PRETO, .3)), (tinta, 1), (papel, 1))
    por(im, caixa(320, 12, 120, 50, 2), carta(c), (tinta, 1), (papel2, 1))
    bolso = [(300, 33), (380, 57), (460, 33), (460, 83), (457, 86), (303, 86), (300, 83)]
    por(im, bolso, (papel, papel2), (tinta, 1))
    tarja(im, c, [(301, 34), (380, 58), (459, 34), (459, 85), (301, 85)], [(305, 30), (380, 30), (455, 30), (455, 81), (305, 81)])
    sombra = mix(papel2, PRETO, .3)
    traco(im, sombra, .9, [(305, 81), (368, 53)], [(455, 81), (392, 53)])
    lacre(im, c, 380, 54, 11)
    # Selinho do nível, colado no canto.
    forma = picote(272, 58, 36, 27, 7, 5, im.size)
    pintar(im, tinta, forma.filter(ImageFilter.MaxFilter(3)))
    pintar(im, papel, forma)
    por(im, caixa(275, 61, 30, 21), (c.titulo, c.titulo2), (mix(c.titulo2, PRETO, .4), 1))
    quadro = Image.new("RGBA", (94, 92))
    selo(quadro, c, 2, 1, 90, 35.5)
    return Modelo(
        corpo=im,
        barras={
            "hp": Barra(46, 35, *cetim(banda, c.hp)), "mp": Barra(466, 37, *mp),
            "cargas": Barra(343, 67, *cargas(lambda aceso: carga(c, aceso), 15)),
        },
        textos={"nome": (380, 23), "nivel": (290, 71), "hp": (172, 44), "mp": (579, 44)},
        icones={"lider": (470, 60), "estado": (494, 61), "elemento": (515, 61), "asas": (536, 59)},
        buffs=(46, -40, 18),
        moldura=quadro, moldura_em=(14, 0),
    )


@modelo("cartas", "Cartas", ALVO)
def alvo(c: Cores) -> Modelo:
    im = Image.new("RGBA", (280, 84))
    tinta, papel, papel2, m = tons(c)
    # Telegrama com a ponta picotada.
    borda = [(276+1.6*abs(sin((y-7)*pi/5.7)), y) for y in range(6, 70)]
    por(im, [(60, 6), *borda, (60, 69)], carta(c), (tinta, 1), (papel2, 1))
    traco(im, mix(m, papel, .4), 1, [(84, 24.5), (268, 24.5)])
    selo(im, c, 1, 5, 74, 29)
    forma = fita(182, 13)
    calha(im, forma, 84, 28, m, tinta)
    mp = caneta(im, c, 86, 45, 150, 10, 32)
    fio = Image.new("L", (150, 3), 255)
    calha(im, fio, 86, 60, tinta)
    return Modelo(
        corpo=im,
        barras={"hp": Barra(84, 28, *cetim(forma, c.hp)), "mp": Barra(86, 45, *mp), "terceira": Barra(86, 60, *par_de_barras(fio, c.exp))},
        textos={"nivel": (96, 16), "nome": (168, 16), "hp": (170, 34), "mp": (161, 50), "terceira": (256, 61)},
        icones={"asas": (232, 3), "elemento": (254, 6), "estado": (252, 72)},
        buffs=(84, 72, 16),
    )
