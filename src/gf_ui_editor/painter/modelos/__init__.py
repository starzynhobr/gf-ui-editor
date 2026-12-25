"""Modelos de placa do personagem (em cima ou embaixo) e do alvo."""
from __future__ import annotations

from . import apoteca, cartas, chifres, coracao, cristal, duelo, faixa, navio, neon, trio, xadrez  # noqa: F401 (cada um se registra)
from .base import ALVO, EM_CIMA, EMBAIXO, REGISTROS

# A ordem é a do Estúdio. Modelo novo entra aqui e no import acima (o empacotador só vê imports escritos).
_ARQUIVOS = ("faixa", "trio", "duelo", "cartas", "xadrez", "apoteca", "cristal", "navio", "neon", "coracao", "chifres")

PADRAO = "padrao"  # o desenho da própria Violet, pintado pelo tema (só em cima e no alvo)
INICIAL = {EM_CIMA: PADRAO, EMBAIXO: "faixa", ALVO: PADRAO}


def lista(onde: str) -> list[dict[str, str]]:
    """[{id, name}] dos modelos de um lugar, com o Padrão primeiro onde ele existe."""
    base = [] if onde == EMBAIXO else [{"id": PADRAO, "name": "Padrão"}]
    return base + [{"id": r.id, "name": r.nome} for r in (REGISTROS.get((onde, id)) for id in _ARQUIVOS) if r]


def valido(onde: str, id: object) -> bool:
    return isinstance(id, str) and ((onde, id) in REGISTROS or (id == PADRAO and onde != EMBAIXO))
