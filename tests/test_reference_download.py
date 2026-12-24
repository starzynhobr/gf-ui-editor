"""Download das UIs de referência, com o site do jogo trocado por um dicionário."""
from __future__ import annotations

import io
from pathlib import Path
import urllib.error
import urllib.request
import zipfile
import zlib

import numpy as np
import pytest

from gf_ui_editor import family_base, game_updates, project as project_module, reference_download as download, theme_engine

REAL_GET, REAL_BUNDLED = download._get, download.BUNDLED
FULL = f"{download.SITE}/assets/downloads/launcher_files/full/UI"
DEFAULT, VIOLET = f"{download.SITE}/UIs/ui-default.zip", f"{download.SITE}/UIs/ui-violet.zip"


def _zip(files: dict[str, bytes]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as package:
        for name, content in files.items():
            package.writestr(name, content)
    return data.getvalue()


def _violet(tmp_path: Path, color=(0x53, 0x24, 0x86), text: bytes = b"<a/>") -> bytes:
    path = tmp_path / "v.dds"
    pixels = np.full((40, 60, 4), (*color, 255), np.uint8)
    theme_engine.write_dds_bgra(path, theme_engine.make_bgra32_dds_header(60, 40), pixels, compress_large=False)
    files = {f"ui-violet/W{i}.xml": text for i in range(220)}
    return _zip({**files, "ui-violet/uiobj02.dds": path.read_bytes(), "ui-violet/map/m1.dds": b"x", "ui-violet/nota.exe": b"x"})


@pytest.fixture
def site(monkeypatch, tmp_path: Path) -> dict[str, bytes]:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    pages: dict[str, bytes] = {}
    pages_asked: list[str] = []

    def get(url: str, limit: int, etag: str = ""):
        pages_asked.append(url)
        if url not in pages:
            raise download.NotOnSite("HTTP 404")
        tag = f"{zlib.crc32(pages[url]):x}"
        return None if etag == tag else (pages[url], tag)

    monkeypatch.setattr(download, "_get", get)
    get.asked = pages_asked
    return pages


def _game(tmp_path: Path, files: dict[str, bytes]) -> Path:
    game = tmp_path / "game"
    (game / "UI").mkdir(parents=True, exist_ok=True)
    lines = [f"UI\\{name}|{len(data)}|{zlib.crc32(data):08X}|1|0|" for name, data in files.items()]
    (game / "GameDataFileList.txt").write_text("\r\n".join(lines), encoding="latin-1")
    return game


def test_new_user_gets_the_official_ui_without_the_launcher(site, tmp_path: Path) -> None:
    files = {f"W{i}.xml": f"<w{i}/>".encode() for i in range(100)}
    game = _game(tmp_path, {**files, "Velho.xml": b"<velho/>"})
    site[DEFAULT] = _zip({f"ui-default/{name}": data for name, data in files.items() if name != "W3.xml"} | {"ui-default/W3.xml": b"<outra versao/>"})
    site[f"{FULL}/W3.xml.zip"] = _zip({"W3.xml": files["W3.xml"]})
    assert not game_updates.reference_ready(game)
    assert download.fetch_official(game)
    assert game_updates.cached_count(game) == (100, 101) and game_updates.reference_ready(game)
    assert not list((game / "UI").iterdir())  # nada na pasta do jogo

    asked = download._get.asked
    asked.clear()
    assert not download.fetch_official(game) and not asked  # o que o site não tem não é pedido de novo

    files["W5.xml"] = b"<w5 novo='1'/>"  # atualização do jogo: só o arquivo que mudou
    game = _game(tmp_path, {**files, "Velho.xml": b"<velho/>"})
    site[f"{FULL}/W5.xml.zip"] = _zip({"W5.xml": files["W5.xml"]})
    assert download.fetch_official(game) and asked == [f"{FULL}/W5.xml.zip"]


def test_file_with_another_content_is_refused(site, tmp_path: Path) -> None:
    game = _game(tmp_path, {"A.xml": b"<certo/>"})
    site[f"{FULL}/A.xml.zip"] = _zip({"A.xml": b"<troca/>"})
    assert not download.fetch_official(game) and game_updates.cached_count(game) == (0, 1)


def test_violet_replaces_an_overwritten_base_and_only_then(site, tmp_path: Path) -> None:
    base = project_module.PROJECTS_ROOT / family_base.THEME_BASE
    base.mkdir(parents=True)
    (base / "sobra.dds").write_bytes(b"de outra UI")
    site[VIOLET] = _violet(tmp_path)
    assert download.fetch_violet()
    assert theme_engine.modern_base_ready() and not (base / "sobra.dds").exists()
    assert {path.suffix for path in base.iterdir()} == {".xml", ".dds"} and family_base.base_folder().name == "violet"
    assert not download.fetch_violet()  # conferido há pouco
    download._save_state(violet_checked=0)
    assert not download.fetch_violet()  # igual ao do site

    site[VIOLET] = _violet(tmp_path, (160, 60, 90))
    download._save_state(violet_checked=0)
    with pytest.raises(download.DownloadError):
        download.fetch_violet()
    assert theme_engine.modern_base_ready()  # a boa continua
    assert [path.name for path in base.parent.iterdir()] == ["ui-violet"]


def test_offline_is_reported_and_changes_nothing(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    game = _game(tmp_path, {"A.xml": b"<a/>"})
    assert download.needed(game)
    with pytest.raises(download.DownloadError):
        download.ensure(game)
    assert not download.busy()
    assert download.problem().startswith("DownloadError")


def test_system_curl_covers_a_certificate_python_does_not_know(monkeypatch) -> None:
    def refuse(*_args, **_kwargs):
        raise urllib.error.URLError("CERTIFICATE_VERIFY_FAILED")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    monkeypatch.setattr(download, "_get_with_curl", lambda url, limit: b"pacote")
    assert REAL_GET(VIOLET, 100) == (b"pacote", "")
    monkeypatch.setattr(download, "_get_with_curl", lambda url, limit: None)
    with pytest.raises(download.DownloadError, match="CERTIFICATE_VERIFY_FAILED"):
        REAL_GET(VIOLET, 100)


def test_bundled_copy_works_without_internet(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    files = {f"W{i}.xml": f"<w{i}/>".encode() for i in range(20)}
    game = _game(tmp_path, files)
    monkeypatch.setattr(download, "BUNDLED", tmp_path)
    (tmp_path / "ui-violet.zip").write_bytes(_violet(tmp_path))
    (tmp_path / "ui-default.zip").write_bytes(_zip({**files, "W3.xml": b"<outra versao/>"}))
    assert download.needed(game) and download.seed(game) and not download.needed(game)
    assert game_updates.cached_count(game) == (19, 20)  # o que não confere com este jogo fica de fora
    assert family_base.base_folder().name == "violet" and not list((game / "UI").iterdir())
    assert not download.seed(game)


def test_site_version_only_replaces_the_bundled_one_if_the_plan_is_the_same(site, monkeypatch, tmp_path: Path) -> None:
    def xml(left: int, extra: bytes = b"") -> bytes:
        return b''.join(
            b'<BaseWndProperty WindowID="%d"><BackGroundMap BGmap="main.dds"><NorUV NorUVLeft="%d" NorUVTop="0" NorUVWidth="9" NorUVHeight="9">' % (i, left + i)
            for i in range(5)
        ) + extra

    monkeypatch.setattr(download, "BUNDLED", tmp_path)
    (tmp_path / "ui-violet.zip").write_bytes(_violet(tmp_path, text=xml(0)))
    assert download.seed(None)
    base = theme_engine.modern_base_dir()
    site[VIOLET] = _violet(tmp_path, text=xml(50))
    assert not download.fetch_violet(force=True) and (base / "W1.xml").read_bytes() == xml(0)
    site[VIOLET] = _violet(tmp_path, text=xml(0, b"<novo/>"))
    assert download.fetch_violet(force=True) and (base / "W1.xml").read_bytes() == xml(0, b"<novo/>")


def test_the_real_bundled_files_are_the_violet_ui(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(download, "BUNDLED", REAL_BUNDLED)
    assert download.seed(None) and theme_engine.modern_base_ready()
    assert {"SelfEquipment.xml", "FamilyTreeWnd.xml", "uiobj-charsheet.dds"} <= {path.name for path in theme_engine.modern_base_dir().iterdir()}
    assert len(zipfile.ZipFile(REAL_BUNDLED / "ui-default.zip").namelist()) > 300
