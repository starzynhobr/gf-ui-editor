"""Contraste WCAG em sRGB para o miolo que recebe texto."""
from functools import lru_cache

RGB = tuple[int,int,int]
PRETO = (0,0,0)
BRANCO = (255,255,255)


def linear(v: int) -> float:
    """Lineariza um canal sRGB."""
    x = v/255
    return x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4


LUT = tuple(map(linear,range(256)))


def luminancia(c: RGB) -> float:
    """Calcula a luminância relativa."""
    return .2126*LUT[c[0]]+.7152*LUT[c[1]]+.0722*LUT[c[2]]


def contraste(a: RGB,b: RGB) -> float:
    """Razão de contraste entre duas cores opacas."""
    x,y = sorted((luminancia(a),luminancia(b)))
    return (y+.05)/(x+.05)


@lru_cache(1024)
def legivel(preferida: RGB, *fundos: RGB) -> RGB:
    """Preserva a cor se possível, senão escolhe o maior contraste mínimo."""
    def minimo(tinta: RGB) -> float:
        return min(contraste(tinta,f) for f in fundos)
    return preferida if minimo(preferida)>=4.5 else max((PRETO,BRANCO),key=minimo)


@lru_cache(1024)
def ajustar(a: RGB,b: RGB) -> tuple[RGB,RGB]:
    """Quando nem preto nem branco servem, desloca o degradê por inteiro."""
    tinta = legivel(BRANCO,a,b)
    extremo = 0 if tinta==BRANCO else 255
    for i in range(101):
        u,v = [tuple(round(c+(extremo-c)*i/100) for c in cor) for cor in (a,b)]
        if min(contraste(tinta,u),contraste(tinta,v))>=4.5:
            return u,v
    return a,b
