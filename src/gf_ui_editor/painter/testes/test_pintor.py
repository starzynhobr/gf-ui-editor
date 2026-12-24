"""Testes de integração. Rode python -B -m unittest discover -s pintor/testes."""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import numpy as np
from PIL import Image

from pintor import capabilities, render, preview, font_colors, _montar
from pintor.receita import MAPA, JANELAS, normalizar
from pintor.motor import pintar, fonte
from pintor.layout import fase
from pintor.trama import aplicar
from pintor.testes.verifica import verificar, ler_dds
import json


class Pintor(TestCase):
    """Confere APIs, arquivos reais, encaixe de tramas e silhuetas."""

    def setUp(self) -> None:
        self.tmp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)

    def test_padrao_e_bytes(self) -> None:
        """Receitas vazias, tipos inválidos e repetições são determinísticos."""
        bad = {"window":{"color":"#ab","borderWidth":5},"pattern":{"strength":False},
               "corners":{"shape":[],"size":2},"buttons":None,"slots":{"shape":"round"},
               "topButtons":5,"text":{"color":{}}, "title":{"line":0}}
        for invalid in [None, [], "x", 1, {"schema":1,"title":{"style":"plate"}},bad]:
            self.assertEqual(normalizar(invalid),normalizar({}))
        def hashes(recipe: object) -> dict:
            return {t:sha256(p.read_bytes()).digest() for t,p in render(recipe,self.out).items()}
        anterior = hashes({})
        self.assertEqual(len(anterior),51)
        self.assertEqual(anterior,hashes({}))
        self.assertEqual(anterior,hashes(bad))
        self.assertEqual(verificar({},self.out),[])

    def test_verificador(self) -> None:
        """Detecta danos em alfa, cor e estados inclusive quando o arquivo abre."""
        paths = render({}, self.out)
        t = "uiobj-botaolargo.dds"
        raw = bytearray(paths[t].read_bytes())
        raw[128+4*(18*112)+3] = 1
        raw[128+4*112*19:128+4*112*37] = raw[128:128+4*112*18]
        paths[t].write_bytes(raw)
        falhas = " ".join(verificar({},self.out))
        for termo in ("alfa", "perfil", "igual ao normal"):
            self.assertIn(termo,falhas)

    def test_anel_e_fixos(self) -> None:
        """Confronta os recortes especiais com a fonte independente do pintor."""
        paths = render({},self.out,["UIOBJ06.DDS","uiobj12.dds"])
        self.assertEqual(len(paths),2)
        for t,x,y,w,h in [("uiobj06.dds",595,258,32,32),("uiobj12.dds",1549,441,145,17)]:
            a = ler_dds(paths[t])
            self.assertTrue(np.array_equal(a[y:y+h,x:x+w],np.asarray(fonte(t))[y:y+h,x:x+w]))
        self.assertEqual(tuple(a[226,1603]),(11,12,15,255))

    def test_preview(self) -> None:
        """A prévia não exporta arquivos e atende às 327 janelas."""
        with patch.object(Image.Image,"save",side_effect=AssertionError), patch.object(Path,"write_bytes",side_effect=AssertionError):
            self.assertEqual(len(preview({},JANELAS)),327)
        self.assertEqual(preview({},["Inventory.xml"])["Inventory.xml"].size,(418,164))
        self.assertEqual(font_colors({"text":{"color":"#123456"}}),{"color":"#ffffff","titleColor":"#ffb27a"})
        self.assertNotIn("windows",capabilities())

    def test_perfis(self) -> None:
        """Títulos equivalentes coincidem e o interior do botão mantém o perfil."""
        r = normalizar({"pattern":{"kind":"none"},"corners":{"shape":"square"}})
        a = np.asarray(pintar("uiobj02.dds",r))
        for x,y in [(0,0),(1074,422),(537,0)]:
            np.testing.assert_array_equal(a[y+2:y+22,x+80,:3],a[2:22,80,:3])
        b = np.asarray(pintar("uiobj-botaolargo.dds",r))
        c = np.asarray(pintar("main.dds",r))
        np.testing.assert_array_equal(b[2:16,56,:3],c[81:95,568,:3])
        for offset in (19,38,57):
            self.assertFalse(np.array_equal(b[:18],b[offset:offset+18]))

    def test_trama(self) -> None:
        """As faixas amostradas devem equivaler a uma única trama sem cortes."""
        for nome in ("Inventory","ElfInventory"):
            faixas = [(t,tuple(uv)) for cid,t,uv,_ in JANELAS[nome] if cid in ("1000","1001","1002")]
            for kind in ("grid","lines","diamond","carbon","dots","planks"):
                r = normalizar({"pattern":{"kind":kind,"strength":100,"size":13}})
                partes = [faixas[0]]+[faixas[1]]*4+[faixas[2]]
                h = sum(rect[3] for _,rect in partes)
                completa = Image.new("RGB",(faixas[0][1][2],h))
                aplicar(completa,r,(0,0,34))
                linhas = []
                for t,rect in partes:
                    im = Image.new("RGB",rect[2:])
                    aplicar(im,r,fase(t,rect))
                    linhas.append(np.asarray(im))
                np.testing.assert_array_equal(np.vstack(linhas),np.asarray(completa))
            montada = _montar(json.dumps(normalizar({})),nome,3)
            arr = np.asarray(montada)
            inicio = faixas[0][1][3]
            for i in (1,2,3):
                np.testing.assert_array_equal(arr[inicio:inicio+34],arr[inicio+34*i:inicio+34*(i+1)])
            for x in range(6,arr.shape[1]-30,34):
                self.assertEqual(tuple(arr[inicio+14,x+14,:3]),(11,12,15))

    def test_cantos(self) -> None:
        """Todas as formas e posições cortam a moldura e fecham a junção."""
        for shape in ("square","round","step","cut","notch","chamfer"):
            for where,ativos in {"top":[1,1,0,0],"bottom":[0,0,1,1],"diagonal":[1,0,1,0],"all":[1]*4}.items():
                r = normalizar({"corners":{"shape":shape,"where":where,"size":22}})
                a = np.asarray(pintar("uiobj-charsheet.dds",r))[:347,375:654,3]
                for (x,y),c in zip([(0,0),(-1,0),(-1,-1),(0,-1)],ativos):
                    self.assertEqual(a[y,x]==0,bool(c and shape!="square"),(shape,where,x,y))
                self.assertTrue(a[24:29,0].all())

    def test_simbolos(self) -> None:
        """Sinais coloridos persistem em dúvidas e o retrato ganha silhueta."""
        r = normalizar({})
        orig = np.asarray(fonte("main.dds"))
        a = np.asarray(pintar("main.dds",r))
        s = np.s_[204:222,734:798]
        red = (orig[s][:,:,0]==255)&(orig[s][:,:,1]==0)
        self.assertTrue(red.any())
        np.testing.assert_array_equal(a[s][red],orig[s][red])
        b = np.asarray(pintar("login02.dds",r))
        self.assertFalse(np.array_equal(b[80,264,:3],b[80,228,:3]))
        self.assertTrue(np.array_equal(b[80,264,:3],b[209,264,:3]))


