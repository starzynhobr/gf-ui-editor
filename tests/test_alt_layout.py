"""A segunda versão de uma UI (HP e MP embaixo) no envio ao catálogo."""

from __future__ import annotations

from pathlib import Path
import zipfile

import pytest

from gf_ui_editor import alt_layout, catalog_package, catalog_submit, project as project_module, ui_health

from test_web_catalog import _cover, env  # noqa: F401  (fixture)

ASSET = Path(alt_layout.__file__).parent / "assets" / "ui-violet.zip"


def _plate(ui: Path) -> None:
    with zipfile.ZipFile(ASSET) as archive:
        for name in archive.namelist():
            if name.rsplit("/", 1)[-1].lower() in ("basicchar.xml", "main.dds"):
                (ui / name.rsplit("/", 1)[-1]).write_bytes(archive.read(name))


@pytest.fixture
def ready(env):  # noqa: F811
    api, fake, game = env
    api.create_project({"name": "MeuTema", "source": str(game / "UI"), "game_dir": str(game), "light": True})
    _plate(api._project.ui_dir)
    api._project.files(refresh=True)
    fake.sessions["tok"] = fake.user
    api._catalog().tokens.set("tok")
    return api


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "ui").rglob("*") if p.is_file()}


def _send(api, monkeypatch, form=None, rows=(), fail_second=False):
    sent = []

    def submit(_client, prepared, cover, shots, **kwargs):
        if fail_second and sent:
            raise catalog_submit.SubmitError("package_too_large")
        sent.append({"manifest": prepared.export.manifest, "cover": cover, "shots": shots, **kwargs})
        return {"submission_id": f"ver_{len(sent)}", "package_id": kwargs["package_id"] or f"pkg_new{len(sent)}", "status": "queued"}

    monkeypatch.setattr(catalog_submit, "submit", submit)
    monkeypatch.setattr(type(api._catalog()), "my_packages", lambda self: {"items": list(rows)})
    real = catalog_submit.cover_from_png
    monkeypatch.setattr(catalog_submit, "cover_from_png", lambda png: real(png) if len(png) > 2000 else png)
    result = api.catalog_submit(
        {"name": "MeuTema", "type": "ui", "version": "1.0.0", "terms": True, "bottom_model": "faixa", **(form or {})}, _cover(), [],
    )
    return result, sent


def test_one_send_makes_both_versions(ready, monkeypatch):
    before = _files(ready._project.root)
    result, sent = _send(ready, monkeypatch)
    assert result["ok"] and result["package_id"] == "pkg_new1" and result["bottom_error"] is None
    top, bottom = sent
    assert "layout" not in top["manifest"] and bottom["manifest"]["layout"] == "bottom"
    assert bottom["variant_of"] == "pkg_new1" and bottom["package_id"] is None
    assert bottom["manifest"]["version"] == top["manifest"]["version"]
    assert bottom["manifest"]["folder"] != top["manifest"]["folder"]
    assert bottom["cover"].size == (1280, 768) and len(bottom["shots"]) == 1
    names = [entry["path"] for entry in bottom["manifest"]["files"]]
    assert "ui/uiobj-placa-b-faixa.dds" in names and sum(name.endswith("/BasicChar.xml") and name.count("/") == 2 for name in names) > 10
    # O projeto não muda, e a cópia de trabalho some.
    assert _files(ready._project.root) == before
    assert not list(ready._project.root.parent.glob(f"{project_module.TEMP_PREFIX}*"))
    assert ready.catalog_submit_info()["bottom"] == {"available": True, "model": "faixa"}


def test_update_reuses_the_existing_bottom_package(ready, monkeypatch):
    rows = [{"id": "pkg_low", "family": "pkg_main", "layout": "bottom", "status": "approved", "package_status": "active"}]
    _result, sent = _send(ready, monkeypatch, {"package_id": "pkg_main", "version": "1.0.1"}, rows)
    assert sent[1]["package_id"] == "pkg_low" and sent[1]["variant_of"] is None


def test_without_the_option_only_one_goes(ready, monkeypatch):
    result, sent = _send(ready, monkeypatch, {"bottom_model": None})
    assert result["ok"] and len(sent) == 1


def test_failure_in_the_second_keeps_the_first(ready, monkeypatch):
    result, sent = _send(ready, monkeypatch, fail_second=True)
    assert result["ok"] and len(sent) == 1 and result["bottom_error"]["error"]


def test_plate_goes_down_and_photo_shows_it(ready):
    project = ready._project
    assert alt_layout.available(project)
    with alt_layout.project_with_plate_below(project, "faixa") as below:
        assert not alt_layout.available(below)
        text = (below.ui_dir / "BasicChar.xml").read_bytes().decode("latin-1")
        assert {c.window_id: c for c in ui_health._controls(text)}["5100"].rect[1] > 300
        assert alt_layout.photo(below) != alt_layout.photo(project)
        assert project_module.list_projects(project.root.parent) == [project.root]


def test_manifest_layout_is_checked():
    base = {"format": catalog_package.FORMAT, "name": "X", "type": "ui", "version": "1.0.0", "files": [], "folder": "X"}
    for bad in ({"layout": "lado"}, {"layout": "bottom", "type": "partial"}):
        with pytest.raises(catalog_package.PackageError) as error:
            catalog_package.check_manifest({**base, **bad})
        assert error.value.detail == "layout"
