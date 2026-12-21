"""Kits de textos (type=texts): só mexem em data/Translate, sem projeto e sem UI."""

from __future__ import annotations

import json

import pytest

from gf_ui_editor import catalog_package as cp, catalog_texts as ct, publishing, text_data
from gf_ui_editor.project import Project

from catalog_helpers import OFFICIAL, T_ITEM, kit, make_game, write_package

PKG = {"id": "pkg_mesa01", "sha256": "f" * 64}


def contents_for(tmp_path, data: bytes, language: str = "pt"):
    folder = tmp_path / f"pkg{len(list(tmp_path.glob('pkg*')))}"
    folder.mkdir()
    path = write_package(folder / "p.zip", {"texts.json": data}, type="texts", language=language)
    return cp.validate_package(path, folder / "out")


def item(game) -> bytes:
    return (game / "data" / "Translate" / "T_Item.ini").read_bytes()


def two_records(first=("Armadura de Guerra", "Nova"), second=None) -> bytes:
    files = {"15270": {"fields": list(first), "original": ["Armadura", "Desc"]}}
    if second:
        files["15271"] = {"fields": list(second), "original": ["Elmo", "Outra"]}
    return json.dumps({"language": "pt", "files": {"T_Item.ini": files}}, ensure_ascii=False).encode("utf-8")


@pytest.fixture
def game(tmp_path):
    return make_game(tmp_path)


def test_install_writes_only_translate_and_creates_no_project(tmp_path, game):
    projects = tmp_path / "projects"
    ui_before = {path: path.read_bytes() for path in (game / "UI").rglob("*") if path.is_file()}
    launcher = (game / "Launcher.ini").read_bytes()
    done = ct.install(contents_for(tmp_path, kit("pt")), PKG, game_dir=game, root=projects)
    assert done["count"] == 1 and done["changed"] == 1 and not done["updated"]
    assert item(game).startswith("15270|Armadura de Guerra|Nova descrição|\r\n".encode("cp1252"))
    assert item(game).endswith(b"15271|Elmo|Outra|\r\n")  # o resto do arquivo fica igual
    assert {path: path.read_bytes() for path in (game / "UI").rglob("*") if path.is_file()} == ui_before
    assert (game / "Launcher.ini").read_bytes() == launcher
    assert not (game / "UICustom").exists()
    assert not any(path.name == "project.db" for path in projects.rglob("*"))
    assert [row["package_id"] for row in ct.installed(game, projects)] == ["pkg_mesa01"]


def test_remove_brings_back_the_previous_text(tmp_path, game):
    projects = tmp_path / "projects"
    ct.install(contents_for(tmp_path, kit("pt")), PKG, game_dir=game, root=projects)
    assert ct.remove("pkg_mesa01", game_dir=game, root=projects) == 1
    assert item(game) == T_ITEM
    assert ct.installed(game, projects) == []
    with pytest.raises(ct.TextsKitError) as info:
        ct.remove("pkg_mesa01", game_dir=game, root=projects)
    assert info.value.code == "not_installed_here"


def test_other_language_is_refused(tmp_path, game):
    with pytest.raises(ct.TextsKitError) as info:
        ct.install(contents_for(tmp_path, kit("en", ("War Armor", "New")), "en"), PKG, game_dir=game, root=tmp_path / "p")
    assert info.value.code == "language_mismatch" and info.value.details == {"kit": "en", "game": "pt"}
    assert item(game) == T_ITEM


def test_column_count_must_match(tmp_path, game):
    data = json.dumps({"language": "pt", "files": {"T_Item.ini": {"15270": {"fields": ["A", "B", "C"], "original": ["A", "B", "C"]}}}}).encode()
    with pytest.raises(ct.TextsKitError) as info:
        ct.install(contents_for(tmp_path, data), PKG, game_dir=game, root=tmp_path / "p")
    assert info.value.code == "text_columns"
    assert item(game) == T_ITEM


