"""Modelos de placa (em cima ou embaixo) e de alvo do Estúdio."""
from __future__ import annotations

from pathlib import Path
import re
import zipfile

import pytest

from gf_ui_editor import cover_studio, hud_layout, multi_resolution, project as project_module
from gf_ui_editor import reference_download, theme_engine, theme_painter, theme_recipe, theme_scene, ui_health
from gf_ui_editor.painter import modelos
from gf_ui_editor.painter.modelos import base, montagem

FIELD = {"top": "topModel", "bottom": "bottomModel", "target": "targetModel"}
WINDOW = {"top": "BasicChar", "bottom": "BasicChar", "target": "Target"}


def _recipe(where: str, model: str) -> dict:
    hud = {FIELD[where]: model, "place": "bottom" if where == "bottom" else "top"}
    return theme_recipe.validate({"schema": 2, "hud": hud})


def _official(window: str) -> str:
    with zipfile.ZipFile(cover_studio._VIOLET_ZIP_PATH) as bundle:
        name = next(n for n in bundle.namelist() if n.lower().endswith(f"/{window}.xml".lower()) or n.lower() == f"{window}.xml".lower())
        return bundle.read(name).decode("latin-1")


def _controls(text: str) -> dict:
    return {c.window_id: (tuple(c.rect), c.states, c.texture, c.visible) for c in ui_health._controls(text)}


@pytest.mark.parametrize("where, model", sorted(base.REGISTROS))
def test_every_model_fits_the_window_and_can_be_undone(where: str, model: str) -> None:
    text = _official(WINDOW[where])
    recipe = _recipe(where, model)
    placed = hud_layout.place(text, WINDOW[where], recipe)
    controls = _controls(placed)
    built = montagem.montar(where, model, recipe)
    texture = montagem.arquivo(where, model)
    assert set(_controls(text)) <= set(controls)
    assert placed.count("<BaseWndProperty ") - 1 == int(re.search(r'Child_Cnt="(\d+)"', placed)[1])
    for control, item in built.controles.items():
        if "crop" not in item:
            continue
        assert controls[control][1][0] == item["crop"] and controls[control][2] == texture
        x, y, w, h = item["crop"]
        steps = (0, item["offset"][1]) if "offset" in item else (0,)
        for step in steps:  # a barra vazia e a cheia
            assert built.textura.crop((x, y + step, x + w, y + step + h)).getchannel("A").getbbox()
        if "offset" in item:
            assert re.search(rf'WindowID="{control}".*?<SOffset-0 x="0" y="{h + 1}"', placed, re.DOTALL)
    body = built.modelo
    if "cargas" in body.barras:
        assert body.barras["cargas"].vazia.width % 5 == 0
    # O meio da foto, que o jogo desenha atrás da arte, fica livre.
    if where == "bottom":
        art, (px, py) = body.moldura, (base.FOTO[0] - body.moldura_em[0], base.FOTO[1] - body.moldura_em[1])
    elif where == "top":
        art, (px, py) = body.corpo, base.FOTO[:2]
    else:
        art, (px, py) = body.corpo, (base.FOTO_ALVO[0] - body.corpo_em[0], base.FOTO_ALVO[1] - body.corpo_em[1])
    middle = (base.FOTO_ALVO if where == "target" else base.FOTO)[2] // 2
    box = (px + middle - 13, py + middle - 13, px + middle + 13, py + middle + 13)
    assert art.crop(box).getchannel("A").getextrema() == (0, 0)
    # Aplicar de novo não acumula; voltar ao Padrão devolve o desenho da Violet.
    assert _controls(hud_layout.place(placed, WINDOW[where], recipe)) == controls
    plain = theme_recipe.validate({"schema": 2})
    assert _controls(hud_layout.place(placed, WINDOW[where], plain)) == _controls(text)


def test_default_recipe_keeps_the_violet_windows() -> None:
    plain = theme_recipe.validate({"schema": 2})
    assert hud_layout.textures(plain) == {}
    for window in hud_layout.WINDOWS:
        assert hud_layout.place(_official(window), window, plain) == _official(window)
    odd = theme_recipe.validate({"schema": 2, "hud": {"place": "bottom", "bottomModel": "../x", "topModel": "duelo"}})
    assert odd["hud"]["bottomModel"] == "faixa" and odd["hud"]["topModel"] == "padrao"


def test_project_created_with_the_plate_below_fits_every_screen(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(reference_download, "BUNDLED", Path(reference_download.__file__).with_name("assets"))
    assert reference_download.seed(None) is True
    files = theme_engine._filter_modern_files(theme_engine.modern_base_dir())
    v2 = _recipe("bottom", "duelo")
    simple = theme_recipe.to_simple(v2, {"base": "modern", "mode": "dark", "xml_font_sync": True})
    recipe = theme_engine.derive_theme_from_simple(simple)
    project, _result = theme_engine.create_project_from_theme(
        "Embaixo", None, recipe, simple, files, recipe_v2=v2, base_key="modern", projects_root=tmp_path / "projects",
    )
    texture = project.ui_dir / montagem.arquivo("bottom", "duelo")
    assert texture.is_file()
    layout = multi_resolution.project_layout(project)
    built = montagem.montar("bottom", "duelo", v2)
    for width, height in ((1366, 768), (1920, 1080), (2560, 1080), (2560, 1440)):
        controls = _controls(layout[f"{width}x{height}/BasicChar.xml"].decode("latin-1"))
        x, y, w, h = controls["4"][0]
        assert abs(x + w / 2 - width / 2) <= 1 and y + h == height - hud_layout.BELOW
        hp = built.modelo.barras["hp"]
        assert controls["5100"][0][:2] == (x + hp.x, y + hp.y)
        assert controls["3"][0][:2] == built.modelo.moldura_em
        # O clique no personagem vale na foto e na placa, em qualquer tela.
        left, top = built.modelo.moldura_em
        assert controls["2"][0] == (left, top, x + w - left, y + h - top) and not controls["2"][3]
        u, v, cw, ch = controls["2"][1][0]
        assert built.textura.crop((u - 1, v - 1, u + cw + 1, v + ch + 1)).getchannel("A").getextrema() == (0, 0)

    # De volta para cima, no mesmo projeto.
    v2["hud"]["place"] = "top"
    theme_painter.apply_painter_to_project(project, recipe, v2, simple=simple, create_version_backup=False)
    assert not hud_layout.has_model((project.ui_dir / "BasicChar.xml").read_text(encoding="latin-1"))
    assert not texture.exists()


def test_scene_and_thumbnails_show_the_models() -> None:
    top = theme_scene.build({"schema": 2})
    low = theme_scene.build(_recipe("bottom", "duelo"))
    spots = [s for s in low["spots"] if s["module"] == "hud" and s["window"] == "BasicChar"]
    assert len(spots) == 2 and max(s["y"] for s in spots) > 500
    assert top["image"] != low["image"]
    models = theme_scene.hud_models({"schema": 2})
    assert [m["id"] for m in models["bottom"]] == [m["id"] for m in modelos.lista("bottom")]
    assert models["top"][0]["id"] == models["target"][0]["id"] == modelos.PADRAO
    assert all(m["image"].startswith("data:image/png") for items in models.values() for m in items)
