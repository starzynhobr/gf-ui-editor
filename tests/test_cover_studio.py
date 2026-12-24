"""Testes do backend da capa automática (`cover_studio.py`) e da ponte `catalog_cover_studio`."""

from __future__ import annotations

import base64
import inspect
import io
from pathlib import Path
import zipfile

import numpy as np
from PIL import Image
import pytest

from gf_ui_editor import cover_studio, project as project_module, theme_engine
from gf_ui_editor.web_shell import WebApi


def _write_dds(path: Path, width: int, height: int, rgba: tuple[int, int, int, int]) -> None:
    pixels = np.zeros((height, width, 4), dtype=np.uint8)
    pixels[:, :] = rgba
    header = theme_engine.make_bgra32_dds_header(width, height)
    bgra = pixels[:, :, [2, 1, 0, 3]].tobytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + bgra)


def _window_xml(width: int, height: int, texture: str = "testbg.dds", extra_controls: str = "") -> bytes:
    """Gera um XML mínimo cp950 (atenção: no XML, WindowHeight é largura e WindowWidth é altura)."""
    xml = (
        '<?xml version="1.0" encoding="big5"?>\n'
        "<Root>\n"
        '  <Style CtrlType="1" />\n'
        f'  <BaseWndProperty WindowID="1" WindowLeft="0" WindowTop="0" WindowHeight="{width}" WindowWidth="{height}" Visible="1">\n'
        f'    <BGmap BGmap="{texture}" />\n'
        f'    <NorUV NorUVLeft="0" NorUVTop="0" NorUVWidth="{min(width, 64)}" NorUVHeight="{min(height, 64)}" />\n'
        "    <Container_Node>\n"
        f"{extra_controls}"
        "    </Container_Node>\n"
        "  </BaseWndProperty>\n"
        "</Root>\n"
    )
    return xml.encode("cp950")


def _slot_control(window_id: str, x: int, y: int) -> str:
    return (
        '      <Style CtrlType="536870912" />\n'
        f'      <BaseWndProperty WindowID="{window_id}" WindowLeft="{x}" WindowTop="{y}" WindowHeight="36" WindowWidth="36" Visible="1">\n'
        "      </BaseWndProperty>\n"
    )


def _make_project(tmp_path: Path, *, name: str = "Minha UI", game_dir: Path | None = None, windows: dict[str, tuple[int, int, str]] | None = None) -> project_module.Project:
    source = tmp_path / f"src_{name.replace(' ', '_')}"
    source.mkdir(parents=True, exist_ok=True)
    _write_dds(source / "testbg.dds", 64, 64, (40, 60, 120, 255))
    for win_name, (w, h, extra) in (windows or {}).items():
        (source / f"{win_name}.xml").write_bytes(_window_xml(w, h, "testbg.dds", extra))
    projects_root = tmp_path / "projects"
    projects_root.mkdir(parents=True, exist_ok=True)
    return project_module.Project.create(name, source, game_dir=game_dir, projects_root=projects_root)


def _decode_data_url(url: str) -> Image.Image:
    assert url.startswith("data:image/png;base64,")
    raw = base64.b64decode(url.split(",", 1)[1])
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def _assert_no_overlap_and_in_bounds(scene: dict) -> None:
    scene_w, scene_h = scene["size"]
    visible = [el for el in scene["elements"] if el["visible"]]
    for el in scene["elements"]:
        assert 0 <= el["x"] and 0 <= el["y"], f"{el['id']} fora à esquerda/topo: {el}"
        assert el["x"] + el["w"] <= scene_w, f"{el['id']} passa da largura: {el}"
        assert el["y"] + el["h"] <= scene_h, f"{el['id']} passa da altura: {el}"
        assert el["w"] > 0 and el["h"] > 0
    for idx, a in enumerate(visible):
        for b in visible[idx + 1 :]:
            overlaps = (
                a["x"] < b["x"] + b["w"]
                and a["x"] + a["w"] > b["x"]
                and a["y"] < b["y"] + b["h"]
                and a["y"] + a["h"] > b["y"]
            )
            assert not overlaps, f"Sobreposição entre {a['id']} e {b['id']}: {a} vs {b}"


