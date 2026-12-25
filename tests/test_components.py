"""Importar componentes: modelos prontos e a peça de outro projeto."""
from __future__ import annotations

from pathlib import Path
import zipfile

import numpy as np
import pytest

from gf_ui_editor import components, cover_studio, multi_resolution, project as project_module, theme_engine, ui_health
from gf_ui_editor.project import Project
from gf_ui_editor.web_api.components import ComponentsApi


def _project(tmp_path: Path, monkeypatch, name: str, plate_y: int = 0) -> Project:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    ui = tmp_path / f"src-{name}"
    ui.mkdir()
    with zipfile.ZipFile(cover_studio._VIOLET_ZIP_PATH) as bundle:
        for member in bundle.namelist():
            short = member.rsplit("/", 1)[-1]
            if short.lower() in ("basicchar.xml", "target.xml", "selfequipment.xml", "main.dds"):
                (ui / short).write_bytes(bundle.read(member))
    game = tmp_path / "game"
    (game / "UI").mkdir(parents=True, exist_ok=True)
    if plate_y:
        # Barra grande embaixo, desenhada num canto do atlas que a Violet não usa.
        path = next(p for p in ui.iterdir() if p.name.lower() == "main.dds")
        pixels = theme_engine.read_dds_any(path)[1].copy()
        pixels[900:920, 10:410] = (60, 60, 60, 255)
        pixels[925:945, 10:410] = (240, 90, 200, 255)
        theme_engine.write_dds_bgra(path, theme_engine.make_bgra32_dds_header(pixels.shape[1], pixels.shape[0]), pixels, compress_large=False)
        xml = next(p for p in ui.iterdir() if p.name.lower() == "basicchar.xml")
        text = xml.read_bytes().decode("latin-1")
        text = components.hud_layout._edit(text, "5100", (700, plate_y), (400, 20), (10, 900, 400, 20), "main.dds", (0, 25))
        xml.write_bytes(text.encode("latin-1"))
    return Project.create(name, ui, game, projects_root=project_module.PROJECTS_ROOT)


def _controls(text: str) -> dict:
    return {control.window_id: control for control in ui_health._controls(text)}


def test_piece_from_another_project_keeps_the_shape_and_takes_the_colors(tmp_path: Path, monkeypatch) -> None:
    mine = _project(tmp_path, monkeypatch, "Minha")
    other = _project(tmp_path, monkeypatch, "Outra", plate_y=850)
    before = mine.resolve("main.dds").read_bytes()
    component = components.from_project(mine, other, "BasicChar")
    assert component.everywhere and component.screen == (1920, 1080)
    (name, sheet), = component.textures.items()
    bar = _controls(component.text)["5100"]
    assert bar.rect == (700, 850, 400, 20) and bar.texture == name
    x, y, w, h = bar.states[0]
    full = sheet[y + 25:y + 25 + h, x:x + w]
    assert (w, h) == (400, 20) and (full[..., 3] == 255).all()
    assert abs(int(full[5, 5, 0]) - 240) + abs(int(full[5, 5, 2]) - 200) > 40  # na cor de HP desta UI
    assert _controls(component.text)["2"].texture.lower() == "main.dds"  # o que a UI já tem fica como está

    as_is = components.from_project(mine, other, "BasicChar", recolor=False)
    x, y, w, h = _controls(as_is.text)["5100"].states[0]
    assert tuple(next(iter(as_is.textures.values()))[y + 30, x + 5]) == (240, 90, 200, 255)

    files, backup = components.apply(mine, component)
    assert files == [name, "BasicChar.xml"] and backup.exists()
    assert mine.resolve("main.dds").read_bytes() == before
    settings = multi_resolution.ResolutionStore(mine.root).load()
    assert settings.layout and settings.base == (1920, 1080)
    assert components.preview(mine, component).keys() == {"screen", "detail"}


def test_ready_models_fit_every_place_and_replace_an_imported_bar(tmp_path: Path, monkeypatch) -> None:
    mine = _project(tmp_path, monkeypatch, "Minha", plate_y=850)
    low = components.from_model(mine, "bottom", "duelo")
    assert low.everywhere and list(low.textures) == ["uiobj-placa-b-duelo.dds"]
    components.apply(mine, low)
    top = components.from_model(mine, "top", "padrao")
    assert not top.textures and _controls(top.text)["5100"].rect[1] < 100 and "4" not in _controls(top.text)
    target = components.from_model(mine, "target", "navio")
    assert target.window == "Target" and list(target.textures) == ["uiobj-alvo-navio.dds"]
    with pytest.raises(ValueError):
        components.from_model(mine, "bottom", "nada")


