"""Base da família Violet/Black no corretor e a verificação da UI."""
from __future__ import annotations

from pathlib import Path
import zlib

import numpy as np
import pytest

from gf_ui_editor import family_base, game_updates, pending, repaint, project as project_module, theme_engine, ui_health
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


def test_new_control_follows_the_window_layout_even_outside_the_family(game: Path, tmp_path: Path) -> None:
    """UI com arte própria, mas com as medidas da Violet nesta janela: na oficial ela é maior."""
    base = [_control(100 + i, BUTTON, i, 40, (i, 0, 20, 10)) for i in range(70)]
    _apply(game, "violet", [*base, NEW_BUTTON])
    assert family_base.capture(game) == "violet"

    def inserted(top: int, name: str) -> tuple[int, ...]:
        own = [_control(100 + i, BUTTON, i, top, (i, 200, 20, 10)) for i in range(70)]
        project = Project.create(name, _ui(tmp_path, own, name), game, projects_root=project_module.PROJECTS_ROOT, include_assets=True)
        family = family_base.family_folder(project)
        assert family is None
        diff = game_updates.file_diff(game, project.resolve, "T.xml", project.base_bytes, family)
        diff.new_ids[:] = ["500"]
        assert family_base.insert_new_controls(project, family, [diff])[1] == 1
        text = project.resolve("T.xml").read_bytes().decode("cp950")
        return next(control.rect for control in ui_health._controls(text) if control.window_id == "500")

    assert inserted(40, "medidas-da-violet")[:2] == (40, 60)
    assert inserted(5, "medidas-da-oficial")[:2] == (40, 380)
    assert inserted(90, "medidas-proprias")[:2] == (40, 380)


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


def test_repeated_ids_are_left_alone(game: Path, tmp_path: Path) -> None:
    """RemoveRune da STZ Classic Obsidian: o fundo e um botão usam o 1010; trocar o errado furava a janela."""
    _apply(game, "violet", [*SHARED, _control(503, TEXT, 90, 80, (0, 20, 20, 10))])
    family_base.capture(game)
    ui = _ui(tmp_path, [*SHARED, _control(503, "268435456", 0, 0, (0, 20, 90, 50)), _control(503, TEXT, 90, 80, (0, 20, 20, 10))])
    assert not [issue for issue in ui_health.check(_project(game, ui)).issues if issue.kind == "wrong_type"]


def test_character_page_arrows_stay_below_the_panel(game: Path, tmp_path: Path) -> None:
    _apply(game, "violet", [*SHARED, NEW_BUTTON])
    (game / "UI" / "SelectCharacterWnd.xml").write_bytes(_window([*SHARED, NEW_BUTTON]))
    family_base.capture(game)
    ui = _ui(tmp_path, [*SHARED, NEW_BUTTON])
    (ui / "SelectCharacterWnd.xml").write_bytes(_window([*SHARED, _control(500, BUTTON, 40, 380, (0, 20, 20, 10))]))
    assert not [issue for issue in ui_health.check(_project(game, ui)).issues if issue.kind == "outside_window"]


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


def test_check_repairs_glued_attributes(game: Path, tmp_path: Path) -> None:
    ui = _ui(tmp_path, SHARED)
    good = (ui / "T.xml").read_bytes()
    (ui / "T.xml").write_bytes(good.replace(b'WindowID="1" WindowLeft', b'WindowID="1"WindowLeft', 1))
    project = _project(game, ui)
    issue = next(item for item in ui_health.check(project).issues if item.kind == "broken_xml")
    assert issue.fixable
    assert ui_health.fix(project, [issue]) == ["T.xml"]
    assert project.resolve("T.xml").read_bytes() == good
    assert ui_health.repaired_xml(b"<a><b></a>") is None


