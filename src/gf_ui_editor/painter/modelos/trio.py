"""Trio: HP, MP e nome em três peças soltas, com o número numa aba embaixo de cada barra."""
from __future__ import annotations

from PIL import Image

from .base import EMBAIXO, Barra, Cores, Modelo, mix, modelo
from .duelo import losango, moldura
from .traco import PRETO, cargas, degrade, par_de_barras, peca, pintar, poligono

L, A = 700, 48
BARRA, NOME = 222, 236  # largura das peças de HP/MP e do nome; 10 px de ar entre elas


def _pilula(w: int, h: int) -> list[tuple[float, float]]:
    return [(h/2, 0), (w-h/2, 0), (w, h/2), (w-h/2, h), (h/2, h), (0, h/2)]


@modelo("trio", "Trio", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    corpo = Image.new("RGBA", (L, A))
    contorno = ((mix(c.borda, PRETO, .75), 1), (c.borda, 1))
    fundo = lambda w, h: degrade((w, h), c.fundo, c.fundo2)  # noqa: E731
    aba = poligono((108, 22), [(0, 0), (108, 0), (94, 22), (14, 22)])
    for x in (0, BARRA+10):
        corpo.alpha_composite(peca(aba, fundo(108, 22), *contorno), (x+57, 22))
        corpo.alpha_composite(peca(poligono((BARRA, 26), _pilula(BARRA, 26)), fundo(BARRA, 26), *contorno), (x, 0))
    x = L-NOME
    linha = poligono((180, 24), [(0, 0), (180, 0), (166, 24), (14, 24)])
    corpo.alpha_composite(peca(linha, fundo(180, 24), *contorno), (x+28, 22))
    corpo.alpha_composite(peca(poligono((NOME, 26), _pilula(NOME, 26)), degrade((NOME, 26), c.titulo, c.titulo2), *contorno), (x, 0))
    ponta = poligono((11, 11), [(5.5, 0), (11, 5.5), (5.5, 11), (0, 5.5)])
    for px in (x+9, x+NOME-20):
        pintar(corpo, c.realce, ponta, (px, 7))
    forma = poligono((BARRA-10, 16), _pilula(BARRA-10, 16))
    hp, mp = par_de_barras(forma, c.hp), par_de_barras(forma, c.mp)
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(5, 5, *hp), "mp": Barra(BARRA+15, 5, *mp),
            "cargas": Barra(x+72, 28, *cargas(lambda aceso: losango(c, aceso), 15)),
        },
        textos={"hp": (111, 33), "mp": (BARRA+121, 33), "nome": (x+NOME//2, 13), "nivel": (x+56, 34)},
        icones={"elemento": (x+150, 26), "asas": (x+168, 24), "lider": (x+210, 27), "estado": (x+8, 28)},
        buffs=(5, -40, 18),
        moldura=moldura(c),
    )
