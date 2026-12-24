"""Cores, preenchimentos, estados e símbolos das peças."""
from __future__ import annotations

from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw

from .contraste import ajustar
from .receita import Piece, Recipe

RGB = tuple[int, int, int]
Size = tuple[int, int]
PRETO = (0, 0, 0)
BRANCO = (255, 255, 255)


@lru_cache(256)
def rgb(s: str) -> RGB:
    """Converte #rrggbb em três canais."""
    return tuple(bytes.fromhex(s[1:]))


def mix(a: RGB, b: RGB, peso: float) -> RGB:
    """Interpola duas cores."""
    return tuple(round(u + (v-u)*peso) for u, v in zip(a, b))


def luz(c: RGB) -> float:
    """Brilho perceptual em escala de 0 a 255."""
    return c[0]*.213 + c[1]*.715 + c[2]*.072


@lru_cache(512)
def coluna(h: int, a: RGB, b: RGB) -> Image.Image:
    """Calcula uma única amostra de cada linha do degradê."""
    return Image.fromarray(np.linspace(a, b, h).round().astype('uint8')[:, None, :])


def faixa(size: Size, a: RGB, b: RGB) -> Image.Image:
    """Expande a coluna sem interpolar entre linhas."""
    if a == b:
        return Image.new("RGB", size, a)
    return coluna(size[1], a, b).resize(size, Image.Resampling.NEAREST)


def estado(c: RGB, e: str) -> RGB:
    """Distingue o relevo de cada estado."""
    if e == "foco":
        return mix(c, BRANCO if luz(c) < 215 else PRETO, .24)
    if e == "apertado":
        return mix(c, PRETO if luz(c) > 32 else BRANCO, .34)
    if e == "desativado":
        return mix(c, (108, 115, 123) if abs(luz(c)-115) > 12 else (65, 70, 76), .76)
    return c