def test_family_crop_is_only_used_where_the_ui_drew_the_same_piece(game: Path, tmp_path: Path) -> None:
    base = project_module.PROJECTS_ROOT / family_base.THEME_BASE
    base.mkdir(parents=True)
    ui = _ui(tmp_path, SHARED)
    art = np.zeros((100, 400, 4), np.uint8)
    art[10:90, 10:210] = (60, 40, 90, 255)
    other = np.zeros_like(art)
    other[:, ::20] = (200, 90, 20, 255)
    for folder, pixels in ((base, art), (ui, art)):
        theme_engine.write_dds_bgra(folder / "p.dds", theme_engine.make_bgra32_dds_header(400, 100), pixels, compress_large=False)
    crop = [(10, 10, 200, 80)]
    checker = ui_health._Checker(_project(game, ui))
    checker.reference_art = {"p.dds": base / "p.dds"}
    assert checker._same_piece("p.dds", crop)
    theme_engine.write_dds_bgra(checker.textures["p.dds"], theme_engine.make_bgra32_dds_header(400, 100), other, compress_large=False)
    assert not checker._same_piece("p.dds", crop)
    # sem a arte da base para comparar, só peça pequena
    assert not checker._same_piece("x.dds", crop) and checker._same_piece("x.dds", [(0, 0, 60, 16)])


def test_photo_and_holes_do_not_follow_the_theme() -> None:
    rng = np.random.default_rng(1)
    art = np.zeros((80, 300, 4), np.uint8)
    art[..., 3] = 255
    photo = np.linspace(30, 90, 280)[None, :, None] + rng.integers(0, 12, (60, 280, 3))
    art[10:70, 10:290, :3] = photo
    assert repaint._pictures(art)[10:70, 10:290].all()
    bar = art.copy()
    bar[10:70, 10:290, :3] = np.linspace(30, 220, 60)[:, None, None] + rng.integers(0, 3, (60, 280, 3))
    assert not repaint._whole_photos(bar).any()
    # onde a UI não desenhou nada, ou deixou uma linha-guia, não há cor para aprender
    violet = np.full((20, 20, 4), (83, 36, 134, 255), np.uint8)
    assert not len(repaint._learn(violet, np.zeros_like(violet))[0])
    assert not len(repaint._learn(violet, np.full_like(violet, (255, 0, 255, 255)))[0])


def test_check_removes_loose_text_that_crashes_the_game(game: Path, tmp_path: Path) -> None:
    ui = _ui(tmp_path, SHARED)
    good = (ui / "T.xml").read_bytes()
    first = good.index(b"/>", good.index(b"<Style")) + 2
    (ui / "T.xml").write_bytes(good[:first] + b'  Description="" />' + good[first:])
    project = _project(game, ui)
    issue = next(item for item in ui_health.check(project).issues if item.kind == "broken_xml")
    assert issue.fixable and ui_health.fix(project, [issue]) == ["T.xml"]
    assert project.resolve("T.xml").read_bytes() == good
    assert ui_health.repaired_xml(b"f" + good) == good  # letra perdida antes do <?xml
    # o ">" sobrando que a própria UI Violet tem não vira aviso
    project.resolve("T.xml").write_bytes(good[:first] + b">" + good[first:])
    assert not [item for item in ui_health.check(project).issues if item.kind == "broken_xml"]


def test_check_replaces_a_window_whose_layout_predates_the_new_controls(game: Path, tmp_path: Path) -> None:
    # na base o botão novo tem lugar; na UI antiga ele cai em cima do 502
    base = [*SHARED, _control(502, BUTTON, 80, 60, (0, 20, 20, 10)), NEW_BUTTON]
    _apply(game, "violet", base)
    family_base.capture(game)
    ui = _ui(tmp_path, [*SHARED, _control(502, BUTTON, 45, 62, (0, 20, 20, 10)), NEW_BUTTON])
    _dds(ui / "main.dds", np.full((100, 100, 4), 200, np.uint8))
    project = _project(game, ui)
    issue = next(item for item in ui_health.check(project).issues if item.kind == "old_layout")
    assert issue.ids == ["500"] and issue.fixable
    assert ui_health.fix(project, ui_health.check(project).issues) == ["T.xml"]
    assert project.resolve("T.xml").read_bytes() == _window(base)
    assert not [item for item in ui_health.check(project).issues if item.kind == "old_layout"]


