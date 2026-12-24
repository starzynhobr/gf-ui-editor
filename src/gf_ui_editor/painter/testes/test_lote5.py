"""Regressões das texturas usadas pelo cliente e legibilidade."""
from pathlib import Path
import json
from unittest import TestCase
import numpy as np
from pintor import capabilities, font_colors, preview
from pintor.receita import MAPA, MORTAS, normalizar
from pintor.motor import pintar, fonte
from pintor.superficies import rgb, Paleta
from pintor.contraste import contraste


class Lote5(TestCase):
    """Confere a saída real, inclusive onde o XML só fornece deslocamentos."""

    def test_mortas(self):
        self.assertEqual(len(MORTAS),35)
        self.assertFalse(any(n.lower().startswith("pln") for n in MORTAS))
        for ps in MAPA.values():
            for q in ps:
                self.assertTrue(q["janelas"])
                self.assertFalse({j.split(":")[0] for j in q["janelas"]} & MORTAS,q["id"])
        self.assertTrue(any(j.lower().startswith("pln") for ps in MAPA.values()
                            for q in ps for j in q["janelas"]))

    def test_contraste(self):
        self.assertEqual(font_colors({"text":{"color":"#123456"}},"#ffffff")["color"],"#123456")
        receitas = Path(__file__).resolve().parents[2]/"receitas"
        exemplos = [normalizar({}),normalizar({"buttons":{"color":"#c9406f"},
                    "text":{"color":"#4a1229"}})]
        exemplos.extend(normalizar(json.loads(f.read_text(encoding="utf8"))) for f in receitas.glob("*.json"))
        for r in exemplos:
            botao = pintar("uiobj-botaolargo.dds",r)
            for i,estado in enumerate(("normal","foco","apertado","desativado")):
                texto = rgb(font_colors(r,"botao",estado)["color"])
                for y in range(2,17):
                    self.assertGreaterEqual(contraste(texto,botao.getpixel((56,19*i+y))),4.5)
            titulo = pintar("uiobj15.dds",r)
            for y in range(532,548):
                self.assertGreaterEqual(contraste(rgb(font_colors(r)["titleColor"]),titulo.getpixel((838,y))),4.5)
            for papel in ("janela","painel","campo","slot","aba","lista_selecao"):
                cor = rgb(font_colors(r,papel)["color"])
                for fundo in Paleta(r).tintas(dict(papel=papel,estado="normal",estilo="padrao"))[:2]:
                    self.assertGreaterEqual(contraste(cor,fundo),4.5)

    def test_hud(self):
        self.assertIn("hud",capabilities())
        r = normalizar({"hud":{"hp":"#ff0033","mp":"#438aff","exp":"#ffcc55"}})
        a = pintar("main.dds",r)
        for tipo,x,y,u,v in [("hp",408,161,137,284),("mp",408,167,137,296),
                              ("exp",0,69,18,8),("exp",0,74,17,14)]:
            cheia = a.getpixel((x+20,y+2))
            vazia = a.getpixel((u+20,v+2))
            self.assertEqual(cheia,(*rgb(r["hud"][tipo]),255))
            self.assertLess(sum(vazia[:3]),sum(cheia[:3])*.3)
            self.assertEqual(vazia[3],255)
        self.assertEqual(normalizar({"hud":{"mp":"errado"}}),normalizar({}))

    def test_fora(self):
        t = "login02.dds"
        original = np.asarray(fonte(t))
        final = np.asarray(pintar(t,normalizar({})))
        fora = np.ones(original.shape[:2],bool)
        for q in MAPA[t]:
            x,y,w,h = q["rect"]
            fora[y:y+h,x:x+w] = False
        r,g,b,a = original.transpose(2,0,1)
        roxo = fora & (b>r)&(r>g)&(a>0)
        self.assertTrue(roxo.any())
        np.testing.assert_array_equal(final[fora,3],original[fora,3])
        self.assertFalse(np.all(final[roxo]==original[roxo],axis=1).any())

    def test_icone_e_canto(self):
        for t,x,y,w,h in [("main.dds",796,0,23,30),("uiobj01.dds",1404,693,32,32),
                          ("uiobj-charsheet.dds",572,431,20,20),("main.dds",871,124,10,10)]:
            s = np.s_[y:y+h,x:x+w]
            src = np.asarray(fonte(t))[s]
            out = np.asarray(pintar(t,normalizar({})))[s]
            r,g,b,a = src.transpose(2,0,1)
            desenho = (r>=b)|(g>r)
            np.testing.assert_array_equal(src[desenho],out[desenho])
            np.testing.assert_array_equal(a,out[:,:,3])
            self.assertTrue(np.any(src!=out))
        z = preview({"corners":{"shape":"notch","size":14}},"Diary_QuestLog")["Diary_QuestLog"]
        self.assertEqual(z.getpixel((0,0))[3],0)