class Paleta:
    """Resolve o contrato em tintas reutilizáveis por papel."""

    def __init__(self, recipe: Recipe):
        self.r = recipe
        w = recipe["window"]
        self.fundo = rgb(w["color"])
        self.base = rgb(w["color2"]) if w["fill"] == "gradient" else self.fundo
        self.painel = rgb(w["panel"])
        self.borda = rgb(w["border"])
        self.esp = w["borderWidth"]
        self.texto = rgb(recipe["text"]["color"])
        self.realce = rgb(recipe["title"]["lineColor"])
        self.divisoria = mix(self.painel, self.borda, .68)
        if abs(luz(self.divisoria)-luz(self.painel)) < 24:
            self.divisoria = mix(self.painel, BRANCO if luz(self.painel)<128 else PRETO, .21)
        self.botao = rgb(recipe["buttons"]["color"])
        self.slot = rgb(recipe["slots"]["color"])
        if luz(self.painel) < 128 and luz(self.slot) >= luz(self.painel):
            self.slot = mix(self.painel, PRETO, .29)
        self.slot_borda = rgb(recipe["slots"]["border"])

    def faixa_titulo(self) -> tuple[RGB,RGB]:
        """Calcula os extremos sob o título."""
        t = self.r["title"]
        if t["style"] == "line":
            return self.fundo,self.fundo
        return ajustar(rgb(t["top"]),rgb(t["bottom"]))

    def titulo(self, q: Piece, size: Size, ancora: list | None = None) -> Image.Image:
        """Aplica a mesma curva a títulos inteiros, fatias e remendos."""
        t = self.r["title"]
        w, h = size
        if t["style"] == "plate" and q["estilo"] in ("secao","cabecalho_tabela"):
            # A placa é do nome da janela; cabeçalhos internos usam uma faixa discreta.
            a = mix(self.painel, rgb(t["bottom"]), .4)
            im = faixa(size, a, a)
            if t["line"]:
                ImageDraw.Draw(im).line((0, h-1, w-1, h-1), self.divisoria)
            return im
        altura = 23 if q["estilo"] == "remendo" else h
        a,b = self.faixa_titulo()
        im = faixa((w, altura), a, b)
        ini, fim = 0, w-1
        if t["style"] == "plate" and w >= 64:
            recuo = min(16,w//12)
            lado, x = ancora or ["center", w//2]
            if lado == "center":
                # Placa em volta do nome, que nem sempre fica no meio da janela.
                meia = min(round(.32*w), x-4, w-4-x)
                l, r = x-meia, x+meia
                pontos = [(l,0),(r,0),(r-recuo,altura-1),(l+recuo,altura-1)]
            elif lado == "left":
                # O nome começa na ponta: a placa sai da lateral e só o fim é inclinado.
                l, r = 0, round(.56*w)
                pontos = [(l,0),(r,0),(r-recuo,altura-1),(l,altura-1)]
            else:
                l, r = round(.44*w), w-1
                pontos = [(l,0),(r,0),(r,altura-1),(l+recuo,altura-1)]
            forma = Image.new("L",size=(w,altura))
            ImageDraw.Draw(forma).polygon(pontos,255)
            fundo = Image.new("RGB",(w,altura),self.fundo)
            fundo.paste(im,(0,0),forma)
            im = fundo
            ini,fim = l+round(.08*w),r-round(.08*w)
        if t["line"]:
            ImageDraw.Draw(im).line((ini, altura-1, fim, altura-1), self.realce)
        return im.crop((0, 0, w, h)) if h != altura else im

    def fatia(self, orig: Image.Image) -> Image.Image:
        """Moldura montada em 9 pedaços (Mapa, Buscador): cada pixel pelo seu papel no desenho original."""
        w,h = orig.size
        im = Image.new("RGB",(w,h),self.fundo)
        a,b = self.faixa_titulo()
        # Só os pedaços de cima, com o nome da janela, têm a faixa de título.
        topo = faixa((1,23),a,b) if h >= 27 and orig.getpixel((w//2,h//2))[:3] != (55,7,111) else None
        corpo = {(83,36,134),(78,28,125),(64,0,94)}
        for y in range(h):
            for x in range(w):
                cor = orig.getpixel((x,y))[:3]
                if cor in ((0,0,0),(255,255,255)):
                    novo = self.borda if cor == (0,0,0) else self.divisoria
                elif cor in corpo:
                    novo = self.fundo
                elif topo and y < 23 and self.r["title"]["style"] != "line":
                    novo = topo.getpixel((0,y))
                else:
                    novo = self.painel
                im.putpixel((x,y),novo)
        return im

    def tintas(self, q: Piece) -> tuple[RGB, RGB, RGB]:
        """Escolhe miolo superior, inferior e contorno sem consultar a Violet."""
        k, e = q["papel"], q["estado"]
        a = b = self.painel
        edge = self.divisoria
        if k == "barra" and q.get("nivel"):
            cor = rgb(self.r["hud"][q["estilo"]])
            if q["nivel"]=="vazia":
                cor = mix(cor,PRETO,.76)
            return cor,cor,mix(cor,PRETO,.45)
        if k == "janela":
            a, b, edge = self.fundo, self.base, self.borda
        elif k in ("botao", "aba"):
            tipo = self.r["buttons"]["fill"]
            c = estado(self.botao, e)
            if tipo == "gradient":
                a, b = mix(c, BRANCO, .16), mix(c, PRETO, .23)
            elif tipo == "outline":
                a = b = mix(self.painel, c, .26)
            else:
                a = b = c
            a,b = ajustar(a,b)
            edge = mix(c, self.realce if tipo == "outline" else BRANCO, .55 if tipo=="outline" else .18)
        elif k == "slot":
            a = b = self.slot
            edge = self.slot_borda
        elif k in ("campo", "caixa_marcar"):
            a = b = mix(self.painel, PRETO, .32)
            edge = self.slot_borda
        elif k == "linha":
            a = b = self.divisoria
        elif k == "borda":
            a = b = edge = estado(self.slot_borda, e)
        elif k=="rolagem":
            a = b = self.realce if q["estilo"]=="polegar" else mix(self.painel,PRETO,.44)
        elif k in ("barra", "lista_selecao"):
            a = b = mix(self.painel, self.botao, .72)
            if k == "lista_selecao":
                a = b = mix(self.painel, self.realce, .48)
            elif k == "barra" and q["estilo"] != "cabecalho_tabela":
                a, b = mix(self.botao, self.realce, .46), self.botao
            a, b = estado(a, e), estado(b, e)
        elif k in ("seta", "enfeite"):
            a = b = estado(self.realce, e)
        elif k == "painel" and q["estilo"] == "margem":
            a = b = self.painel
        elif k == "painel" and q["estilo"] == "cabecalho_tabela":
            a = b = self.botao
        if k=="janela":
            a,b = ajustar(a,b)
        return a, b, edge

    def silhueta(self, size: Size) -> Image.Image:
        """Desenha uma cabeça e ombros sem copiar o fundo da foto."""
        w, h = size
        im = faixa(size, self.painel, self.slot)
        d = ImageDraw.Draw(im)
        tinta = mix(self.painel, (151, 156, 164), .48)
        d.ellipse((w*.29, h*.17, w*.71, h*.59), tinta)
        d.ellipse((w*.10, h*.64, w*.90, h*1.29), tinta)
        return im

    def duvida(self, im: Image.Image) -> Image.Image:
        """Transfere só a tinta violeta pela luminosidade, preservando sinais."""
        a = np.array(im)
        r, g, b = a.astype(np.int16).transpose(2, 0, 1)
        roxo = (b > g) & (4*b >= 3*r) & (r >= g-5)
        if roxo.any():
            valores = a[roxo] @ np.array([.213, .715, .072])
            lut = np.linspace(self.slot, mix(self.texto, self.painel, .24), 256)
            a[roxo] = lut[valores.round().astype(int)].round().astype('uint8')
        return Image.fromarray(a)


@lru_cache(256)
def forma_botao(size: Size, tipo: str) -> Image.Image:
    """Máscara de botão, controle de topo ou slot."""
    w, h = size
    im = Image.new("L", size, 255)
    if tipo == "square" or min(size) < 3:
        return im
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, w-1, h-1), 0)
    if tipo in ("circle", "round"):
        d.ellipse((0, 0, w-1, h-1), 255)
    elif tipo in ("pill", "soft"):
        d.rounded_rectangle((0, 0, w-1, h-1), min(w,h)//2 if tipo=="pill" else min(7,w//4,h//4), 255)
    elif tipo in ("diamond", "crystal"):
        v = 0 if tipo=="diamond" else h//4
        d.polygon([(w//2,0),(w-1,h//2-v),(w-1,h//2+v),(w//2,h-1),(0,h//2+v),(0,h//2-v)],255)
    else:
        n = min(7 if tipo=="point" else 5, w//3, h//2)
        j = h//2 if tipo=="point" else n
        d.polygon([(n,0),(w-1-n,0),(w-1,j),(w-1,max(j,h-1-j)),(w-1-n,h-1),(n,h-1),(0,max(j,h-1-j)),(0,j)],255)
        if tipo=="notch":
            d.rectangle((0,0,w-1,h-1),255)
            for x in (0,w-1):
                for y in (0,h-1):
                    d.ellipse((x-n,y-n,x+n,y+n),0)
    return im


def topo(q: Piece, size: Size, pal: Paleta) -> tuple[Image.Image, Image.Image]:
    """Redesenha X e interrogação em coordenadas proporcionais."""
    cfg = pal.r["topButtons"]
    fechar = q["papel"] == "botao_fechar"
    c = estado((224, 67, 58) if fechar and cfg["redClose"] else rgb(cfg["color"]), q["estado"])
    simbolo = cfg["shape"] == "symbol"
    tinta = c if simbolo else (PRETO if luz(c)>145 else BRANCO)
    w,h = size
    icon = Image.new("L", size)
    d = ImageDraw.Draw(icon)
    if fechar:
        p = max(1, min(size)//(6 if simbolo else 4))
        for a,b in [(p,h-1-p),(h-1-p,p)]:
            d.line((p,a,w-1-p,b),255,max(1,min(size)//6))
    else:
        d.arc((w*.31,h*.19,w*.69,h*.53),180,465,255,max(1,w//8))
        d.line((w//2,h*.49,w//2,h*.61),255,max(1,w//8))
        d.rectangle((w//2-1,h*.73,w//2,h*.8),255)
    im = Image.new("RGB",size,c)
    im.paste(tinta,(0,0,w,h),icon)
    return im, icon if simbolo else forma_botao(size,cfg["shape"])