def test_window_is_not_replaced_without_the_art_for_it(game: Path, tmp_path: Path) -> None:
    base = [*SHARED, _control(502, BUTTON, 80, 60, (0, 20, 20, 10)), NEW_BUTTON, _control(700, IMAGE, 0, 0, (0, 0, 20, 10), "nova.dds")]
    _apply(game, "violet", base)
    family_base.capture(game)
    ui = _ui(tmp_path, [*SHARED, _control(502, BUTTON, 45, 62, (0, 20, 20, 10)), NEW_BUTTON])
    _dds(ui / "main.dds", np.full((100, 100, 4), 200, np.uint8))
    issue = next(item for item in ui_health.check(_project(game, ui)).issues if item.kind == "old_layout")
    assert not issue.fixable


def test_imported_controls_stay_pending_until_adjusted_or_reviewed(game: Path, tmp_path: Path) -> None:
    _apply(game, "violet", [*SHARED, NEW_BUTTON])
    family_base.capture(game)
    project = _project(game, _ui(tmp_path, SHARED))
    assert pending.pending(project) == {"files": [], "missing": 0}

    def write(controls: list[str]) -> None:
        staged = tmp_path / "staged.xml"
        staged.write_bytes(_window(controls))
        project.write_from("T.xml", staged)
        project.invalidate_changes()

    write([*SHARED, NEW_BUTTON])
    assert [(item["file"], item["controls"]) for item in pending.pending(project)["files"]] == [("T.xml", ["500"])]
    write([*SHARED, _control(500, BUTTON, 44, 60, (0, 20, 20, 10))])  # a pessoa arrumou o lugar
    assert pending.pending(project)["files"] == []
    write([*SHARED, NEW_BUTTON])
    pending.mark_reviewed(project, "T.xml")
    assert pending.pending(Project.load(project.root))["files"] == []

    pending.record_check(project, [ui_health.Issue("outside_window", "T.xml", ["101"]), ui_health.Issue("missing_window", "X.xml")])
    result = pending.pending(project)
    assert result["missing"] == 1 and result["files"][0]["issues"] == [{"kind": "outside_window", "ids": ["101"]}]
    assert result["files"][0]["controls"] == []


PURPLE, DARK, RED, BLACK, WHITE = (80, 30, 130, 255), (30, 0, 60, 255), (240, 14, 0, 255), (5, 5, 5, 255), (250, 250, 250, 255)


def _shop(box: tuple, line: tuple, second_field: bool, coin: tuple) -> np.ndarray:
    """Fundo com um ou dois campos; a moeda do segundo só existe na planta nova."""
    art = np.zeros((200, 200, 4), np.uint8)
    art[:] = box
    art[::40, :] = line
    art[20:30, 100:180] = line
    if second_field:
        art[60:76, 100:180] = line
        art[60:76, 182:196] = coin
    return art


def test_background_is_painted_only_where_the_drawing_changed(game: Path, tmp_path: Path) -> None:
    art, mine = _shop(PURPLE, DARK, True, RED), _shop(BLACK, WHITE, False, RED)
    mine[100:110, 5:9] = (9, 200, 9, 255)  # detalhe do autor, pequeno: fica
    prediction = repaint.Painter(lambda name: (art, mine) if name == "fundo.dds" else None).compare("fundo.dds", (0, 0, 200, 200))
    assert prediction is not None and prediction.trust > 0.95
    assert prediction.changed[60:76, 100:180].all() and not prediction.changed[100:110, 5:9].any()
    assert tuple(prediction.pixels[65, 120]) == WHITE and tuple(prediction.pixels[90, 120]) == BLACK
    assert tuple(prediction.pixels[65, 188]) == RED  # cor de ícone não vira a do fundo


