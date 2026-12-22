"""Base da família Violet/Black no corretor e a verificação da UI."""
from __future__ import annotations

from pathlib import Path
import zlib

import numpy as np
import pytest

from gf_ui_editor import family_base, game_updates, project as project_module, theme_engine, ui_health
from gf_ui_editor.project import Project

BUTTON, IMAGE, TEXT = "262144", "268435456", "33554432"


def _control(window_id: int, kind: str, left: int, top: int, uv: tuple[int, int, int, int], texture: str = "main.dds") -> str:
    return (
        f'<Style ParentNode="1" CtrlType="{kind}" />\n'
        f'<BaseWndProperty WindowID="{window_id}" WindowLeft="{left}" WindowTop="{top}" WindowHeight="20" WindowWidth="10" Visible="1">\n'
        f'<BackGroundMap BGmap="{texture}"><NorUV NorUVLeft="{uv[0]}" NorUVTop="{uv[1]}" NorUVWidth="{uv[2]}" NorUVHeight="{uv[3]}" />'
        "</BackGroundMap></BaseWndProperty>\n"
    )


def _window(controls: list[str]) -> bytes:
    return (
        '<?xml version="1.0" ?>\n<Root_Node UI_File_Name="T.xml">\n<Style CtrlType="1" />\n'
        '<BaseWndProperty WindowID="1" WindowLeft="0" WindowTop="0" WindowHeight="300" WindowWidth="200">\n'
        f'<Container_Node Child_Cnt="{len(controls)}">\n{"".join(controls)}</Container_Node>\n</BaseWndProperty>\n</Root_Node>\n'
    ).encode("big5")


def _dds(path: Path, pixels: np.ndarray) -> None:
    theme_engine.write_dds_bgra(
        path, theme_engine.make_bgra32_dds_header(pixels.shape[1], pixels.shape[0]), pixels, compress_large=False
    )


SHARED = [_control(100 + i, BUTTON, i, 5, (i, 0, 20, 10)) for i in range(70)]
NEW_BUTTON = _control(500, BUTTON, 40, 60, (0, 20, 20, 10))
NEW_IMAGE = _control(501, IMAGE, 0, 0, (0, 40, 20, 10))


