"""Tramas periódicas no espaço da janela montada."""
from __future__ import annotations
from functools import lru_cache
import numpy as np
from PIL import Image
from .receita import Recipe
from .superficies import rgb


@lru_cache(128)
def ladrilho(kind: str, size: int, strength: int, repeat: int) -> Image.Image:
    """Fecha um número inteiro de ciclos por faixa repetível."""
    periodo = size
    if kind == "planks":
        periodo = round(size*1.8)
    elif kind in ("dots", "lines"):
        periodo = round(size*.7)
    elif kind == "carbon":
        periodo = max(4, round(size*.4))
    altura = repeat or periodo
    n = max(1, round(altura/periodo))
    y, x = np.mgrid[:altura, :periodo]
    y = np.rint(y * periodo * n / altura).astype(int)
    if kind == "grid":
        mask = (x == 0) | (y % periodo == 0)
    elif kind == "diamond":
        mask = ((x+y) % periodo == 0) | ((x-y) % periodo == 0)
    elif kind == "dots":
        mask = (x-periodo//2)**2 + (y % periodo-periodo//2)**2 <= 2
    elif kind == "planks":
        mask = (y % periodo < 2)
    elif kind == "lines":
        mask = (x+y) % periodo == 0
    else:
        mask = ((x+y) % periodo < periodo/2) & ((x-y) % periodo < periodo/2)
    return Image.fromarray(np.uint8(mask * round(strength*(.82 if kind=="carbon" else 1.275))))


def aplicar(im: Image.Image, recipe: Recipe, fase: tuple[int,int,int]) -> None:
    """Aplica o padrão com a origem e o período da montagem."""
    p = recipe["pattern"]
    if p["kind"] == "none" or not p["strength"]:
        return
    x, y, repeat = fase
    tile = ladrilho(p["kind"], p["size"], p["strength"], repeat)
    w, h = im.size
    x %= tile.width
    y %= tile.height
    array = np.tile(np.asarray(tile), ((y+h)//tile.height+1, (x+w)//tile.width+1))
    mask = Image.fromarray(array[y:y+h,x:x+w].copy())
    im.paste(rgb(p["color"]), (0,0,w,h), mask)