def test_api_lists_previews_and_imports(tmp_path: Path, monkeypatch) -> None:
    mine = _project(tmp_path, monkeypatch, "Minha")
    other = _project(tmp_path, monkeypatch, "Outra", plate_y=850)
    api = ComponentsApi()
    with pytest.raises(ValueError):
        api.components_list("plate")
    api._project = mine
    listing = api.components_list("plate")
    assert [group["place"] for group in listing["models"]] == ["top", "bottom"]
    assert [item["name"] for item in listing["sources"]] == ["Outra"]
    assert [group["place"] for group in api.components_list("character")["models"]] == ["character"]
    spec = {"kind": "plate", "source": str(other.root), "recolor": True}
    assert api.components_preview(spec)["detail"].startswith("data:image/png;base64,")
    result = api.components_import(spec)
    assert result["everywhere"] and not result["open_affected"] and Path(result["path"]).is_file()
    with pytest.raises(ValueError):
        api.components_preview({"kind": "plate", "source": str(tmp_path)})


def _crops_as_the_game_reads(text: str) -> list[tuple[str, int, int]]:
    """(recorte, largura pedida, largura que o jogo usa): ele soma Left + Width na ordem do XML."""
    import re

    result = []
    for tag in re.finditer(r"<(\w+UV)\b[^>]*>", text):
        left = right = width = 0
        for key, value in re.findall(rf'{tag[1]}(Left|Width)="(-?\d+)"', tag[0]):
            if key == "Left":
                left = int(value)
            else:
                width, right = int(value), left + int(value)
        result.append((tag[0], width, right - left))
    return result


def test_every_ready_model_is_cropped_the_way_the_game_reads(tmp_path: Path, monkeypatch) -> None:
    from gf_ui_editor.painter import modelos

    mine = _project(tmp_path, monkeypatch, "Minha")
    other = _project(tmp_path, monkeypatch, "Outra", plate_y=850)
    for kind, places in components.MODEL_KINDS.items():
        for place in places:
            for model in [m["id"] for m in components.models(place)]:
                text = components.from_model(mine, place, model).text
                assert [c for c in _crops_as_the_game_reads(text) if c[1] != c[2]] == [], (kind, place, model)
    # Também por cima de uma placa que veio de outra UI, sem os atributos que valem 0.
    components.apply(mine, components.from_project(mine, other, "BasicChar"))
    path = mine.resolve("BasicChar.xml")
    path.write_bytes(path.read_bytes().replace(b'NorUVLeft="0"', b""))
    for model in [m["id"] for m in modelos.lista(modelos.EMBAIXO)]:
        text = components.from_model(mine, modelos.EMBAIXO, model).text
        assert [c for c in _crops_as_the_game_reads(text) if c[1] != c[2]] == [], model


def test_character_models_fit_the_window_and_reach_every_slot(tmp_path: Path, monkeypatch) -> None:
    from gf_ui_editor.painter import personagem

    mine = _project(tmp_path, monkeypatch, "Minha")
    before = _controls(mine.resolve("SelfEquipment.xml").read_bytes().decode("latin-1"))
    for item in personagem.lista():
        component = components.from_model(mine, components.CHARACTER, item["id"])
        controls = _controls(component.text)
        assert set(before) <= set(controls)  # nenhum controle que o jogo procura some
        width, height = personagem.JANELA
        assert controls["1"].rect == (0, 0, width, height) and controls["1001"].texture == personagem.arquivo(item["id"])
        for control in personagem.posicoes():
            x, y, w, h = controls[str(control)].rect
            assert 0 <= x and 0 <= y and x + w <= width and y + h <= height, control
    files, _backup = components.apply(mine, component)
    assert files == [personagem.arquivo(item["id"]), "SelfEquipment.xml"]
    again = components.from_model(mine, components.CHARACTER, "limpa")  # por cima de si mesmo não duplica nada
    assert len(_controls(again.text)) == len(_controls(component.text))
    assert again.text.count("<BaseWndProperty") == component.text.count("<BaseWndProperty")


def test_piece_from_a_zip_equals_the_piece_from_the_project(tmp_path: Path, monkeypatch) -> None:
    mine = _project(tmp_path, monkeypatch, "Minha")
    other = _project(tmp_path, monkeypatch, "Outra", plate_y=850)
    archive = tmp_path / "Outra.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        for path in other.files():
            bundle.write(other.resolve(path.as_posix()), f"Outra/{path.as_posix()}")
        bundle.writestr("Outra/virus.exe", b"MZ")
    api = ComponentsApi()
    api._project = mine
    spec = {"kind": "plate", "zip": str(archive)}
    from_zip = api._component(mine, spec)
    assert from_zip.text == components.from_project(mine, other, "BasicChar").text
    source = api._zip_source(archive)
    assert source is api._zip_source(archive) and not list(source.root.rglob("*.exe"))
    with pytest.raises(ValueError):
        api._component(mine, {"kind": "plate", "zip": str(tmp_path / "nada.txt")})
