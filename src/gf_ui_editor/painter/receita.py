"""Leitura defensiva do contrato v2 e dos recursos empacotados."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from copy import deepcopy

DADOS = Path(__file__).parent / "dados"
Recipe = dict[str, Any]
Piece = dict[str, Any]


def dados(nome: str) -> dict:
    """Carrega um índice local independente da instalação do editor."""
    return json.loads((DADOS / nome).read_text(encoding="utf8"))


PADRAO = dados("padrao.json")
MAPA = dados("pecas.json")
MORTAS = frozenset(dados("mortas.json"))
JANELAS = dados("janelas.json")
# Onde o jogo escreve o nome em cada faixa de título: [alinhamento, x dentro da faixa].
TITULOS = dados("titulos.json")
# Painéis que o jogo desenha por cima do fundo: [janela, posição nela, recorte no atlas].
CONTINUACOES = dados("continuacoes.json")
OPCOES = {
    "window.fill": "flat gradient",
    "title.style": "band plate line",
    "title.align": "center left",
    "corners.shape": "square chamfer notch cut step round",
    "corners.where": "all top bottom diagonal",
    "corners.ornament": "none bracket rivet crystal leaf",
    "pattern.kind": "none carbon grid diamond lines dots planks",
    "buttons.shape": "square pill chamfer notch point",
    "buttons.fill": "gradient flat outline",
    "topButtons.shape": "square round diamond crystal symbol",
    "slots.shape": "square soft circle",
}
LIMITES = {"window.borderWidth": (1, 4), "corners.size": (4, 22),
           "pattern.strength": (0, 100), "pattern.size": (8, 36)}


def valido(chave: str, valor: Any, base: Any) -> bool:
    """Valida uma chave isoladamente, sem coerção de strings ou booleanos."""
    if chave in LIMITES:
        lo, hi = LIMITES[chave]
        return type(valor) is int and lo <= valor <= hi
    if chave in OPCOES:
        return isinstance(valor, str) and valor in OPCOES[chave].split()
    if isinstance(base, str) and base.startswith("#"):
        return isinstance(valor, str) and bool(re.fullmatch("#[0-9a-fA-F]{6}", valor))
    return type(valor) is type(base)


def normalizar(recipe: object) -> Recipe:
    """Completa somente os módulos aplicados, sem modificar o argumento."""
    r = deepcopy(PADRAO)
    if not isinstance(recipe, dict) or type(recipe.get("schema",2)) is not int or recipe.get("schema", 2) != 2:
        return r
    for grupo in ("window", "title", "buttons", "topButtons", "slots", "text", "pattern", "corners", "hud"):
        entrada = recipe.get(grupo)
        if isinstance(entrada, dict):
            for k, base in r[grupo].items():
                if grupo=="hud" and k not in ("hp","mp","exp"):
                    continue
                if k in entrada and valido(grupo + "." + k, entrada[k], base):
                    r[grupo][k] = entrada[k]
    # Já validadas por quem chama (tipo, tamanho e limites).
    if isinstance(recipe.get("images"), dict) and recipe["images"]:
        r["images"] = recipe["images"]
    return r


def font_colors(recipe: object, fundo: str = "botao", estado: str = "normal") -> dict[str, str]:
    """Resolve texto por papel ou #rrggbb e título pela faixa da receita."""
    from .superficies import Paleta, rgb
    from .contraste import legivel
    r = normalizar(recipe)
    pal = Paleta(r)
    if re.fullmatch("#[0-9a-fA-F]{6}",fundo):
        cores = (rgb(fundo),)
    elif fundo=="titulo":
        cores = pal.faixa_titulo()
    else:
        cores = pal.tintas({"papel":fundo,"estado":estado,"estilo":"padrao"})[:2]
    return {k:"#"+bytes(legivel(rgb(r["text"][k]),*base)).hex()
            for k,base in (("color",cores),("titleColor",pal.faixa_titulo()))}

