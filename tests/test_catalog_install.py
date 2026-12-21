"""Instalar pacote do catálogo: restaura a UI oficial, aplica o pacote, F5 normal; kits de textos."""

from __future__ import annotations

import pytest

from gf_ui_editor import catalog_install as ci, catalog_package as cp, game_updates, project as project_module, storage, text_data
from gf_ui_editor.project import Project

from catalog_helpers import OFFICIAL, T_ITEM, kit, make_dds, make_game, write_package, xml


@pytest.fixture
def setup(tmp_path, monkeypatch):
    game = make_game(tmp_path)
    projects = tmp_path / "projects"
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", projects)
    # A referência oficial já foi guardada antes (como o editor faz ao abrir o jogo).
    game_updates.snapshot_official_ui(game)
    for name, data in OFFICIAL.items():
        if name.lower().endswith(".dds"):
            game_updates.cache_ui_file(game / "UI" / name, (len(data), f"{__import__('zlib').crc32(data):08X}"), projects)
    # Outra UI aplicada pelo launcher: Bank.xml e Main.dds dela ficaram na pasta UI.
    (game / "UI" / "Bank.xml").write_bytes(xml(999))
    (game / "UI" / "Main.dds").write_bytes(make_dds(8, 8, b"\x01\x02\x03\xff"))
    return game, projects


def contents_for(tmp_path, files, **overrides):
    folder = tmp_path / f"pkg{len(list(tmp_path.glob('pkg*')))}"
    folder.mkdir()
    path = write_package(folder / "p.zip", files, **overrides)
    return cp.validate_package(path, folder / "out")


def test_install_restores_official_then_applies_package(tmp_path, setup):
    game, projects = setup
    contents = contents_for(tmp_path, {"ui/Window.xml": xml(77), "ui/New.dds": make_dds(4, 4)})
    result = ci.install(contents, {"id": "pkg_abc", "sha256": "f" * 64}, game_dir=game, projects_root=projects, send_to_game=True)
    project = result.project
    assert project.light and result.published and result.missing_official == []
    ui = game / "UI"
    # O que a outra UI tinha mudado voltou ao oficial; o pacote foi aplicado por cima.
    assert (ui / "Bank.xml").read_bytes() == OFFICIAL["Bank.xml"]
    assert (ui / "Main.dds").read_bytes() == OFFICIAL["Main.dds"]
    assert (ui / "Window.xml").read_bytes() == xml(77)
    assert (ui / "New.dds").is_file()
    custom = game / "UICustom" / project.custom_name
    assert sorted(path.name for path in custom.iterdir()) == ["New.dds", "Window.xml"]  # só o que difere
    assert f"UI=custom:{project.custom_name}" in (game / "Launcher.ini").read_text()
    origin = ci.origin(project.root)
    assert origin["package_id"] == "pkg_abc" and origin["version"] == "1.0.0" and origin["sent"] is True
    assert origin["files"] == ["New.dds", "Window.xml"] or sorted(origin["files"]) == ["New.dds", "Window.xml"]
    assert ci.local_changes(Project.load(project.root)) == []
    assert [row["package_id"] for row in ci.installed_packages(projects)] == ["pkg_abc"]


def test_open_for_editing_does_not_touch_the_game(tmp_path, setup):
    game, projects = setup
    before = {path.name: path.read_bytes() for path in (game / "UI").iterdir() if path.is_file()}
    contents = contents_for(tmp_path, {"ui/Window.xml": xml(77)})
    result = ci.install(contents, {"id": "pkg_abc"}, game_dir=game, projects_root=projects, send_to_game=False)
    assert not result.published
    assert {path.name: path.read_bytes() for path in (game / "UI").iterdir() if path.is_file()} == before
    assert not (game / "UICustom").exists()
    assert result.project.resolve("Window.xml").read_bytes() == xml(77)
    assert result.project.resolve("Bank.xml").read_bytes() == OFFICIAL["Bank.xml"]  # base é o oficial


def test_missing_official_copy_is_reported(tmp_path, setup):
    game, projects = setup
    for blob in (projects / game_updates.CACHE_FOLDER).iterdir():
        if blob.read_bytes() == OFFICIAL["Bank.xml"]:
            blob.unlink()
    contents = contents_for(tmp_path, {"ui/Window.xml": xml(77)})
    result = ci.install(contents, {"id": "pkg_x"}, game_dir=game, projects_root=projects, send_to_game=False)
    assert result.missing_official == ["bank.xml"]


def test_missing_official_supplied_by_package_is_not_reported(tmp_path, setup):
    game, projects = setup
    for blob in (projects / game_updates.CACHE_FOLDER).iterdir():
        if blob.read_bytes() == OFFICIAL["Bank.xml"]:
            blob.unlink()
    contents = contents_for(tmp_path, {"ui/Bank.xml": xml(88)})
    result = ci.install(contents, {"id": "pkg_y"}, game_dir=game, projects_root=projects, send_to_game=False)
    assert result.missing_official == []
    assert (result.project.ui_dir / "Bank.xml").is_file()


