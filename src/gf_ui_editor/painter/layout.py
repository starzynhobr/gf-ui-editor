"""Coordenadas de montagem e resolução de faixas reaproveitadas."""
from __future__ import annotations
from dataclasses import dataclass
from collections import defaultdict
from functools import lru_cache
from .segmentos import ativas
from .receita import JANELAS, MORTAS

Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class Faixa:
    """Relação entre um recorte e sua posição na janela."""
    rect: Rect
    y: int
    total: int
    repetir: int
    nome: str

    @property
    def topo(self) -> bool:
        return self.y == 0

    @property
    def fim(self) -> bool:
        return self.y + self.rect[3] == self.total


@lru_cache(1)
def encaixes() -> dict[str, dict[Rect, Faixa]]:
    """Agrupa UVs horizontais que ocupam a mesma largura e se tocam em Y."""
    saida = defaultdict(dict)
    for nome, itens in JANELAS.items():
        if nome in MORTAS:
            continue
        grupos = defaultdict(list)
        for _, t, uv, (x, y, w, h) in itens:
            if t and x == 0 and w >= 90 and uv[2] == w and uv[1]>=0 and (uv[3]==h or uv[3]==1):
                grupos[w].append((y, h, t, tuple(uv)))
        for grupo in grupos.values():
            seq = []
            fim = 0
            for item in sorted(grupo):
                if item[0] == fim:
                    seq.append(item)
                    fim += item[1]
            if len(seq) < 2 or seq[0][1] < 18:
                continue
            periodo = seq[1][3][3] if len(seq)==3 and seq[1][3][3]<=36 else 0
            total = sum(rect[3] for _,_,_,rect in seq)
            offset = 0
            for _, _, t, rect in seq:
                saida[t].setdefault(rect, Faixa(rect, offset, total, periodo, nome))
                offset += rect[3]
    return saida


@lru_cache(64)
def molduras(t: str) -> dict[Rect, Faixa]:
    """Encontra contornos externos, excluindo seções internas e peças do HUD."""
    reais = {tuple(q["rect"]) for q in ativas(t)}
    faixas = {r:f for r,f in encaixes().get(t, {}).items() if r in reais}
    titulos = {tuple(q["rect"][:3]) for q in ativas(t) if q["papel"]=="titulo"}
    for q in ativas(t):
        rect = tuple(q["rect"])
        x, y, w, h = rect
        if q["papel"] != "janela" or w < 75 or h < 30:
            continue
        if rect[:3] in titulos or (x,y+1,w) in titulos:
            nome = q["janelas"][0].split(":")[0]
            faixas.setdefault(rect, Faixa(rect, 0, h, 0, nome))
    # O XML de seleção inclui margem transparente à direita e acima do painel.
    for q in ativas(t):
        if q["papel"]=="titulo" and "SelectCharacterWnd:1" in q["janelas"]:
            x,y,w,_ = q["rect"]
            rect = x,y,w,434
            faixas[rect] = Faixa(rect,0,434,0,"SelectCharacterWnd")
    # Não criar uma nova borda através de uma janela que já tem título próprio.
    for rect, f in list(faixas.items()):
        x,y,w,h = rect
        if f.nome=="Bank" or f.nome.startswith("Option_") and rect[:3] not in titulos:
            del faixas[rect]
        elif rect[:3] in titulos and any(
            u==x and abs(y-v)<=1 and abs(w-l)<8 and w>l
            for u,v,l,_ in faixas if (u,v,l)!=(x,y,w)
        ):
            del faixas[rect]
    return faixas


@lru_cache(10000)
def fase(t: str, rect: Rect) -> tuple[int,int,int]:
    """Determina a origem comum de fundo, painéis e título."""
    x,y,w,h = rect
    faixas = molduras(t)
    if rect in faixas:
        f = faixas[rect]
        return 0,f.y,f.repetir
    for (u,v,l,a), f in faixas.items():
        if u<=x and v<=y and x+w<=u+l and y+h<=v+a:
            return x-u, f.y+y-v, f.repetir
    return x,y,0

