"""Seleção da geometria real e da opacidade do atlas."""
from functools import lru_cache
from PIL import Image
from .receita import MAPA, Piece


@lru_cache(None)
def ativas(t: str) -> tuple[Piece,...]:
    """Fatias apenas amostram a composição do atlas, sem repintá-la."""
    return tuple(q for q in MAPA[t] if not q.get("herda") and not q.get("provisorio"))


def opacidade(t: str, alpha: Image.Image) -> None:
    """Equipara os fundos e as células da mochila aos de ElfInventory."""
    if t!="uiobj12.dds":
        return
    curva = list(range(256))
    curva[100],curva[220] = 200,251
    for box in ((1350,243,1768,307),(1350,308,1768,374)):
        alpha.paste(alpha.crop(box).point(curva),box)
