"""Composição das camadas e saída DDS BGRA sem perdas."""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path
from struct import pack
from typing import Iterable
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import imagens
from .receita import TITULOS, MAPA, DADOS, Piece, Recipe, normalizar
from .superficies import Paleta, faixa, forma_botao, topo, mix, BRANCO, rgb
from .segmentos import ativas, opacidade
from .layout import fase, molduras
from .acabamento import recortar, ornamentar
from .trama import aplicar


@lru_cache(20)
def fonte(t: str) -> Image.Image:
    """Obtém o RGBA original para alfa, arte e pixels fora dos recortes."""
    with Image.open(DADOS / "fontes" / (t[:-4]+".png")) as im:
        return im.convert("RGBA")


def arte(q: Piece) -> bool:
    """A silhueta neutra é um fundo reconstruído."""
    return q["papel"] in ("icone","moeda","foto") and q["estilo"] not in ("silhueta","incognita")


@lru_cache(512)
def aro(size: tuple[int,int], shape: str) -> Image.Image:
    """Máscara do contorno interno de um botão ou slot."""
    mask = forma_botao(size,shape)
    pad = Image.new("L",(size[0]+2,size[1]+2))
    pad.paste(mask,(1,1))
    return pad.filter(ImageFilter.MinFilter(3)).crop((1,1,size[0]+1,size[1]+1))


def controle(pal: Paleta, q: Piece, im: Image.Image, shape: str) -> Image.Image:
    """Aplica forma e relevo, com contorno sobre a própria peça."""
    a,b,edge = pal.tintas(q)
    w,h = im.size
    if q["papel"]=="slot" and min(w,h)<8:
        return im
    layer = Image.new("RGB",im.size,edge)
    layer.paste(im,(0,0),aro(im.size,shape))
    if q["papel"] in ("botao","aba") and pal.r["buttons"]["fill"]=="gradient" and h>6:
        brilho = Image.new("RGB",(w,1),mix(a,BRANCO,.26))
        layer.paste(brilho,(0,1),aro(im.size,shape).crop((0,1,w,2)))
    return layer


@lru_cache(64)
def fora(t: str) -> tuple[Image.Image,Image.Image]:
    """Indexa a luminosidade violeta só nas áreas ainda não mapeadas."""
    a = np.asarray(fonte(t))
    r,g,b,alpha = a.transpose(2,0,1)
    alvo = (b>r)&(r>g)&(alpha>0)
    for q in ativas(t):
        x,y,w,h = q["rect"]
        alvo[y:y+h,x:x+w] = False
    mask = Image.fromarray(alvo)
    return mask,fonte(t).convert("L")


def fundo_icone(z: Image.Image, q: Piece, pal: Paleta) -> Image.Image:
    """Isola a tinta do fundo da lupa, bolsas, sinais e atalhos."""
    if q["estilo"]=="tom":
        return pal.duvida(z)
    if q["estilo"] not in ("icone_ui","sinal"):
        return z
    a = np.array(z)
    r,g,b = a.astype(np.int16).transpose(2,0,1)
    mask = (b>r)&(r>g)&(b-g>=6)
    cor = pal.painel
    if q["estilo"]=="sinal":
        from .contraste import legivel
        cor = legivel(pal.realce,pal.painel)
    a[mask] = cor
    return Image.fromarray(a)


def ordem(q: Piece) -> int:
    """Fundos compartilhados atrás das grades que o cliente repete."""
    if q.get("reserva"):
        return 0
    if q["estilo"]=="faixa_estendida":
        return 4
    if q.get("grade"):
        return 2 if q["papel"]!="slot" else 3
    return 1


