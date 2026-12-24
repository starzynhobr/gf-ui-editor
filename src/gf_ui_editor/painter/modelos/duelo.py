"""Duelo: HP à esquerda, MP à direita e o nome no escudo do meio."""
from __future__ import annotations

from PIL import Image

from .base import EMBAIXO, FOTO, Barra, Cores, Modelo, mix, modelo
from .traco import PRETO, cargas, degrade, furar, par_de_barras, peca, pintar, poligono

L, A = 720, 50


def losango(c: Cores, aceso: bool) -> Image.Image:
    forma = poligono((13, 13), [(6.5, 0), (13, 6.5), (6.5, 13), (0, 6.5)])
    return peca(forma, c.realce if aceso else mix(c.painel, PRETO, .5), (mix(c.borda, PRETO, .7), 1), (c.borda, 1))


def moldura(c: Cores, corte: int = 12) -> Image.Image:
    """Quadro fino com dois cantos cortados, para a foto que fica no alto."""
    n = 88
    x, y, w, h = FOTO[0]-17, FOTO[1]-1, FOTO[2], FOTO[3]
    fora = poligono((n, n), [(corte, 0), (n, 0), (n, n-corte), (n-corte, n), (0, n), (0, corte)])
    im = peca(fora, c.fundo, (mix(c.borda, PRETO, .7), 1), (c.borda, 1))
    k = corte-6
    furar(im, poligono((w, h), [(k, 0), (w, 0), (w, h-k), (w-k, h), (0, h), (0, k)]), (x, y))
    return im


@modelo("duelo", "Duelo", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    corpo = Image.new("RGBA", (L, A))
    contorno = ((mix(c.borda, PRETO, .75), 1), (c.borda, 1))
    # As duas asas: uma é o espelho da outra.
    asa = [(0, 12), (12, 0), (270, 0), (250, 30), (84, 30), (72, 42), (14, 42), (0, 28)]
    forma = poligono((272, 44), asa)
    esquerda = peca(forma, degrade((272, 44), c.fundo, c.fundo2), *contorno)
    corpo.alpha_composite(esquerda, (0, 2))
    corpo.alpha_composite(esquerda.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (L-272, 2))
    # Escudo do nome, na frente das asas.
    escudo = poligono((212, A), [(18, 0), (194, 0), (212, 18), (188, A), (24, A), (0, 18)])
    corpo.alpha_composite(peca(escudo, degrade((212, A), c.titulo, c.titulo2), *contorno, (mix(c.titulo2, PRETO, .35), 1)), (254, 0))
    fio = poligono((150, 2), [(0, 0), (150, 0), (150, 2), (0, 2)])
    pintar(corpo, degrade((150, 2), c.titulo2, c.realce, c.titulo2, horizontal=True), fio, (285, 25))
    barra = [(9, 0), (240, 0), (228, 18), (0, 18), (0, 9)]
    hp = par_de_barras(poligono((240, 18), barra), c.hp)
    mp = par_de_barras(poligono((240, 18), [(240-x, y) for x, y in barra]), c.mp)
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(6, 8, *hp), "mp": Barra(L-246, 8, *mp),
            "cargas": Barra(312, 31, *cargas(lambda aceso: losango(c, aceso), 19)),
        },
        textos={"nome": (360, 14), "nivel": (42, 36), "hp": (126, 17), "mp": (L-126, 17)},
        icones={"elemento": (L-68, 28), "asas": (L-48, 25), "lider": (274, 30), "estado": (430, 31)},
        buffs=(8, -40, 18),
        moldura=moldura(c),
    )