def test_check_paints_the_background_of_a_new_layout(game: Path, tmp_path: Path) -> None:
    ground = '<Style ParentNode="1" CtrlType="268435456" />\n<BaseWndProperty WindowID="2" WindowLeft="0" WindowTop="0" WindowHeight="200" WindowWidth="200" Visible="1">\n<BackGroundMap BGmap="fundo.dds"><NorUV NorUVLeft="0" NorUVTop="0" NorUVWidth="200" NorUVHeight="200" /></BackGroundMap></BaseWndProperty>\n'
    new_field = "".join(_control(500 + i, TEXT, 110 + i, 62, (0, 0, 0, 0)) for i in range(30))
    _apply(game, "violet", [ground, *SHARED, new_field])
    family_base.capture(game)
    theme = project_module.PROJECTS_ROOT / family_base.THEME_BASE
    theme.mkdir(parents=True, exist_ok=True)
    _dds(theme / "fundo.dds", _shop(PURPLE, DARK, True, RED))
    ui = _ui(tmp_path, [ground, *SHARED])
    _dds(ui / "fundo.dds", _shop(BLACK, WHITE, False, RED))
    _dds(ui / "main.dds", np.full((100, 100, 4), 200, np.uint8))
    project = _project(game, ui)
    assert not [item for item in ui_health.check(project).issues if item.kind == "old_background"]  # planta antiga inteira

    staged = tmp_path / "staged.xml"
    staged.write_bytes(_window([ground, *SHARED, _control(500, TEXT, 110, 62, (0, 0, 0, 0))]))
    project.write_from("T.xml", staged)
    assert not [item for item in ui_health.check(project).issues if item.kind == "old_background"]  # um controle só: arte do autor fica
    staged.write_bytes(_window([ground, *SHARED, new_field]))
    project.write_from("T.xml", staged)
    found = [item for item in ui_health.check(project).issues if item.kind == "old_background"]
    assert [item.ids for item in found] == [["2"]] and found[0].fixable
    before = project.resolve("fundo.dds").read_bytes()
    assert ui_health.fix(project, found) == ["T.xml", "bg-t-2.dds"]
    assert project.resolve("fundo.dds").read_bytes() == before
    assert 'BGmap="bg-t-2.dds"' in project.resolve("T.xml").read_text("big5")
    assert not [item for item in ui_health.check(project).issues if item.kind == "old_background"]


def _missing_window_project(game: Path, tmp_path: Path, mine) -> Project:
    """UI sem a janela T.xml da base, com as texturas que medem se a pintura funciona nela."""
    def ground(window_id: int, texture: str, size: int) -> str:
        block = _control(window_id, IMAGE, 0, 0, (0, 0, size, size), texture)
        return block.replace('WindowHeight="20" WindowWidth="10"', f'WindowHeight="{size}" WindowWidth="{size}"')

    _apply(game, "violet", [ground(2, "fundo.dds", 200), ground(3, "painel.dds", 120), _control(9, IMAGE, 0, 0, (0, 0, 64, 64), "nova.dds"), *SHARED])
    family_base.capture(game)
    theme = project_module.PROJECTS_ROOT / family_base.THEME_BASE
    theme.mkdir(parents=True, exist_ok=True)
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "Outra.xml").write_bytes(_window(SHARED))
    flat = np.full((120, 120, 4), PURPLE, np.uint8)
    for name, art in {"fundo.dds": _shop(PURPLE, DARK, True, RED), "uiobj15.dds": _shop(PURPLE, DARK, False, RED), "painel.dds": flat,
                      "main.dds": _shop(PURPLE, DARK, False, RED), "nova.dds": flat[:64, :64]}.items():
        _dds(theme / name, art)
        if name != "nova.dds":
            _dds(ui / name, mine(name, art))
    return _project(game, ui)


def _dark_ui(name: str, art: np.ndarray) -> np.ndarray:
    result = art.copy()
    result[(art == PURPLE).all(2)] = BLACK if name != "painel.dds" else (*BLACK[:3], 200)
    result[(art == DARK).all(2)] = WHITE
    return result


def test_missing_window_comes_painted_and_covers_what_would_leak(game: Path, tmp_path: Path, monkeypatch) -> None:
    project = _missing_window_project(game, tmp_path, _dark_ui)
    monkeypatch.setattr(family_base, "detect", lambda *_args: family_base.Family("violet", 1.0, family_base.base_folder(), True))
    issue = next(item for item in ui_health.check(project).issues if item.kind == "missing_window")
    assert issue.fixable
    steps: list[tuple[int, int]] = []
    changed = ui_health.fix(project, [issue], lambda done, total: steps.append((done, total)))
    assert steps[-1] == (1, 1)
    assert "T.xml" in changed and "nova.dds" in changed and "bg-t-3.dds" in changed
    assert tuple(theme_engine.read_dds_any(project.resolve("nova.dds"))[1][5, 5]) == BLACK  # pintada
    assert theme_engine.read_dds_any(project.resolve("bg-t-3.dds"))[1][..., 3].min() == 255  # painel tampa o desenho de baixo
    assert not [item for item in ui_health.check(project).issues if item.kind in ("missing_window", "missing_texture")]


