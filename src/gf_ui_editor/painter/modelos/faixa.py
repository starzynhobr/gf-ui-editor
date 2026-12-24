"""Faixa: a placa lisa, como uma janela do tema. É o modelo de partida embaixo."""
from __future__ import annotations

from PIL import Image

from .base import EMBAIXO, Barra, Cores, Modelo, mix, modelo
from .duelo import losango, moldura
from .traco import PRETO, cargas, degrade, par_de_barras, peca, pintar, poligono

L, A = 620, 62


@modelo("faixa", "Faixa", EMBAIXO)
def embaixo(c: Cores) -> Modelo:
    n = 8
    forma = poligono((L, A), [(n, 0), (L-n, 0), (L, n), (L, A-n), (L-n, A), (n, A), (0, A-n), (0, n)])
    corpo = peca(forma, degrade((L, A), c.fundo, c.fundo2), (mix(c.borda, PRETO, .75), 1), (c.borda, 1))
    topo = Image.new("L", (L, A))
    topo.paste(forma.crop((2, 2, L-2, 21)), (2, 2))
    pintar(corpo, degrade((L, A), c.titulo, c.titulo2, c.titulo2, c.titulo2), topo)
    corpo.paste((*c.realce, 255), (2, 20, L-2, 21))
    hp = par_de_barras(Image.new("L", (604, 15), 255), c.hp)
    mp = par_de_barras(Image.new("L", (604, 11), 255), c.mp)
    return Modelo(
        corpo=corpo,
        barras={
            "hp": Barra(8, 25, *hp), "mp": Barra(8, 44, *mp),
            "cargas": Barra(52, 4, *cargas(lambda aceso: losango(c, aceso), 19)),
        },
        textos={"nivel": (28, 11), "nome": (L//2, 11), "hp": (L//2, 32), "mp": (L//2, 49)},
        icones={"lider": (L-30, 3), "estado": (L-50, 3), "asas": (L-74, 1), "elemento": (L-94, 3)},
        buffs=(0, -38, 18),
        moldura=moldura(c),
    )