def test_names_never_collide(tmp_path, setup):
    game, projects = setup
    first = ci.install(contents_for(tmp_path, {"ui/Window.xml": xml(1)}), {"id": "pkg_a"}, game_dir=game, projects_root=projects, send_to_game=False)
    second = ci.install(contents_for(tmp_path, {"ui/Window.xml": xml(2)}), {"id": "pkg_a"}, game_dir=game, projects_root=projects, send_to_game=False)
    assert first.project.root != second.project.root
    assert second.project.name == "Pacote Teste 2"


def test_reserved_package_name_gets_a_safe_folder(tmp_path, setup):
    game, projects = setup
    contents = contents_for(tmp_path, {"ui/Window.xml": xml(1)}, name="CON")
    result = ci.install(contents, {"id": "pkg_con"}, game_dir=game, projects_root=projects, send_to_game=True)
    assert result.project.root.name == "UI-CON"
    assert (game / "UICustom" / "UI-CON" / "Window.xml").is_file()


def test_text_kit_in_the_game_language(tmp_path, setup):
    game, projects = setup
    contents = contents_for(tmp_path, {"texts.json": kit("pt")}, type="texts", language="pt")
    result = ci.install(contents, {"id": "pkg_kit"}, game_dir=game, projects_root=projects, send_to_game=True)
    edits = text_data.load_edits(result.project.root)
    assert edits["T_Item.ini"]["15270"].fields == ["Armadura de Guerra", "Nova descrição"]
    assert edits["T_Item.ini"]["15270"].original == ["Armadura", "Desc"]  # o registro atual do jogo
    assert ci.texts_language(result.project.root) == "pt"
    written = (game / "data" / "Translate" / "T_Item.ini").read_bytes()
    assert written.startswith("15270|Armadura de Guerra|Nova descrição|\r\n".encode("cp1252"))
    assert b"15271|Elmo|Outra|" in written


def test_text_kit_in_another_language_is_refused(tmp_path, setup):
    game, projects = setup
    contents = contents_for(tmp_path, {"texts.json": kit("en", ("War Armor", "New"))}, type="texts", language="en")
    with pytest.raises(ci.InstallError) as info:
        ci.install(contents, {"id": "pkg_kit"}, game_dir=game, projects_root=projects, send_to_game=True)
    assert info.value.code == "language_mismatch" and info.value.details == {"kit": "en", "game": "pt"}
    assert (game / "data" / "Translate" / "T_Item.ini").read_bytes() == T_ITEM
    assert not [path for path in projects.iterdir() if storage.is_project(path)]


def test_text_kit_with_other_column_count_is_refused(tmp_path, setup):
    game, projects = setup
    data = kit("pt", ("Só um", "dois", "três")).replace(b'"original": ["Armadura", "Desc"]', b'"original": []')
    contents = contents_for(tmp_path, {"texts.json": data}, type="texts", language="pt")
    with pytest.raises(ci.InstallError) as info:
        ci.install(contents, {"id": "pkg_kit"}, game_dir=game, projects_root=projects, send_to_game=False)
    assert info.value.code == "text_columns"


def test_update_warns_about_local_changes_and_restores_removed_files(tmp_path, setup):
    game, projects = setup
    first = contents_for(tmp_path, {"ui/Window.xml": xml(77), "ui/Bank.xml": xml(5)})
    installed = ci.install(first, {"id": "pkg_u"}, game_dir=game, projects_root=projects, send_to_game=True)
    project = Project.load(installed.project.root)
    (project.ui_dir / "Other.xml").write_bytes(xml(31))  # a pessoa mexeu depois de instalar
    newer = contents_for(tmp_path, {"ui/Window.xml": xml(88)}, version="1.1.0")
    with pytest.raises(ci.InstallError) as info:
        ci.update(project, newer, {"id": "pkg_u"})
    assert info.value.code == "local_changes" and info.value.details["files"] == ["Other.xml"]
    result = ci.update(project, newer, {"id": "pkg_u"}, force=True)
    assert result.version_backup is not None and result.version_backup.is_file()
    assert project.resolve("Window.xml").read_bytes() == xml(88)
    assert project.resolve("Bank.xml").read_bytes() == OFFICIAL["Bank.xml"]  # 1.1.0 não traz mais o Bank
    assert (game / "UI" / "Bank.xml").read_bytes() == OFFICIAL["Bank.xml"] and result.published
    assert ci.origin(project.root)["version"] == "1.1.0"


def test_update_of_another_package_is_refused(tmp_path, setup):
    game, projects = setup
    installed = ci.install(contents_for(tmp_path, {"ui/Window.xml": xml(1)}), {"id": "pkg_a"}, game_dir=game, projects_root=projects, send_to_game=False)
    with pytest.raises(ci.InstallError) as info:
        ci.update(installed.project, contents_for(tmp_path, {"ui/Window.xml": xml(2)}), {"id": "pkg_b"})
    assert info.value.code == "other_package"


def test_game_without_official_list(tmp_path, setup):
    game, projects = setup
    (game / "GameDataFileList.txt").unlink()
    with pytest.raises(ci.InstallError) as info:
        ci.install(contents_for(tmp_path, {"ui/Window.xml": xml(1)}), {"id": "pkg_a"}, game_dir=game, projects_root=projects, send_to_game=False)
    assert info.value.code == "official_list_missing"
    assert storage  # o banco do projeto não ficou aberto (o conftest fecha)