def test_update_adds_the_window_without_touching_what_the_ui_has(game: Path, tmp_path: Path, monkeypatch) -> None:
    project = _missing_window_project(game, tmp_path, _dark_ui)
    monkeypatch.setattr(family_base, "detect", lambda *_args: family_base.Family("violet", 1.0, family_base.base_folder(), True))
    _dds(tmp_path / "bg-t-3.dds", np.full((8, 8, 4), RED, np.uint8))  # de uma atualização anterior, editado pela pessoa
    project.write_from("bg-t-3.dds", tmp_path / "bg-t-3.dds")
    before = {name.as_posix(): project.resolve(name.as_posix()).read_bytes() for name in project.files()}
    news = ui_health.missing_windows_of(project)
    assert [(item.file, item.paintable) for item in news] == [("T.xml", True)]
    changed = ui_health.add_windows(project, ["T.xml"])
    assert "T.xml" in changed and "bg-t-3-2.dds" in changed and not set(changed) & set(before)
    assert all(project.resolve(name).read_bytes() == data for name, data in before.items())
    assert 'BGmap="bg-t-3-2.dds"' in project.resolve("T.xml").read_text("big5")
    assert not ui_health.missing_windows_of(project)
    assert ui_health.add_windows(project, []) == []


def test_one_window_is_rebuilt_painted_or_with_the_violet_art(game: Path, tmp_path: Path, monkeypatch) -> None:
    project = _missing_window_project(game, tmp_path, _dark_ui)
    monkeypatch.setattr(family_base, "detect", lambda *_args: family_base.Family("violet", 1.0, family_base.base_folder(), True))
    ui_health.add_windows(project, ["T.xml"])
    _dds(tmp_path / "nova.dds", np.full((64, 64, 4), RED, np.uint8))  # a pintura saiu errada
    project.write_from("nova.dds", tmp_path / "nova.dds")
    before = {name.as_posix(): project.resolve(name.as_posix()).read_bytes() for name in project.files() if name.name != "T.xml"}
    assert ui_health.rebuild_options(project, "T.xml") == {"paint": True, "copy": True}
    assert ui_health.rebuild_options(project, "Outra.xml") == {"paint": False, "copy": False}

    changed = ui_health.rebuild_window(project, "T.xml", "paint")
    assert "nova-2.dds" in changed and 'BGmap="nova-2.dds"' in project.resolve("T.xml").read_text("big5")
    assert tuple(theme_engine.read_dds_any(project.resolve("nova-2.dds"))[1][5, 5]) == BLACK

    changed = ui_health.rebuild_window(project, "T.xml", "copy")
    theme = project_module.PROJECTS_ROOT / family_base.THEME_BASE
    assert project.resolve("violet-fundo.dds").read_bytes() == (theme / "fundo.dds").read_bytes()
    assert 'BGmap="fundo.dds"' not in project.resolve("T.xml").read_text("big5")
    assert ui_health.rebuild_window(project, "T.xml", "copy") == ["T.xml"]  # a arte já está lá
    assert all(project.resolve(name).read_bytes() == data for name, data in before.items())
    with pytest.raises(ValueError):
        ui_health.rebuild_window(project, "Outra.xml", "paint")


def test_missing_window_is_left_for_hand_drawing_when_colors_are_not_learnable(game: Path, tmp_path: Path, monkeypatch) -> None:
    noise = np.random.default_rng(1)
    project = _missing_window_project(game, tmp_path, lambda _name, art: noise.integers(0, 255, art.shape, np.uint8) | np.uint8([0, 0, 0, 255]))
    monkeypatch.setattr(family_base, "detect", lambda *_args: family_base.Family("violet", 1.0, family_base.base_folder(), True))
    assert not next(item for item in ui_health.check(project).issues if item.kind == "missing_window").fixable