@pytest.fixture
def game(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    game = tmp_path / "game"
    (game / "UI").mkdir(parents=True)
    # A Padrão recorta outras áreas da textura e põe o controle novo em outro lugar.
    official = _window(
        [_control(100 + i, BUTTON, i, 5, (i, 90, 20, 10)) for i in range(70)] + [_control(500, BUTTON, 40, 380, (60, 90, 20, 10))]
    )
    (game / "UI" / "T.xml").write_bytes(official)
    (game / "GameDataFileList.txt").write_text(f"UI\\T.xml|{len(official)}|{zlib.crc32(official):08X}|1|0|\n", encoding="latin-1")
    game_updates.snapshot_official_ui(game)
    return game


def _apply(game: Path, name: str, controls: list[str]) -> None:
    (game / "UI" / "T.xml").write_bytes(_window(controls))
    (game / "Launcher.ini").write_text(f"[Config]\r\nUIAplicada={name}\r\nUI={name}\r\n", encoding="latin-1")


def _ui(tmp_path: Path, controls: list[str], name: str = "ui") -> Path:
    folder = tmp_path / name
    folder.mkdir()
    (folder / "T.xml").write_bytes(_window(controls))
    return folder


def _project(game: Path, folder: Path) -> Project:
    return Project.create("Teste", folder, game, projects_root=project_module.PROJECTS_ROOT, include_assets=True)


def test_capture_only_keeps_the_launcher_uis(game: Path) -> None:
    _apply(game, "custom:minha", SHARED)
    assert family_base.capture(game) == "" and family_base.base_folder() is None
    _apply(game, "black", [*SHARED, NEW_BUTTON])
    (game / "UI" / "sobra.xml").write_bytes(b"<x/>")
    assert family_base.capture(game) == "black"
    folder = family_base.base_folder()
    assert folder is not None and folder.name == "black" and [path.name for path in folder.glob("*.xml")] == ["T.xml"]
    # escolhida mas ainda não aplicada: a pasta UI tem outra coisa
    (game / "Launcher.ini").write_text("[Config]\r\nUIAplicada=black\r\nUI=violet\r\n", encoding="latin-1")
    assert family_base.capture(game) == ""


def test_family_is_detected_by_texture_rects_and_new_controls_come_from_it(game: Path, tmp_path: Path) -> None:
    _apply(game, "violet", [*SHARED, NEW_BUTTON, NEW_IMAGE])
    family_base.capture(game)
    ui = _ui(tmp_path, SHARED)
    family = family_base.detect(game, ui)
    assert family.name == "violet" and family.match == 1.0

    assert game_updates.scan(game, ui)[0]["t.xml"].new_ids == []  # sem a base, o corretor não tinha como saber
    diff = game_updates.scan(game, ui, None, family.folder)[0]["t.xml"]
    assert diff.new_ids == ["500"] and diff.other_ids == ["501"]  # imagem de fundo cobriria a arte da UI

    official = game_updates.official_text_for(game, "T.xml")
    text, inserted = game_updates.insert_with_family(
        (ui / "T.xml").read_text("big5"), official, game_updates.reference_text(family.folder, "T.xml"), {"500"}, relative="T.xml"
    )
    assert inserted == ["500"] and 'WindowTop="60"' in text and 'WindowTop="380"' not in text


def test_standard_layout_is_not_taken_for_the_family(game: Path, tmp_path: Path) -> None:
    _apply(game, "violet", [*SHARED, NEW_BUTTON])
    family_base.capture(game)
    ui = _ui(tmp_path, [_control(100 + i, BUTTON, i, 5, (i, 90, 20, 10)) for i in range(70)])
    family = family_base.detect(game, ui)
    assert family.name == "official" and family.folder is None


def test_check_finds_and_fixes_known_defects(game: Path, tmp_path: Path) -> None:
    good = [*SHARED, NEW_BUTTON, _control(502, BUTTON, 80, 60, (0, 20, 20, 10)), _control(503, TEXT, 90, 80, (0, 20, 20, 10))]
    _apply(game, "violet", good)
    family_base.capture(game)
    ui = _ui(tmp_path, [
        *SHARED,
        _control(500, BUTTON, 40, 380, (0, 20, 20, 10)),  # solto, fora da janela
        _control(502, BUTTON, 80, 60, (0, 500, 20, 10)),  # recorte fora da textura
        _control(503, BUTTON, 95, 85, (0, 20, 20, 10)),  # deveria ser texto
    ])
    pixels = np.full((100, 100, 4), 200, np.uint8)
    pixels[5, :] = (*ui_health.GUIDE, 255)
    _dds(ui / "main.dds", pixels)
    project = _project(game, ui)

    report = ui_health.check(project)
    found = {(issue.kind, tuple(issue.ids)): issue for issue in report.issues}
    assert set(found) == {
        ("outside_window", ("500",)), ("outside_texture", ("502",)), ("wrong_type", ("503",)), ("guide_lines", ()),
    }
    assert all(issue.fixable for issue in report.issues)

    assert set(ui_health.fix(project, report.issues)) == {"T.xml", "main.dds"}
    assert ui_health.check(project).issues == []
    text = project.resolve("T.xml").read_text("big5")
    assert 'WindowID="503" WindowLeft="95" WindowTop="85"' in text  # tipo trocado sem mudar de lugar
    assert not ui_health._guides(ui_health._pixels(project.resolve("main.dds"))).any()


def test_shift_between_measures_a_one_pixel_offset() -> None:
    reference = np.zeros((120, 160, 4), np.uint8)
    reference[..., 3] = 255
    for top, left in ((20, 20), (50, 70), (80, 30)):
        reference[top:top + 15, left:left + 40, :3] = 220
    assert ui_health.shift_between(np.roll(reference, 1, axis=0), reference) == (0, 1)
    assert ui_health.shift_between(reference, reference) == (0, 0)


def test_undecodable_text_of_the_base_does_not_block_saving() -> None:
    base = _window([_control(500, BUTTON, 40, 60, (0, 20, 20, 10)).replace("CtrlType", 'Description="Cr\ufffdditos" CtrlType')
                    .replace("\ufffd", "@@")]).replace(b"@@", b"\xe9 ").decode("big5", "replace")
    assert "\ufffd" in base
    text, inserted = game_updates.insert_controls(_window([]).decode("big5"), base)
    assert inserted == ["500"] and text.encode("big5")


def test_incomplete_official_copy_says_nothing_about_the_family(game: Path, tmp_path: Path, monkeypatch) -> None:
    ui = _ui(tmp_path, [_control(100 + i, BUTTON, i, 5, (i, 90, 20, 10)) for i in range(70)])
    assert family_base.detect(game, ui).name == "official"
    monkeypatch.setattr(game_updates, "reference_ready", lambda _game: False)
    assert family_base.detect(game, ui).name == "unknown"
    # com a base guardada, a família continua sendo reconhecida
    _apply(game, "violet", SHARED)
    family_base.capture(game)
    assert family_base.detect(game, _ui(tmp_path, SHARED, "ui2")).name == "violet"
