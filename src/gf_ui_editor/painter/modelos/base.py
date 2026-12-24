"""Contrato dos modelos de placa e de alvo.

Um modelo é uma função `desenhar(c: Cores) -> Modelo` decorada com `@modelo(...)`. Ela só desenha e
diz onde ficam barras, textos e ícones, sempre em coordenadas do próprio `corpo`; a textura, os
recortes e o XML são montados a partir disso (`montagem.py`). Toda cor sai de `Cores`, para o mesmo
modelo servir em qualquer tema.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PIL import Image

from ..superficies import Paleta, luz, mix, rgb

RGB = tuple[int, int, int]
Ponto = tuple[int, int]
EM_CIMA, EMBAIXO, ALVO = "top", "bottom", "target"
# Buracos das fotos, desenhadas pelo jogo sempre no mesmo lugar (a arte fica por cima delas).
FOTO = (23, 7, 76, 76)  # sua foto, na janela que começa no canto da tela
FOTO_ALVO = (21, 9, 66, 66)  # foto do alvo, na janela dele; o centro da tela é x = 133
MEIO_ALVO = 133


@dataclass(frozen=True)
class Cores:
    """Tintas do tema, já resolvidas."""
    fundo: RGB
    fundo2: RGB
    painel: RGB
    borda: RGB
    realce: RGB
    titulo: RGB
    titulo2: RGB
    texto: RGB
    botao: RGB
    slot: RGB
    slot_borda: RGB
    enfeite: RGB
    hp: RGB
    mp: RGB
    exp: RGB

    @property
    def claro(self) -> bool:
        return luz(self.painel) >= 128


def cores(receita: dict) -> Cores:
    p = Paleta(receita)
    a, b = p.faixa_titulo()
    h = receita["hud"]
    return Cores(
        p.fundo, p.base, p.painel, p.borda, p.realce, a, b, p.texto, p.botao, p.slot, p.slot_borda,
        rgb(receita["corners"]["ornamentColor"]), rgb(h["hp"]), rgb(h["mp"]), rgb(h["exp"]),
    )


@dataclass
class Barra:
    """O jogo desenha `vazia` inteira e, por cima, `cheia` cortada da esquerda para a direita."""
    x: int
    y: int
    vazia: Image.Image
    cheia: Image.Image


@dataclass
class Modelo:
    corpo: Image.Image  # RGBA; furos transparentes onde passa a foto
    # hp e mp obrigatórias; `cargas` (5 passos de largura igual) na placa; `terceira` no alvo.
    barras: dict[str, Barra]
    # Centro de cada texto: nivel, nome, hp, mp (e terceira no alvo).
    textos: dict[str, Ponto]
    # Canto de cada ícone 16x16: lider (19x16), estado, elemento, asas (20x20), pet (102x34), vip, extra (39x39).
    # Quem não aparecer aqui fica num lugar padrão, fora da arte.
    icones: dict[str, Ponto] = field(default_factory=dict)
    # (x, y, passo) da primeira das duas linhas de 10 buffs; None esconde (o jogo já tem os painéis flutuantes).
    buffs: tuple[int, int, int] | None = None
    # Embaixo: a moldura da foto, separada, e onde ela começa na tela.
    moldura: Image.Image | None = None
    moldura_em: Ponto = (17, 1)
    # Alvo: onde o corpo começa na janela dele (o buraco da foto é FOTO_ALVO menos isto).
    corpo_em: Ponto = (16, 0)


@dataclass(frozen=True)
class Registro:
    id: str
    nome: str
    onde: str
    desenhar: Callable[[Cores], Modelo]


REGISTROS: dict[tuple[str, str], Registro] = {}


def modelo(id: str, nome: str, onde: str) -> Callable:
    """Registra um modelo. `nome` é o que aparece no Estúdio, em português (traduzido na interface)."""
    def marcar(funcao: Callable[[Cores], Modelo]) -> Callable[[Cores], Modelo]:
        if (onde, id) in REGISTROS:
            raise ValueError(f"Modelo repetido: {onde}/{id}")
        REGISTROS[(onde, id)] = Registro(id, nome, onde, funcao)
        return funcao
    return marcar


__all__ = [
    "ALVO", "Barra", "Cores", "EMBAIXO", "EM_CIMA", "FOTO", "FOTO_ALVO", "MEIO_ALVO", "Modelo", "RGB",
    "REGISTROS", "cores", "luz", "mix", "modelo",
]