def test_game_update_leaves_kit_pending_and_reapply_brings_it_back(tmp_path, game):
    projects = tmp_path / "projects"
    ct.install(contents_for(tmp_path, kit("pt")), PKG, game_dir=game, root=projects)
    # O launcher regravou o arquivo com um texto oficial novo.
    (game / "data" / "Translate" / "T_Item.ini").write_bytes(b"15270|Armadura|Desc nova|\r\n15271|Elmo|Outra|\r\n")
    assert ct.status(game, projects)["pkg_mesa01"] == {"pending": 1, "other_language": False}
    assert ct.reapply(game, projects) == 1
    assert item(game).startswith("15270|Armadura de Guerra|Nova descrição|".encode("cp1252"))
    assert ct.status(game, projects)["pkg_mesa01"]["pending"] == 0
    # Remover agora devolve o texto oficial novo, não o de antes da atualização.
    ct.remove("pkg_mesa01", game_dir=game, root=projects)
    assert item(game) == b"15270|Armadura|Desc nova|\r\n15271|Elmo|Outra|\r\n"


def test_language_switch_marks_other_language_and_does_not_reapply(tmp_path, game):
    projects = tmp_path / "projects"
    ct.install(contents_for(tmp_path, kit("pt")), PKG, game_dir=game, root=projects)
    (game / "Launcher.ini").write_text("[Config]\nUI=padrao\nLanguage=en\n", encoding="ascii")
    english = b"15270|Armor|Desc|\r\n15271|Helm|Other|\r\n"
    (game / "data" / "Translate" / "T_Item.ini").write_bytes(english)
    assert ct.status(game, projects)["pkg_mesa01"] == {"pending": 0, "other_language": True}
    assert ct.reapply(game, projects) == 0
    assert ct.remove("pkg_mesa01", game_dir=game, root=projects) == 0  # não mexe no inglês
    assert item(game) == english


def test_update_drops_records_the_new_version_no_longer_has(tmp_path, game):
    projects = tmp_path / "projects"
    ct.install(contents_for(tmp_path, two_records(second=("Elmo de Guerra", "Mais"))), PKG, game_dir=game, root=projects)
    done = ct.install(contents_for(tmp_path, two_records(first=("Armadura v2", "Nova"))), PKG, game_dir=game, root=projects)
    assert done["updated"] and done["removed"] == 1
    assert item(game) == b"15270|Armadura v2|Nova|\r\n15271|Elmo|Outra|\r\n"


def test_last_installed_kit_wins_and_removing_it_restores_the_other(tmp_path, game):
    projects = tmp_path / "projects"
    ct.install(contents_for(tmp_path, two_records(first=("Primeiro", "A"))), PKG, game_dir=game, root=projects)
    ct.install(contents_for(tmp_path, two_records(first=("Segundo", "B"))), {"id": "pkg_outro01"}, game_dir=game, root=projects)
    assert item(game).startswith(b"15270|Segundo|B|")
    ct.remove("pkg_outro01", game_dir=game, root=projects)
    assert item(game).startswith(b"15270|Primeiro|A|")
    ct.remove("pkg_mesa01", game_dir=game, root=projects)
    assert item(game) == T_ITEM


def test_project_f5_reapplies_kits_but_project_edit_wins(tmp_path, game, monkeypatch):
    from gf_ui_editor import project as project_module

    projects = tmp_path / "projects"
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", projects)
    ct.install(contents_for(tmp_path, two_records(second=("Elmo do Kit", "K"))), PKG, game_dir=game, root=projects)
    (game / "data" / "Translate" / "T_Item.ini").write_bytes(T_ITEM)  # atualização desfez o kit
    project = Project.create("Proj", game / "UI", game, projects, light=True)
    text_data.save_edits(
        project.root, {"T_Item.ini": {"15271": text_data.TextEdit(["Elmo do Projeto", "P"], ["Elmo", "Outra"], "pt")}}, language="pt"
    )
    publishing.publish_texts(project, texts_disabled=False)
    assert item(game) == b"15270|Armadura de Guerra|Nova|\r\n15271|Elmo do Projeto|P|\r\n"


def test_official_snapshot_is_taken_before_writing(tmp_path, game, monkeypatch):
    seen = []
    monkeypatch.setattr(publishing, "_snapshot_official_texts", lambda game_dir, edits: seen.append((item(game), sorted(edits))))
    ct.install(contents_for(tmp_path, kit("pt")), PKG, game_dir=game, root=tmp_path / "p")
    assert seen == [(T_ITEM, ["T_Item.ini"])]


def test_ui_official_untouched_constant():
    assert OFFICIAL  # o jogo falso tem UI oficial para os testes acima conferirem
