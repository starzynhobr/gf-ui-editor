"""Pintor portátil do Estúdio de Temas, contrato 2."""
from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache
import json
from PIL import Image

from .imagens import fundos
from .motor import pintar, render
from .receita import MAPA, JANELAS, normalizar, font_colors, dados

__all__ = ["capabilities", "render", "preview", "font_colors", "xml_adjustments", "atlas", "pieces", "image_windows"]


def capabilities() -> list[str]:
    """Módulos com efeito implementado. Ornament fica em corners."""
    return ["window","title","buttons","topButtons","slots","text","pattern","corners","hud","images"]


@lru_cache(24)
def _atlas(chave: str, nome: str) -> Image.Image:
    """Reaproveita as texturas de prévias recentes."""
    return pintar(nome,json.loads(chave))


def _montar(chave: str, nome: str, linhas: int = 0) -> Image.Image:
    """Compõe controles visíveis e repete apenas a faixa central das bolsas."""
    itens = JANELAS[nome]
    base = next((c[3][1] for c in itens if c[0]=="1001" and c[1]),0)
    partes = []
    # Exemplos de progresso para controles cujo NorUV é transparente.
    niveis = {"BasicChar":{"5100":.76,"5110":.54,"9010":.63},
              "Menu":{"6000":.62,"6001":.34}}.get(nome,{})
    for cid,t,uv,(x,y,w,h) in itens:
        # Há controles pln_* em x=980000. Descartar posições fora da área
        # de montagem em vez de alocar uma imagem com centenas de megapixels.
        if not t or abs(x)>2048 or abs(y)>2048:
            continue
        # A grade de estrelas começa com UV provisório (0,0). O jogo troca
        # a origem em tempo de execução. Na prévia usamos a estrela inicial.
        if nome=="OptimizeRecommendedEvents" and t=="uiobj12.dds" and uv==[0,0,17,17]:
            uv = [1549,441,17,17]
        elif uv[:2]==[0,0] and max(uv[2:])<=48 and t in ("main.dds","uiobj02.dds","uiobj12.dds","uiobj14.dds","uiobj08.dds"):
            continue
        u,v,l,a = uv
        z = _atlas(chave,t).crop((u,v,u+l,v+a))
        if cid in niveis:
            cheia = next(q for q in MAPA[t] if q.get("nivel")=="cheia"
                         and nome+":"+cid in q["janelas"])
            i,j,larg,alt = cheia["rect"]
            z.alpha_composite(_atlas(chave,t).crop((i,j,i+round(larg*niveis[cid]),j+alt)))
        if nome=="Diary_QuestLog" and cid=="1000":
            # Faixa de seleção provisória em (0,0). Recortar pelo cabeçalho
            # após o redimensionamento, sem furar a UV compartilhada.
            from PIL import ImageChops
            z = z.resize((w,h),Image.Resampling.NEAREST)
            topo = _atlas(chave,"uiobj02.dds").crop((0,0,w,h))
            z.putalpha(ImageChops.multiply(z.getchannel("A"),topo.getchannel("A")))
        if not z.getbbox():
            continue
        if z.size != (w,h):
            z = z.resize((w,h),Image.Resampling.NEAREST)
        if linhas and y>=base+34:
            y += 34*linhas
        vezes = linhas+1 if cid=="1001" else 1
        for i in range(vezes):
            partes.append((x,y+i*34,z))
    if not partes:
        return Image.new("RGBA",(1,1))
    x0 = min(0,min(x for x,_,_ in partes))
    y0 = min(0,min(y for _,y,_ in partes))
    w = max(x+im.width for x,_,im in partes)-x0
    h = max(y+im.height for _,y,im in partes)-y0
    out = Image.new("RGBA",(w,h))
    for x,y,im in partes:
        out.alpha_composite(im,(x-x0,y-y0))
    return out


def preview(recipe: object, windows: Iterable[str]) -> dict[str, Image.Image]:
    """Monta as janelas por nome ou nome.xml, sem tocar no disco de saída."""
    if isinstance(windows,str):
        windows = [windows]
    chave = json.dumps(normalizar(recipe),sort_keys=True)
    nomes = {n.lower():n for n in JANELAS}
    saida = {}
    for item in windows:
        nome = nomes.get(str(item).lower().removesuffix(".xml"))
        if nome:
            saida[item] = _montar(chave,nome)
    return saida


def xml_adjustments() -> list[dict]:
    """Recortes que o XML do projeto precisa trocar: um pixel não serve a dois papéis."""
    return dados("ajustes.json")


def atlas(recipe: object, texture: str) -> Image.Image | None:
    """Uma textura pintada, sem gravar; None quando ela não é do pintor."""
    nome = texture.lower()
    if nome not in MAPA:
        return None
    r = normalizar(recipe)
    if r.get("images"):
        # Mexer na imagem de uma janela não repinta as texturas das outras.
        r["images"] = {j:c for j,c in r["images"].items() if j in fundos(nome)}
    return _atlas(json.dumps(r,sort_keys=True),nome)


def image_windows() -> dict[str, tuple[int, int]]:
    """Janelas que aceitam imagem de fundo, com o tamanho de cada uma."""
    return {j:r[2:] for t in MAPA for j,r in fundos(t).items()}


def pieces(texture: str) -> tuple[dict, ...]:
    """Peças que valem numa textura, com papel e retângulo."""
    from .segmentos import ativas
    return ativas(texture.lower()) if texture.lower() in MAPA else ()
