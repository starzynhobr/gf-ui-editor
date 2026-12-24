"""Imagem de quem usa no fundo de uma janela, por baixo de slots, botões, campos e contornos."""
from __future__ import annotations

import base64
from functools import lru_cache
import io

from PIL import Image, ImageChops

from .receita import CONTINUACOES
from .segmentos import ativas

TITULO = 23
# Nos painéis menores ficam números e listas: a imagem entra mais fraca para o texto se ler.
PAINEL_COM_TEXTO = .4


@lru_cache(None)
def fundos(t: str) -> dict[str, tuple[int, int, int, int]]:
    """Janelas com fundo inteiro e próprio nesta textura: só elas podem receber imagem."""
    saida = {}
    for q in ativas(t):
        x,y,w,h = q["rect"]
        if q["papel"]=="janela" and w>=230 and h>=230:
            for j in q["janelas"]:
                saida.setdefault(j.split(":")[0],(x,y,w,h))
    return saida


@lru_cache(12)
def _abrir(dados: str) -> Image.Image | None:
    """None quando o arquivo está corrompido: a UI sai sem a imagem, em vez de não sair."""
    try:
        return Image.open(io.BytesIO(base64.b64decode(dados.partition(",")[2]))).convert("RGB")
    except (OSError,ValueError,Image.DecompressionBombError):
        return None


def _enquadrar(im: Image.Image, size: tuple[int,int], cfg: dict) -> Image.Image:
    """Cobre a área sem deformar; zoom aproxima e x/y escolhem a parte que aparece."""
    w,h = size
    escala = max(w/im.width,h/im.height)*cfg["zoom"]/100
    lw,lh = w/escala,h/escala
    u,v = (im.width-lw)*cfg["x"]/100,(im.height-lh)*cfg["y"]/100
    return im.resize(size,Image.LANCZOS,box=(u,v,u+lw,v+lh))


def _vinheta(size: tuple[int,int], forca: int) -> Image.Image:
    """Peso 255 no meio, caindo até as bordas."""
    if not forca:
        return Image.new("L",size,255)
    borda = Image.radial_gradient("L").resize(size,Image.BILINEAR)
    return borda.point(lambda v: 255-round(max(0,v-70)/185*255*forca/100))


def _tapar(peso: Image.Image, ax: int, ay: int, formas: list) -> None:
    """Zera o peso onde há slot, botão, campo ou ícone."""
    aw,ah = peso.size
    for (px,py,qx,qy),forma in formas:
        if px<ax+aw and qx>ax and py<ay+ah and qy>ay:
            peso.paste(0,(px-ax,py-ay,qx-ax,qy-ay),forma)


def aplicar(im: Image.Image, t: str, imagens: dict, formas: list) -> None:
    """Mistura as imagens no fundo. `formas` traz (caixa, máscara) do que fica por cima delas."""
    for janela,cfg in imagens.items():
        rect = fundos(t).get(janela)
        foto = _abrir(cfg["image"]) if rect else None
        if foto is None:
            continue
        x,y,w,h = rect
        paineis = [q["rect"] for q in ativas(t) if q["papel"]=="painel" and x<=q["rect"][0] and y<=q["rect"][1]
                   and q["rect"][0]+q["rect"][2]<=x+w and q["rect"][1]+q["rect"][3]<=y+h and min(q["rect"][2:])>8]
        maior = max(paineis,key=lambda r:r[2]*r[3],default=None)
        so_painel = cfg["area"]=="panel" and maior is not None
        ax,ay,aw,ah = maior if so_painel else (x,y+TITULO,w,h-TITULO)
        cena = _enquadrar(foto,(aw,ah),cfg)
        luz = _vinheta((aw,ah),cfg["veil"]).point(lambda v: round(v*cfg["opacity"]/100))
        forca = Image.new("L",(aw,ah),255)
        if not so_painel:
            for r in sorted(paineis,key=lambda r:-r[2]*r[3]):
                a,b = r[0]-ax,r[1]-ay
                forca.paste(255 if r==maior else round(255*PAINEL_COM_TEXTO),(a,b,a+r[2],b+r[3]))
        forca = ImageChops.multiply(forca,luz)
        peso = forca.copy()
        for px,py,pw,ph in paineis:
            # O contorno de cada painel continua inteiro.
            a,b = px-ax,py-ay
            for linha in ((a,b,a+pw,b+1),(a,b+ph-1,a+pw,b+ph),(a,b,a+1,b+ph),(a+pw-1,b,a+pw,b+ph)):
                peso.paste(0,linha)
        _tapar(peso,ax,ay,formas)
        im.paste(cena,(ax,ay),peso)
        for dona,(jx,jy),(u,v,l,m) in CONTINUACOES.get(t,()):
            if dona==janela:
                # Mesmo pedaço da cena, no painel que o jogo põe por cima do fundo.
                a,b = x+jx-ax,y+jy-ay
                parte = forca.crop((a,b,a+l,b+m))
                _tapar(parte,u,v,formas)
                im.paste(cena.crop((a,b,a+l,b+m)),(u,v),parte)
