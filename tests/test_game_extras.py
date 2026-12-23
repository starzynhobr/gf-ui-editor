"""Extras do jogo: números de dano ficam fora da pasta UI e vão e voltam sem perder o original."""
from __future__ import annotations

from pathlib import Path
import zipfile

from PIL import Image
import pytest

from gf_ui_editor import game_extras, project as project_module
from gf_ui_editor.project import Project

KEY = "effect/texture/algorism.dds"


def _png(path: Path, color: tuple[int, int, int, int], size: tuple[int, int] = (16, 8)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", size, color).save(path)
    return path


@pytest.fixture
def game(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    game = tmp_path / "game"
    for name in ("UI/T.xml", KEY):
        (game / name).parent.mkdir(parents=True, exist_ok=True)
    (game / "UI/T.xml").write_bytes(b"<Root_Node/>")
    Image.new("RGBA", (16, 8), (255, 255, 255, 255)).save(game / KEY)
    return game


def _project(game: Path, name: str) -> Project:
    return Project.create(name, game / "UI", game, projects_root=project_module.PROJECTS_ROOT, include_assets=True)


def test_extra_goes_to_the_game_and_the_original_returns_with_another_project(game: Path, tmp_path: Path) -> None:
    original = (game / KEY).read_bytes()
    mine, other = _project(game, "Forja"), _project(game, "Outra")
    source = _png(tmp_path / "novo.png", (255, 120, 0, 255))
    game_extras.add(mine, KEY, source)
    assert source.is_file()  # a imagem da pessoa é copiada, não movida
    assert [(item.edited, item.in_game) for item in game_extras.listing(mine) if item.key == KEY] == [(True, False)]

    assert game_extras.send(mine) == 1
    assert (mine.root / "extras" / KEY).is_file()
    assert Image.open(game / KEY).convert("RGBA").getpixel((3, 3)) == (255, 120, 0, 255)
    assert game_extras.send(mine) == 0
    assert game_extras.original(game, KEY).read_bytes() == original

    # segunda edição: o original guardado continua sendo o do jogo
    game_extras.add(mine, KEY, _png(tmp_path / "novo2.png", (0, 0, 255, 255)))
    assert game_extras.send(mine) == 1
    assert game_extras.send(other) == 1
    assert (game / KEY).read_bytes() == original
    assert game_extras.send(other) == 0


def test_file_changed_outside_becomes_the_new_original(game: Path, tmp_path: Path) -> None:
    mine, other = _project(game, "Forja"), _project(game, "Outra")
    game_extras.add(mine, KEY, _png(tmp_path / "novo.png", (255, 120, 0, 255)))
    game_extras.send(mine)
    Image.new("RGBA", (16, 8), (9, 9, 9, 255)).save(game / KEY)  # atualização do launcher
    updated = (game / KEY).read_bytes()
    assert game_extras.send(other) == 0
    assert (game / KEY).read_bytes() == updated
    game_extras.send(mine)
    game_extras.send(other)
    assert (game / KEY).read_bytes() == updated


def test_extra_must_match_the_game_size_and_list(game: Path, tmp_path: Path) -> None:
    mine = _project(game, "Forja")
    with pytest.raises(ValueError, match="size:16x8"):
        game_extras.add(mine, KEY, _png(tmp_path / "grande.png", (1, 2, 3, 255), (32, 8)))
    with pytest.raises(ValueError):
        game_extras.add(mine, "effect/texture/../../x.dds", _png(tmp_path / "x.png", (1, 2, 3, 255)))
    assert not (mine.root / "extras").exists()


def test_extras_travel_in_the_zip_and_come_back_on_import(game: Path, tmp_path: Path) -> None:
    mine = _project(game, "Forja")
    (mine.ui_dir / "T.xml").write_bytes(b"<Root_Node></Root_Node>")
    game_extras.add(mine, KEY, _png(tmp_path / "novo.png", (255, 120, 0, 255)))
    archive = mine.export_zip(tmp_path / "forja.zip")
    with zipfile.ZipFile(archive, "a") as extra:
        extra.writestr("Forja/extras/effect/texture/miss.dds", b"nada")  # imagem inválida: ignorada
        extra.writestr("Forja/extras/effect/texture/outro.dds", b"nada")  # fora da lista: ignorado
    copy = project_module.create_from_source("Recebida", archive, game, projects_root=project_module.PROJECTS_ROOT)
    assert [path.as_posix() for path in copy.files()] == ["T.xml"]
    assert (copy.root / "extras" / KEY).read_bytes() == (mine.root / "extras" / KEY).read_bytes()
    assert set(game_extras.files(copy)) == {f"extras/{KEY}"}
