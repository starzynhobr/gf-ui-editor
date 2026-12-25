"""Projetos menores com a compressão do Windows: o conteúdo e as datas não mudam."""

import os
from pathlib import Path
import sys

import pytest

from gf_ui_editor import disk_space, home

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="compressão do NTFS")


def _project(root: Path) -> dict[Path, tuple[bytes, int]]:
    for name, size in (("ui/main.dds", 900_000), ("ui/sub/a.dds", 300_000), (".history/main.dds/1.dds", 400_000)):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x10\x20\x30\xff" * (size // 4))
    (root / "project.db").write_bytes(b"banco" * 1000)
    return {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in root.rglob("*") if path.is_file()}


def test_compress_keeps_content_and_frees_space(tmp_path: Path) -> None:
    before = _project(tmp_path)
    logical = sum(len(data) for data, _ in before.values())
    assert home.project_disk_size(tmp_path) == logical
    if not disk_space.compress_project(tmp_path):
        pytest.skip("disco sem compressão NTFS")
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in before} == before
    assert home.project_disk_size(tmp_path) < logical / 4
    assert not disk_space.is_compressed(tmp_path / "project.db")
    assert not disk_space.compress_project(tmp_path)  # já está: não repete
    new = tmp_path / "ui" / "sub" / "novo.dds"
    new.write_bytes(b"\0" * 200_000)
    assert disk_space.is_compressed(new)


def test_what_leaves_the_project_is_a_normal_file(tmp_path: Path) -> None:
    import shutil

    _project(tmp_path / "p")
    if not disk_space.compress_project(tmp_path / "p"):
        pytest.skip("disco sem compressão NTFS")
    game = tmp_path / "jogo"
    game.mkdir()
    shutil.copy2(tmp_path / "p" / "ui" / "main.dds", game / "main.dds")
    assert not disk_space.is_compressed(game / "main.dds")
    assert (game / "main.dds").read_bytes() == (tmp_path / "p" / "ui" / "main.dds").read_bytes()


def test_unpublished_check_reads_each_file_once(tmp_path: Path, monkeypatch) -> None:
    from gf_ui_editor.project import Project

    source, game = tmp_path / "src", tmp_path / "jogo"
    source.mkdir(), (game / "UI").mkdir(parents=True)
    (source / "main.dds").write_bytes(b"original")
    project = Project.create("P", source, game, projects_root=tmp_path / "projetos")
    mine, sent = project.ui_dir / "main.dds", game / "UI" / "main.dds"
    mine.write_bytes(b"editado!")
    sent.write_bytes(b"editado!")
    reads: list[Path] = []
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: (reads.append(self), real(self))[1])
    assert project.unpublished_files() == set()
    first = len(reads)
    project.invalidate_changes()
    assert project.unpublished_files() == set() and len(reads) == first
    sent.write_bytes(b"outro ok")  # mesmo tamanho, outro conteúdo
    os.utime(sent, ns=(1, 1))
    project.invalidate_changes()
    assert project.unpublished_files() == {"main.dds"}
    sent.unlink()
    project.invalidate_changes()
    assert project.unpublished_files() == {"main.dds"}