def test_missing_windows_and_broken_xml_do_not_crash(tmp_path):
    proj = _make_project(
        tmp_path,
        name="UI Parcial",
        windows={
            "SelfEquipment": (320, 280, ""),
            "Inventory": (300, 140, ""),
        },
    )
    # XML corrompido para uma janela não deve derrubar as outras.
    (proj.ui_dir / "Menu.xml").write_bytes(b"\x00\xff<<<broken")

    scene = cover_studio.build(proj, "UI Parcial")
    assert scene["size"] == [1700, 1020]
    assert scene["background"].startswith("data:image/")
    ids = [el["id"] for el in scene["elements"]]
    assert ids == ["SelfEquipment", "Inventory", "logo"]
    _assert_no_overlap_and_in_bounds(scene)


def test_layout_no_overlap_and_in_bounds_with_varied_large_windows(tmp_path):
    # Janelas com tamanhos muito diferentes e bem maiores que o padrão da UI Violet.
    windows = {
        "BasicChar": (760, 180, ""),
        "Target": (920, 120, ""),
        "SelectCharacterWnd": (320, 560, ""),
        "SelfEquipment": (460, 420, ""),
        "OptimizeRecommendedEvents": (640, 460, ""),
        "ElfLotteryList": (480, 380, ""),
        "ItemMallHot": (880, 420, ""),
        "Inventory": (460, 220, ""),
        "ElfInventory": (340, 220, ""),
        "Menu": (840, 110, ""),
    }
    # BasicChar e Target usam filtro only_ids com o controle "2".
    proj = _make_project(tmp_path, name="UI Gigante", windows={})
    for win_name, (w, h, _extra) in windows.items():
        if win_name in ("BasicChar", "Target"):
            ctrl2 = (
                '      <Style CtrlType="1" />\n'
                f'      <BaseWndProperty WindowID="2" WindowLeft="0" WindowTop="0" WindowHeight="{w}" WindowWidth="{h}" Visible="1">\n'
                '        <BGmap BGmap="testbg.dds" />\n'
                '        <NorUV NorUVLeft="0" NorUVTop="0" NorUVWidth="64" NorUVHeight="64" />\n'
                "      </BaseWndProperty>\n"
            )
            (proj.ui_dir / f"{win_name}.xml").write_bytes(_window_xml(w, h, "testbg.dds", ctrl2))
        else:
            (proj.ui_dir / f"{win_name}.xml").write_bytes(_window_xml(w, h, "testbg.dds"))

    scene = cover_studio.build(proj, "UI Gigante")
    ids = [el["id"] for el in scene["elements"]]
    assert ids == list(cover_studio.ELEMENT_ORDER)
    _assert_no_overlap_and_in_bounds(scene)
    assert sum(1 for el in scene["elements"] if el["visible"]) >= 6


def test_no_personal_names_in_module_or_output(tmp_path):
    source_code = inspect.getsource(cover_studio)
    forbidden = ("Starzynho", "MightMetroid", "StarieTTe")
    for token in forbidden:
        assert token.lower() not in source_code.lower()

    proj = _make_project(tmp_path, name="UI Neutra", windows={"Inventory": (300, 140, "")})
    scene = cover_studio.build(proj, "UI Neutra")
    text_dump = str(scene)
    for token in forbidden:
        assert token.lower() not in text_dump.lower()


def test_slots_empty_without_game_and_filled_with_game_icons(tmp_path):
    slot_xml = _slot_control("5001", 20, 20)
    proj_no_game = _make_project(
        tmp_path / "a",
        name="Sem Jogo",
        game_dir=None,
        windows={"SelfEquipment": (200, 160, slot_xml), "Inventory": (200, 120, _slot_control("5001", 20, 20))},
    )
    scene_no_game = cover_studio.build(proj_no_game, "Sem Jogo")
    equip_no_game = _decode_data_url(next(el["image"] for el in scene_no_game["elements"] if el["id"] == "SelfEquipment"))

    # Cria uma pasta do jogo falsa com o primeiro ícone da lista em vermelho vivo.
    game_dir = tmp_path / "game"
    first_icon = cover_studio.SAMPLE_ICON_NAMES[0]
    _write_dds(game_dir / "UI" / "itemicon" / f"{first_icon}.dds", 32, 32, (255, 20, 20, 255))

    proj_with_game = _make_project(
        tmp_path / "b",
        name="Com Jogo",
        game_dir=game_dir,
        windows={"SelfEquipment": (200, 160, slot_xml), "Inventory": (200, 120, _slot_control("5001", 20, 20))},
    )
    scene_with_game = cover_studio.build(proj_with_game, "Com Jogo")
    equip_with_game = _decode_data_url(next(el["image"] for el in scene_with_game["elements"] if el["id"] == "SelfEquipment"))
    inv_with_game = _decode_data_url(next(el["image"] for el in scene_with_game["elements"] if el["id"] == "Inventory"))

    # Sem jogo, o pixel central do slot tem a cor do fundo (40, 60, 120); com jogo, tem o vermelho do ícone.
    assert equip_no_game.getpixel((38, 38))[:3] == (40, 60, 120)
    assert equip_with_game.getpixel((38, 38))[:3] == (255, 20, 20)
    # Mochilas ficam sempre vazias mesmo com pasta do jogo.
    assert inv_with_game.getpixel((38, 38))[:3] == (40, 60, 120)