def pintar(t: str, receita: Recipe) -> Image.Image:
    """Compõe uma textura sem usar a cor de origem como modelo do tema."""
    orig = fonte(t)
    alpha = orig.getchannel("A")
    im = Image.new("RGB",orig.size)
    ocupado = Image.new("1",orig.size)
    pal = Paleta(receita)
    frames = molduras(t)
    # UVs provisórios cedem lugar ao controle visível.
    ps = sorted(ativas(t),key=ordem)
    proteger = []
    formas = []
    for q in ps:
        x,y,w,h = q["rect"]
        box = (x,y,x+w,y+h)
        k = q["papel"]
        size = (w,h)
        embutido = ocupado.getpixel((x+w//2,y+h//2))
        if k not in ("janela","painel"):
            forma = None
            if k in ("botao","aba","slot") and min(size)>=3:
                forma = forma_botao(size,receita["slots" if k=="slot" else "buttons"]["shape"])
            elif k in ("icone","moeda","botao_fechar","botao_ajuda","seta","vazio"):
                forma = orig.crop(box).getchannel("A")
            formas.append((box,forma))
        if q["estilo"] == "incognita":
            layer = Image.new("RGB",size,pal.slot)
            d = ImageDraw.Draw(layer)
            d.arc((9,5,22,18),180,455,pal.realce,3)
            d.line((15,17,15,21),pal.realce,3)
            d.ellipse((14,24,17,27),pal.realce)
            im.paste(layer,box)
        elif q["estilo"] == "direita":
            d = ImageDraw.Draw(im)
            d.polygon([(x+1,y+5),(x+7,y+5),(x+7,y+1),(x+13,y+7),(x+7,y+12),(x+7,y+9),(x+1,y+9)],pal.realce)
        elif q["estilo"] == "faixa_estendida":
            im.paste(pal.painel,box)
        elif arte(q):
            im.paste(fundo_icone(orig.crop(box).convert("RGB"),q,pal),box)
            alpha.paste(orig.crop(box).getchannel("A"),box)
            if q["estilo"]=="missao_completa":
                proteger.append(box)
        elif k=="duvida":
            im.paste(pal.duvida(orig.crop(box).convert("RGB")),box)
        elif q["estilo"]=="fatia":
            im.paste(pal.fatia(orig.crop(box)),box)
        elif q["estilo"]=="entre_slots":
            im.paste(mix(pal.painel,pal.slot_borda,.55),box)
        elif k=="foto":
            im.paste(pal.silhueta(size),box)
        elif k in ("botao_fechar","botao_ajuda"):
            layer, mask = topo(q,size,pal)
            im.paste(layer,box)
            alpha.paste(mask,box)
        elif k=="titulo":
            onde = TITULOS.get(t,{})
            layer = pal.titulo(q,size,onde.get(",".join(map(str,q["rect"]))))
            if receita["pattern"]["onTitle"]:
                aplicar(layer,receita,fase(t,tuple(q["rect"])))
            if q["estilo"]=="remendo" and "origem" in q:
                # Reproduz a posição da placa na faixa pai, sem criar outra placa.
                pai = next((p for p in ativas(t) if q.get("remendo") in p["janelas"]
                            and p["papel"]=="titulo" and p["rect"][2]>w),None)
                if pai:
                    total = pai["rect"][2]
                    u,v = q["origem"]
                    inteira = pal.titulo(pai,(total,pai["rect"][3]),onde.get(",".join(map(str,pai["rect"]))))
                    if receita["pattern"]["onTitle"]:
                        aplicar(inteira,receita,fase(t,tuple(pai["rect"])))
                    layer = inteira.crop((u,v,u+w,v+h))
            im.paste(layer,box)
        else:
            a,b,edge = pal.tintas(q)
            layer = faixa(size,a,b)
            f = frames.get(tuple(q["rect"]))
            if q["estilo"]=="grade_continua":
                # A faixa já foi pintada pelo fundo que continua nas próximas linhas.
                continue
            if k=="janela" or (f and f.repetir and f.nome in ("Inventory","ElfInventory","IsleStorage")):
                if f and f.total!=h:
                    # A linha que se repete precisa iniciar e terminar com o mesmo tom.
                    if f.repetir:
                        mid = mix(pal.fundo,pal.base,.55)
                        a = pal.fundo if f.topo else mid
                        b = pal.base if f.fim else mid
                        layer = faixa(size,a,b)
                        if f.topo and h>f.repetir and any(
                            u==x and v==y+h-f.repetir and l==w
                            for u,v,l,_ in frames
                        ):
                            layer.paste(faixa((w,h-f.repetir),a,b),(0,0))
                    else:
                        layer = faixa((w,f.total),pal.fundo,pal.base).crop((0,f.y,w,f.y+h))
                aplicar(layer,receita,fase(t,tuple(q["rect"])))
            if k in ("botao","aba","slot") and min(size)>=3:
                shape = receita["slots" if k=="slot" else "buttons"]["shape"]
                mask = forma_botao(size,shape)
                layer = controle(pal,q,layer,shape)
                # Recorte integrado revela o fundo, sem perfurar a janela.
                if embutido and (not q["estado"] or k=="slot"):
                    if q.get("sobre_foto"):
                        im.paste(pal.painel,box)
                    im.paste(layer,box,mask)
                else:
                    im.paste(layer,box)
                    if k!="aba" and t!="slot32.dds" and (q["id"]=="evento-slot-vazio" or orig.crop(box).getchannel("A").getbbox()):
                        alpha.paste(mask,box)
            else:
                d = ImageDraw.Draw(layer)
                if q["borda"] and not f and min(size)>2 and k not in ("janela","seta"):
                    d.rectangle((0,0,w-1,h-1),outline=edge)
                if k=="caixa_marcar" and q["estilo"]=="marcada":
                    d.line([(1,h//2),(w//3,h-3),(w-2,2)],rgb(receita["text"]["titleColor"]),2)
                im.paste(layer,box)
        ocupado.paste(1,box)
    im.paste(orig.convert("RGB"),(0,0),ocupado.point(lambda v: 0 if v else 255))
    mask,tons = fora(t)
    if mask.getbbox():
        lut = np.linspace(pal.slot,mix(pal.texto,pal.painel,.24),256).round().astype("uint8")
        color = tons.copy()
        color.putpalette(lut.tobytes())
        im.paste(color.convert("RGB"),(0,0),mask)
    if receita.get("images"):
        imagens.aplicar(im,t,receita["images"],formas)
    for f in frames.values():
        recortar(im,alpha,f,pal)
        ornamentar(im,f,pal)
    opacidade(t,alpha)
    im.putalpha(alpha)
    for box in proteger:
        im.paste(orig.crop(box),box)
    return im


def gravar(im: Image.Image, path: Path) -> None:
    """Grava um único nível BGRA32 com cabeçalho DDS clássico."""
    w,h = im.size
    header = pack("<4s31I",b"DDS ",124,0x100f,h,w,w*4,0,1,*([0]*11),
                  32,65,0,32,0xff0000,0xff00,0xff,0xff000000,4096,0,0,0,0)
    with path.open("wb") as file:
        file.write(header)
        file.write(im.tobytes("raw","BGRA"))


def render(recipe: object, out_dir: str | Path, textures: Iterable[str] | None=None) -> dict[str, Path]:
    """Exporta todos os DDS ou somente os nomes solicitados."""
    r = normalizar(recipe)
    pasta = Path(out_dir)
    pasta.mkdir(parents=True,exist_ok=True)
    if isinstance(textures,str):
        textures = [textures]
    filtro = None if textures is None else {str(t).lower() for t in textures}
    saida = {}
    for t in MAPA:
        if filtro is None or t in filtro:
            saida[t] = pasta/t
            gravar(pintar(t,r),saida[t])
    return saida