def test_painting_a_gradient_does_not_leave_streaks() -> None:
    art = np.full((40, 40, 4), 255, np.uint8)
    art[..., :3] = np.linspace(40, 90, 40).astype(np.uint8)[:, None, None]
    painted = np.full((40, 40, 4), BLACK, np.uint8)
    painted[20] = WHITE  # um tom do degradê também era a cor da borda
    art[30], painted[30] = DARK, WHITE  # borda de verdade: contrasta na arte
    result = repaint._without_streaks(art, painted, np.zeros((40, 40), bool))
    assert (result[20] == BLACK).all() and (result[30] == WHITE).all()
    art[31:, :, :3] = np.linspace(14, 40, 9).astype(np.uint8)[:, None, None]
    art[30] = (0, 0, 0, 255)  # e o degradê encosta nela quase preto
    art[31, :, :3] = 14
    painted[31:33] = (206, 206, 206, 255)  # faixa clara logo abaixo da borda
    result = repaint._without_streaks(art, painted, np.zeros((40, 40), bool))
    assert (result[30] == WHITE).all() and (result[31:] == BLACK).all()


def test_controls_the_game_dropped_mark_the_window_as_old(game: Path, tmp_path: Path) -> None:
    slot = "536870912"
    _apply(game, "violet", [*SHARED, NEW_BUTTON])
    family_base.capture(game)
    labels = [_control(800 + i, TEXT, 10, 15 * i, (0, 0, 0, 0)) for i in range(9)]
    author = _project(game, _ui(tmp_path, [*SHARED, NEW_BUTTON, *labels]))
    assert not [item for item in ui_health.check(author).issues if item.kind == "old_layout"]  # textos do autor

    ui = _ui(tmp_path, [*SHARED, NEW_BUTTON, *labels, _control(900, slot, 60, 60, (0, 0, 32, 32))], "antiga")
    _dds(ui / "main.dds", np.full((100, 100, 4), 200, np.uint8))
    project = Project.create("Antiga", ui, game, projects_root=project_module.PROJECTS_ROOT, include_assets=True)
    issue = next(item for item in ui_health.check(project).issues if item.kind == "old_layout")
    assert "900" in issue.ids and issue.fixable
    ui_health.fix(project, [issue])
    assert b'WindowID="900"' not in project.resolve("T.xml").read_bytes()


def test_almost_black_pixels_do_not_dot_the_border():
    art = np.full((5, 12, 4), (83, 35, 133, 255), np.uint8)
    art[2] = (0, 0, 0, 255)
    art[2, [3, 4, 8]] = (11, 10, 8, 255)
    painted = np.full((5, 12, 4), (0, 0, 0, 255), np.uint8)
    painted[2] = (255, 255, 255, 255)
    painted[2, [3, 4, 8]] = (8, 8, 8, 255)
    result = repaint._without_streaks(art, painted, np.zeros((5, 12), bool))
    assert (result[2] == 255).all() and (result[[0, 1, 3, 4], :, :3] == 0).all()


def test_guide_cleanup_keeps_the_finished_mission_ring():
    # o jogo desenha este anel direto da uiobj06.dds (595,258), sem passar por nenhum XML
    pixels = np.zeros((90, 90, 4), np.uint8)
    y, x = np.mgrid[:90, :90]
    distance = np.hypot(y - 25, x - 25)
    ring = (distance <= 15) & (distance > 11.5)
    pixels[ring] = (0, 255, 33, 255)
    pixels[50, 5:85] = pixels[50:85, 5] = (0, 255, 33, 255)
    pixels[[55, 84], 40:71] = pixels[55:85, 40] = pixels[55:85, 70] = (0, 255, 33, 255)  # quadro em volta de uma peça
    guides = ui_health._guides(pixels)
    assert not guides[ring].any()
    assert guides[50, 5:85].all() and guides[60:80, 40].all() and guides[60:80, 70].all()


def test_guide_cleanup_keeps_small_green_icons():
    pixels = np.zeros((60, 80, 4), np.uint8)
    green = (*ui_health.GUIDE, 255)
    pixels[10, 5:40] = green  # linha-guia
    pixels[10, 50:53] = green  # a mesma linha, cortada por um desenho
    pixels[20:55, 70] = green
    pixels[30:33, 10:13] = green  # miolo de um cadeado
    pixels[36:52, 20:36] = green  # ícone cheio
    guides = ui_health._guides(pixels)
    assert guides[10, 5:40].all() and guides[10, 50:53].all() and guides[20:55, 70].all()
    assert not guides[30:33, 10:13].any() and not guides[36:52, 20:36].any()


