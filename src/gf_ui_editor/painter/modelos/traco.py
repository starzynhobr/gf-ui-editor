"""Ferramentas de desenho comuns aos modelos: formas lisas, barras em relevo e molduras."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from math import ceil

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .base import RGB, Cores, luz, mix

Pontos = list[tuple[float, float]]
BRANCO, PRETO = (255, 255, 255), (0, 0, 0)
_ESCALA = 4


def mascara(size: tuple[int, int], desenho: Callable[[ImageDraw.ImageDraw, int], None]) -> Image.Image:
    """Máscara com borda suave. `desenho(d, k)` desenha em branco com tudo multiplicado por k."""
    w, h = size
    im = Image.new("L", (w*_ESCALA, h*_ESCALA))
    desenho(ImageDraw.Draw(im), _ESCALA)
    return im.resize(size, Image.Resampling.BOX)


def poligono(size: tuple[int, int], pontos: Sequence[tuple[float, float]]) -> Image.Image:
    return mascara(size, lambda d, k: d.polygon([(x*k, y*k) for x, y in pontos], fill=255))


def degrade(size: tuple[int, int], *paradas: RGB, horizontal: bool = False) -> Image.Image:
    w, h = size
    n = w if horizontal else h
    t = np.linspace(0, len(paradas)-1, n)
    linha = np.stack([np.interp(t, range(len(paradas)), [p[c] for p in paradas]) for c in range(3)], -1).round().astype("uint8")
    a = np.broadcast_to(linha[None] if horizontal else linha[:, None], (h, w, 3))
    return Image.fromarray(a.copy())


def encolher(forma: Image.Image, n: int) -> Image.Image:
    """A mesma forma n pixels para dentro (também a partir da beirada da imagem)."""
    if n <= 0:
        return forma
    w, h = forma.size
    folga = Image.new("L", (w+2*n+2, h+2*n+2))
    folga.paste(forma, (n+1, n+1))
    return folga.filter(ImageFilter.MinFilter(2*n+1)).crop((n+1, n+1, n+1+w, n+1+h))


def pintar(alvo: Image.Image, tinta: Image.Image | RGB, forma: Image.Image, em: tuple[int, int] = (0, 0)) -> None:
    """Pinta `tinta` em `alvo` (RGBA) através da máscara, somando o alfa."""
    camada = tinta.convert("RGBA") if isinstance(tinta, Image.Image) else Image.new("RGBA", forma.size, (*tinta, 255))
    camada.putalpha(ImageChops.multiply(camada.getchannel("A"), forma))
    alvo.alpha_composite(camada, em)


def peca(forma: Image.Image, miolo: Image.Image | RGB, *contornos: tuple[RGB, int]) -> Image.Image:
    """Forma com contornos de fora para dentro: `peca(m, miolo, (preto, 1), (dourado, 2))`."""
    im = Image.new("RGBA", forma.size)
    dentro = 0
    for cor, largura in contornos:
        pintar(im, cor, encolher(forma, dentro))
        dentro += largura
    pintar(im, miolo, encolher(forma, dentro))
    return im


def furar(im: Image.Image, forma: Image.Image, em: tuple[int, int] = (0, 0)) -> None:
    """Abre um buraco transparente (a foto do jogo aparece por ele)."""
    buraco = Image.new("L", im.size)
    buraco.paste(forma, em)
    im.putalpha(ImageChops.subtract(im.getchannel("A"), buraco))


def par_de_barras(forma: Image.Image, cor: RGB, fim: RGB | None = None) -> tuple[Image.Image, Image.Image]:
    """(vazia, cheia) com relevo, na forma pedida. `fim` faz o degradê até outra cor."""
    w, h = forma.size
    cheia = degrade((w, h), cor, fim or mix(cor, BRANCO, .18), horizontal=True)
    brilho = np.concatenate([np.linspace(.38, .08, max(1, h//2)), np.linspace(0, -.34, h-max(1, h//2))])
    a = np.asarray(cheia).astype(float)
    f = brilho[:, None, None]
    a = np.where(f >= 0, a+(255-a)*f, a*(1+f)).round().astype("uint8")
    vazia = degrade((w, h), mix(cor, PRETO, .88), mix(cor, PRETO, .76))
    saida = []
    for im in (vazia, Image.fromarray(a)):
        im = im.convert("RGBA")
        im.putalpha(forma)
        saida.append(im)
    return saida[0], saida[1]


def cargas(simbolo: Callable[[bool], Image.Image], passo: int) -> tuple[Image.Image, Image.Image]:
    """(vazia, cheia) com 5 símbolos; `simbolo(aceso)` devolve um RGBA de até `passo` de largura."""
    tiras = []
    for aceso in (False, True):
        s = simbolo(aceso)
        im = Image.new("RGBA", (passo*5, s.height))
        for k in range(5):
            im.alpha_composite(s, (passo*k+(passo-s.width)//2, 0))
        tiras.append(im)
    return tiras[0], tiras[1]


def metal(c: Cores) -> RGB:
    """A borda do tema, ou um cobre do realce quando ela é preta demais para aparecer."""
    return c.borda if luz(c.borda) >= 70 else mix(c.realce, c.slot_borda, .45)


def por(im: Image.Image, pontos: Pontos, miolo, *contornos: tuple[RGB, int]) -> None:
    """Polígono com contornos; `miolo` é uma cor ou várias (degradê de cima para baixo)."""
    x, y = (max(0, int(min(p[k] for p in pontos))) for k in (0, 1))
    w, h = (min(im.size[k], ceil(max(p[k] for p in pontos)))-(x, y)[k] for k in (0, 1))
    forma = poligono((w, h), [(a-x, b-y) for a, b in pontos])
    im.alpha_composite(peca(forma, degrade((w, h), *miolo) if isinstance(miolo[0], tuple) else miolo, *contornos), (x, y))


def calha(im: Image.Image, forma: Image.Image, x: int, y: int, *aros: RGB) -> None:
    """Aros de 1 px em volta do lugar de uma barra, de dentro para fora."""
    n = len(aros)
    f = Image.new("L", (forma.width+2*n, forma.height+2*n))
    f.paste(forma, (n, n))
    for k in range(n, 0, -1):
        pintar(im, aros[k-1], f.filter(ImageFilter.MaxFilter(2*k+1)), (x-n, y-n))
