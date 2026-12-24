"""Modelos de placa do personagem (em cima ou embaixo) e do alvo."""
from __future__ import annotations

from importlib import import_module

from .base import ALVO, EM_CIMA, EMBAIXO, REGISTROS

# A ordem é a do Estúdio. O executável não lista pasta: cada arquivo de modelo entra aqui.
_ARQUIVOS = ("faixa", "trio", "duelo", "cartas", "xadrez", "apoteca", "cristal", "navio", "neon", "coracao", "chifres")
for _nome in _ARQUIVOS:
    import_module(f".{_nome}", __name__)

PADRAO = "padrao"  # o desenho da própria Violet, pintado pelo tema (só em cima e no alvo)
INICIAL = {EM_CIMA: PADRAO, EMBAIXO: "faixa", ALVO: PADRAO}


def lista(onde: str) -> list[dict[str, str]]:
    """[{id, name}] dos modelos de um lugar, com o Padrão primeiro onde ele existe."""
    base = [] if onde == EMBAIXO else [{"id": PADRAO, "name": "Padrão"}]
    return base + [{"id": r.id, "name": r.nome} for r in (REGISTROS.get((onde, id)) for id in _ARQUIVOS) if r]


def valido(onde: str, id: object) -> bool:
    return isinstance(id, str) and ((onde, id) in REGISTROS or (id == PADRAO and onde != EMBAIXO))