def test_logo_falls_back_to_name_when_title_matches_violet_base(tmp_path):
    violet_zip = cover_studio._VIOLET_ZIP_PATH
    with zipfile.ZipFile(violet_zip, "r") as zf:
        violet_title = zf.read("title.dds")

    proj_same = _make_project(tmp_path / "same", name="Minha UI Teste", windows={"Inventory": (200, 120, "")})
    (proj_same.ui_dir / "title.dds").write_bytes(violet_title)

    proj_none = _make_project(tmp_path / "none", name="Minha UI Teste", windows={"Inventory": (200, 120, "")})

    proj_custom = _make_project(tmp_path / "custom", name="Minha UI Teste", windows={"Inventory": (200, 120, "")})
    _write_dds(proj_custom.ui_dir / "title.dds", 256, 256, (250, 210, 40, 255))

    logo_same = next(el for el in cover_studio.build(proj_same, "Minha UI Teste")["elements"] if el["id"] == "logo")
    logo_none = next(el for el in cover_studio.build(proj_none, "Minha UI Teste")["elements"] if el["id"] == "logo")
    logo_custom = next(el for el in cover_studio.build(proj_custom, "Minha UI Teste")["elements"] if el["id"] == "logo")

    # Igual à base Violet => gera o mesmo letreiro desenhado por texto que um projeto sem title.dds.
    assert logo_same["image"] == logo_none["image"]
    # Diferente da base Violet => usa a textura customizada do projeto.
    assert logo_custom["image"] != logo_same["image"]


def test_web_api_catalog_cover_studio_bridge(tmp_path, monkeypatch):
    projects_root = tmp_path / "projects"
    projects_root.mkdir()
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", projects_root)

    source = tmp_path / "src"
    source.mkdir()
    _write_dds(source / "testbg.dds", 64, 64, (50, 80, 110, 255))
    (source / "Inventory.xml").write_bytes(_window_xml(240, 120))
    proj = project_module.Project.create("Bridge UI", source, game_dir=None, projects_root=projects_root)

    api = WebApi("pt_BR", False, default_ui_directory=None, xml=None)
    assert api.catalog_cover_studio() == {"error": "no_project"}
    assert api.catalog_cover_studio(str(tmp_path / "nao_existe")) == {"error": "project_not_found"}

    res = api.catalog_cover_studio(str(proj.root))
    assert res["size"] == [1700, 1020]
    assert [el["id"] for el in res["elements"]] == ["Inventory", "logo"]


def test_crop_starting_outside_the_texture_keeps_the_visible_part(tmp_path):
    """O fundo do Menu e da seleção de personagem usa um recorte com topo negativo."""
    proj = _make_project(tmp_path, windows={"SelectCharacterWnd": (40, 60, "")})
    path = proj.ui_dir / "SelectCharacterWnd.xml"
    path.write_bytes(path.read_bytes().replace(b'NorUVTop="0"', b'NorUVTop="-9"'))

    scene = cover_studio.build(proj, "UI")

    element = next(el for el in scene["elements"] if el["id"] == "SelectCharacterWnd")
    assert element["w"] == 40
    assert element["h"] == 51  # as 9 linhas acima da textura ficam transparentes


def test_background_lives_in_a_packaged_folder():
    """O instalador só leva `assets/backgrounds`; fora dela a capa sairia com fundo liso."""
    assert cover_studio._BACKGROUND_PATH.is_file()
    assert cover_studio._BACKGROUND_PATH.parent.name == "backgrounds"