def test_text_moves_down_when_the_base_made_room_for_an_imported_one(game: Path, tmp_path: Path) -> None:
    imported = _control(600, TEXT, 60, 40, (0, 0, 0, 0))
    _apply(game, "violet", [*SHARED, _control(503, TEXT, 60, 70, (0, 20, 20, 10)), imported])
    family_base.capture(game)

    def checked(controls: list[str], name: str) -> tuple[Project, list[ui_health.Issue]]:
        ui = _ui(tmp_path, controls, name)
        _dds(ui / "main.dds", np.full((100, 100, 4), 200, np.uint8))
        project = Project.create(name, ui, game, projects_root=project_module.PROJECTS_ROOT, include_assets=True)
        assert not [item for item in ui_health.check(project).issues if item.kind == "no_room"]
        staged = tmp_path / "staged.xml"
        staged.write_bytes(_window([*controls, imported]))
        project.write_from("T.xml", staged)
        return project, [item for item in ui_health.check(project).issues if item.kind == "no_room"]

    old = _control(503, TEXT, 60, 40, (0, 30, 20, 10))
    project, issues = checked([*SHARED, old], "igual")
    assert [item.ids for item in issues] == [["503"]] and issues[0].fixable
    ui_health.fix(project, issues)
    text = project.resolve("T.xml").read_bytes().decode("cp950")
    moved = next(item for item in ui_health._controls(text) if item.window_id == "503")
    assert moved.rect[:2] == (60, 70) and 'NorUVTop="30"' in text  # o recorte do autor fica
    assert not [item for item in ui_health.check(project).issues if item.kind == "no_room"]

    _project_, issues = checked([_control(100, BUTTON, 30, 25, (0, 0, 20, 10)), *SHARED[1:], old], "outra")
    assert issues and not issues[0].fixable  # janela com planta própria: só avisa


def test_overwritten_theme_base_is_not_used_as_reference(game: Path, tmp_path: Path) -> None:
    base = project_module.PROJECTS_ROOT / family_base.THEME_BASE
    base.mkdir(parents=True)
    (base / "T.xml").write_bytes(_window(SHARED))
    _dds(base / "uiobj02.dds", np.full((60, 60, 4), (0x53, 0x24, 0x86, 255), np.uint8))
    assert family_base.theme_base() == base and family_base.base_folder() == base
    _dds(base / "uiobj02.dds", np.full((60, 80, 4), (160, 60, 90, 255), np.uint8))  # outra UI por cima
    assert family_base.theme_base() is None and family_base.base_folder() is None


def test_vip_slot_without_visible_gets_the_mouse_back() -> None:
    text = (
        '<R><BaseWndProperty WindowID="8300" WindowHeight="16" WindowWidth="16">\n<SlotNode /></BaseWndProperty>'
        '<BaseWndProperty Visible="0" WindowID="8301" WindowHeight="16"><SlotNode /></BaseWndProperty></R>'
    )
    fixed = ui_health._accept_mouse(text, ["8300", "8301"])
    assert '<BaseWndProperty WindowID="8300" WindowHeight="16" WindowWidth="16" Visible="1">' in fixed
    assert fixed.count("Visible=") == 2  # quem escondeu de propósito continua escondido
    assert ui_health._accept_mouse(fixed, ["8300", "8301"]) == fixed

def test_title_bar_has_one_color_per_row() -> None:
    """Risco pela metade e um pedaço da borda uma linha acima, vistos na UI do LoL."""
    art = np.zeros((26, 200, 4), np.uint8)
    art[..., 3] = 255
    for row in range(20):
        light = 100 - 3 * row
        art[2 + row, 2:198, :3] = (light // 2, light // 4, light)
    assert len(repaint._title_bars(art)) == 1
    painted = np.zeros_like(art)
    painted[..., 3] = 255
    painted[2:22, 2:198, :3] = (45, 30, 0)
    painted[16, 2:90, :3] = (20, 8, 0)
    painted[18:20, 2:198, :3] = (10, 0, 0)
    painted[21, 60:74, :3] = (40, 100, 140)
    border = painted[22:].copy()
    result = repaint.Painter(lambda _texture: None)._even_bars(art, painted)
    assert (result[2:22, 2:198, :3] == (45, 30, 0)).all()
    assert (result[22:] == border).all()
