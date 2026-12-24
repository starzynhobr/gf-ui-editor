"""Verificação dos DDS. Executar com python -m pintor.testes.verifica receita pasta."""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np
from ..motor import arte, fonte, pintar, ordem
from ..receita import MAPA, normalizar
from ..segmentos import ativas, opacidade
from ..layout import molduras


def ler_dds(path: Path) -> np.ndarray:
    """Decodifica BGRA32 sem reusar o gravador do pintor."""
    blob = path.read_bytes()
    if blob[:4]!=b"DDS " or len(blob)<128:
        raise ValueError(f"DDS inválido em {path}")
    h,w = np.frombuffer(blob,dtype="<u4",offset=12,count=2).tolist()
    return np.frombuffer(blob,dtype=np.uint8,offset=128).reshape(h,w,4)[:,:,[2,1,0,3]]


def limites(t: str, size: tuple[int,int], n: int) -> tuple[np.ndarray,np.ndarray]:
    """Separa áreas protegidas e alterações possíveis de alfa."""
    alpha = np.zeros(size,bool)
    papel = np.zeros(size,np.uint8)
    for q in sorted(ativas(t), key=ordem):
        x,y,w,h = q["rect"]
        papel[y:y+h,x:x+w] = 2 if arte(q) else 1
        if q["papel"] in ("slot","botao","botao_fechar","botao_ajuda"):
            alpha[y:y+h,x:x+w] = True
    for f in molduras(t).values():
        x,y,w,h = f.rect
        k = min(max(7,n),w//2,h)
        for u in (x,x+w-k):
            if f.topo:
                alpha[y:y+k,u:u+k] = True
            if f.fim:
                alpha[y+h-k:y+h,u:u+k] = True
        if f.topo and h>=30:
            for u in (x,x+w-6):
                alpha[y+17:y+29,u:u+6]=True
    return alpha,papel


def verificar(recipe: object, pasta: Path) -> list[str]:
    """Confere forma, arte fixa, RGB residual, perfis e estados gravados."""
    r = normalizar(recipe)
    erros = []
    for t,ps in MAPA.items():
        raw = np.asarray(fonte(t))
        a = ler_dds(pasta/t)
        if raw.shape != a.shape:
            erros.append(t+" dimensões")
            continue
        pode, papel = limites(t,raw.shape[:2],r["corners"]["size"])
        original = fonte(t).getchannel("A")
        opacidade(t,original)
        delta = (a[:,:,3]!=np.asarray(original)) & ~pode
        ps = ativas(t)
        if delta.any():
            erros.append(f"{t} alfa fora das formas em {delta.sum()} px")
        igual = np.all(raw==a,axis=2)
        red,green,blue,alpha = raw.transpose(2,0,1)
        violet = (blue>red)&(red>green)&(alpha>0)
        fora = (~igual)&(papel==0)&~violet
        if fora.any():
            erros.append(f"{t} fora do mapa em {fora.sum()} px")
        sobra = violet & np.all(raw[:,:,:3]==a[:,:,:3],axis=2) & (papel!=2)
        if sobra.any():
            erros.append(f"{t} RGB violeta em {sobra.sum()} px")
        # O perfil completo já inclui a fase da trama, cantos, linhas e camadas.
        previsto = np.asarray(pintar(t,r))
        if not np.array_equal(a,previsto):
            erros.append(t+" perfil, estado ou composição divergente da receita")
        if t=="uiobj06.dds" and not igual[258:290,595:627].all():
            erros.append("anel de missão modificado")
        if t=="uiobj-botaolargo.dds":
            for i in (19,38,57):
                if np.array_equal(a[1:17,10:102,:3],a[i+1:i+17,10:102,:3]):
                    erros.append(f"{t} estado y={i} igual ao normal")
        for q in ps:
            if q["papel"] not in ("botao","aba") or q["estado"]!="normal":
                continue
            x,y,w,h = q["rect"]
            for alt in ps:
                if alt["papel"]!=q["papel"] or alt["estado"] not in ("apertado","foco","desativado"):
                    continue
                if alt["rect"][2:]!=[w,h] or not set(alt["janelas"]).intersection(q["janelas"]):
                    continue
                u,v = alt["rect"][:2]
                if (x,y)!=(u,v) and np.array_equal(a[y:y+h,x:x+w],a[v:v+h,u:u+w]):
                    erros.append(q["id"]+" estado indistinguível de "+alt["id"])
    return erros


if __name__ == "__main__":
    recipe = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    falhas = verificar(recipe,Path(sys.argv[2]))
    print("\n".join(falhas) if falhas else "TUDO OK")
    sys.exit(bool(falhas))

