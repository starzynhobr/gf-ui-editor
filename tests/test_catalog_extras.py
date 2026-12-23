"""Catálogo com imagens fora da pasta UI: só as conhecidas, na ida, na instalação e na atualização."""
from __future__ import annotations

from pathlib import Path
import re

import pytest

from catalog_helpers import make_dds, make_game, write_package, xml
from gf_ui_editor import catalog_install as ci, catalog_mod, catalog_package as cp, game_extras, game_updates, project as project_module

KEY = "effect/texture/miss.dds"
NAME = f"extras/{KEY}"
ORIGINAL = make_dds(8, 8, b"\xff\xff\xff\xff")
BLUE = make_dds(8, 8, b"\xff\x40\x10\xff")
RED = make_dds(8, 8, b"\x10\x10\xff\xff")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    game = make_game(tmp_path)
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    game_updates.snapshot_official_ui(game)
    (game / KEY).parent.mkdir(parents=True)
    (game / KEY).write_bytes(ORIGINAL)
    return game, tmp_path / "projects"


def package(tmp_path: Path, files: dict[str, bytes], **overrides) -> cp.PackageContents:
    folder = tmp_path / f"pkg{len(list(tmp_path.glob('pkg*')))}"
    folder.mkdir()
    return cp.validate_package(write_package(folder / "p.zip", files, **overrides), folder / "out")


def test_server_accepts_exactly_the_images_the_editor_knows():
    source = (Path(__file__).parents[1] / "server/catalog/src/extras.ts").read_text(encoding="utf-8")
    assert set(re.findall(r'^  "(extras/[^"]+)",$', source, re.M)) == cp.EXTRA_FILES


@pytest.mark.parametrize("name", ["extras/monster/texture/M90702.dds", "extras/effect/texture/outra.dds", "extras/effect/texture/MISS.dds", "extras/miss.dds"])
def test_other_images_are_refused(tmp_path, name):
    with pytest.raises(cp.PackageError):
        package(tmp_path, {"ui/BasicChar.xml": xml(), name: BLUE})


def test_only_a_ui_carries_them_and_they_are_checked(tmp_path, monkeypatch):
    with pytest.raises(cp.PackageError, match="bad_type"):
        package(tmp_path, {"ui/skillicon/E1.dds": make_dds(8, 8), NAME: BLUE}, type="icons")
    with pytest.raises(cp.PackageError, match="bad_dds"):
        package(tmp_path, {"ui/BasicChar.xml": xml(), NAME: b"MZ" + bytes(200)})
    monkeypatch.setattr(cp, "MAX_EXTRA_SIZE", 100)
    with pytest.raises(cp.PackageError, match="too_large"):
        package(tmp_path, {"ui/BasicChar.xml": xml(), NAME: BLUE})


def test_install_export_and_review(tmp_path, setup):
    game, projects = setup
    contents = package(tmp_path, {"ui/BasicChar.xml": xml(77), NAME: BLUE}, type="ui")
    project = ci.install(contents, {"id": "pkg_a"}, game_dir=game, projects_root=projects, send_to_game=True).project
    assert (game / KEY).read_bytes() == BLUE
    assert ci.local_changes(project) == []
    meta = {"name": "Minha UI", "type": "ui"}
    result = cp.export_package(project, tmp_path / "saida.zip", meta)
    assert result.extras == [NAME]
    partial = cp.export_package(project, tmp_path / "parcial.zip", {**meta, "type": "partial", "files": ["BasicChar.xml"]})
    assert partial.extras == []
    review = catalog_mod.prepare_review("v1", tmp_path / "saida.zip", game_dir=game, projects_root=projects)
    try:
        assert review.dds[NAME].changed_pixels == 64 and not review.dds[NAME].is_new
        shown = catalog_mod.render_dds_review(review, NAME)
        assert shown["new"] and shown["official"]
    finally:
        review.cleanup()


def test_update_swaps_the_images_and_keeps_a_copy_of_edits(tmp_path, setup):
    game, projects = setup
    first = package(tmp_path, {"ui/BasicChar.xml": xml(77), NAME: BLUE}, type="ui")
    project = ci.install(first, {"id": "pkg_a"}, game_dir=game, projects_root=projects, send_to_game=True).project
    (project.root / NAME).write_bytes(RED)
    second = package(tmp_path, {"ui/BasicChar.xml": xml(78)}, type="ui", version="1.1.0")
    with pytest.raises(ci.InstallError) as error:
        ci.update(project, second, {"id": "pkg_a"})
    assert error.value.details["files"] == [NAME]
    ci.update(project, second, {"id": "pkg_a"}, force=True)
    assert not (project.root / NAME).exists()
    assert (game / KEY).read_bytes() == ORIGINAL
    assert [path.read_bytes() for path in (project.history_dir / NAME).iterdir()] == [RED]


def test_wrong_size_never_reaches_the_project(tmp_path, setup):
    game, projects = setup
    contents = package(tmp_path, {"ui/BasicChar.xml": xml(77), NAME: make_dds(16, 8)}, type="ui")
    project = ci.install(contents, {"id": "pkg_a"}, game_dir=game, projects_root=projects, send_to_game=True).project
    assert game_extras.files(project) == {} and (game / KEY).read_bytes() == ORIGINAL


def test_defects_of_the_violet_ui_do_not_block_publishing(tmp_path, setup):
    game, projects = setup
    good = xml(77)
    first = good.index(b">", good.index(b"<Root_Node")) + 1
    violet = good[:first] + b'<Style Style="1" Description="Reputations & Titres" />\r\n>\r\n' + good[first:]
    with pytest.raises(cp.PackageError):
        cp.check_xml("ui/BasicChar.xml", violet)
    clean = cp.check_xml("ui/BasicChar.xml", cp.tidy_xml(violet))
    assert b'Description="Reputations + Titres"' in clean and cp.tidy_xml(good) == good
    # fora da descrição não se adivinha nada: continua recusado
    with pytest.raises(cp.PackageError):
        cp.check_xml("ui/BasicChar.xml", cp.tidy_xml(good[:first] + b'<Style WindowText="A & B" />' + good[first:]))
