"""Recorte conjunto do corpo e da faixa de título."""
from __future__ import annotations
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw
from .layout import Faixa
from .receita import JANELAS
from .superficies import Paleta, rgb

ONDE = {"all": (1,1,1,1), "top": (1,1,0,0), "bottom": (0,0,1,1), "diagonal": (1,0,1,0)}


@lru_cache(256)
def canto(shape: str, n: int, b: int) -> tuple[np.ndarray,np.ndarray]:
    """Retorna interior e traço contínuo de um canto superior esquerdo."""
    y,x = np.mgrid[:n+b+1,:n+b+1]

    def dentro(d: int) -> np.ndarray:
        lado = (x>=d)&(y>=d)
        if shape == "chamfer":
            return lado & (x+y>=n+round(1.414*d))
        if shape == "cut":
            return lado & ((x>=n+d)|(y>=n+d))
        if shape == "step":
            return lado & ((x>=n+d)|(y>=n+d)|((x>=n//2+d)&(y>=n//2+d)))
        if shape == "notch":
            return lado & ((x+.5)**2+(y+.5)**2 >= (n+d)**2)
        if shape == "round":
            return lado & (np.maximum(n-x-.5,0)**2+np.maximum(n-y-.5,0)**2 <= max(0,n-d)**2)
        return lado
    return dentro(0), dentro(b)


def recortar(im: Image.Image, alpha: Image.Image, f: Faixa, pal: Paleta) -> None:
    """Fecha laterais nas emendas e só corta os extremos da janela."""
    x,y,w,h = f.rect
    if w<16 or h<1 or x+w>im.width or y+h>im.height:
        return
    cfg = pal.r["corners"]
    b = min(pal.esp, max(1,h//2))
    d = ImageDraw.Draw(im)
    for u in (x,x+w-b):
        d.rectangle((u,y,u+b-1,y+h-1),pal.borda)
    if f.topo:
        d.rectangle((x,y,x+w-1,y+b-1),pal.borda)
    if f.fim:
        d.rectangle((x,y+h-b,x+w-1,y+h-1),pal.borda)
    if not (f.topo or f.fim) or h<8:
        return
    # Desfaz o segundo chanfro da Violet onde o título encontra o corpo.
    if f.topo and h>=30:
        for u in (x,x+w-6):
            bloco = np.array(alpha.crop((u,y+17,u+6,y+29)))
            lado = u+6 if u==x else u-1
            viz = np.array(alpha.crop((lado,y+17,lado+1,y+29)))
            bloco = np.maximum(bloco,viz)
            alpha.paste(Image.fromarray(bloco),(u,y+17))
    n = min(cfg["size"], w//2-b-1, (h//2 if f.topo and f.fim else h)-b-1)
    if n < 1:
        return
    # Restaura até o chanfro anterior, inclusive quando o novo canto é reto.
    ext = min(max(7,n)+b+1,w//2,h//2 if f.topo and f.fim else h)
    for i,ativo in enumerate(ONDE[cfg["where"]]):
        direita, baixo = i in (1,2), i>=2
        if (baixo and not f.fim) or (not baixo and not f.topo):
            continue
        u,v = x+(w-ext if direita else 0), y+(h-ext if baixo else 0)
        box = u,v,u+ext,v+ext
        a = np.array(alpha.crop(box))
        color = np.array(im.crop(box))
        sl = np.s_[::(-1 if baixo else 1),::(-1 if direita else 1)]
        av,cv = a[sl],color[sl]
        forma, interno = canto(cfg["shape"] if ativo else "square", n, b)
        m = min(ext,len(forma))
        # Só repõe o alfa vizinho na zona que continha o chanfro antigo.
        p = min(ext,7)
        av[:p,:p] = np.maximum(av[:p,:p], av[:p,-1:])
        av[:m,:m][~forma[:m,:m]] = 0
        cv[:m,:m][forma[:m,:m]&~interno[:m,:m]] = pal.borda
        alpha.paste(Image.fromarray(a),box)
        im.paste(Image.fromarray(color),box)


def ornamentar(im: Image.Image, f: Faixa, pal: Paleta) -> None:
    """Prende o detalhe à diagonal da borda e evita controles próximos."""
    cfg = pal.r["corners"]
    kind = cfg["ornament"]
    x,y,w,h = f.rect
    if kind=="none" or w<120 or h<16:
        return
    b = min(pal.esp,max(1,h//2))
    n = min(cfg["size"],w//2-b-1,(h//2 if f.topo and f.fim else h)-b-1)
    if n<5:
        return
    forma,miolo = canto(cfg["shape"],n,b)
    diagonal = np.flatnonzero(np.diag(forma))
    if not len(diagonal):
        return
    # O núcleo toca o contorno e todo o desenho fica dentro da máscara.
    p = int(diagonal[0])+1
    if p+3>=min(h,w):
        return
    tinta = rgb(cfg["ornamentColor"])
    for i,ativo in enumerate(ONDE[cfg["where"]]):
        baixo,direita = i>=2,i in (1,2)
        if not ativo or (baixo and not f.fim) or (not baixo and not f.topo):
            continue
        u,v = (w-1-p if direita else p),(h-1-p if baixo else p)
        if direita and not baixo:
            continue
        def ocupado() -> bool:
            for _,t,_,(a,c,l,k) in JANELAS.get(f.nome,()):
                if l>=w-2 and k>=23:
                    continue
                if not t and not l:
                    a,l = a-48,96
                if a<u+5 and a+l>u-5 and c<v+f.y+5 and c+max(k,12)>v+f.y-5:
                    return True
            return False
        if ocupado():
            continue
        mask = Image.new("L",(9,9))
        d=ImageDraw.Draw(mask)
        if kind=="rivet":
            d.ellipse((2,2,6,6),255)
        elif kind=="crystal":
            d.polygon([(4,1),(7,4),(4,7),(1,4)],255)
        elif kind=="leaf":
            d.polygon([(1,1),(6,3),(7,7),(3,6)],255)
        else:
            d.line([(2,8),(2,2),(8,2)],255,2)
        for j in range(9):
            for k in range(9):
                a,c=p+j-4,p+k-4
                if min(a,c)<0 or not mask.getpixel((j,k)):
                    continue
                if not forma[min(c,len(forma)-1),min(a,len(forma)-1)]:
                    continue
                im.putpixel((x+(w-1-a if direita else a),y+(h-1-c if baixo else c)),tinta)

