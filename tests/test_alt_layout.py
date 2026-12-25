"""A segunda versão de uma UI (HP e MP embaixo) no envio ao catálogo."""

from __future__ import annotations

from pathlib import Path
import zipfile

import pytest

from gf_ui_editor import alt_layout, catalog_install, catalog_package, components, multi_resolution, plates, catalog_submit, project as project_module, ui_health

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
    assert ready.catalog_submit_info()["bottom"] == {"available": True, "model": "faixa", "layout": "top", "paired": False}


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


def _plate_text(project) -> bytes:
    return project.resolve("BasicChar.xml").read_bytes()


def test_one_project_keeps_both_plates_and_sends_them(ready, monkeypatch):
    project = ready._project
    above = _plate_text(project)
    assert plates.current(project) == "top" and plates.stored(project, "bottom") is None
    # Importar uma placa de baixo não joga fora a de cima.
    components.apply(project, components.from_model(project, "bottom", "duelo"))
    assert plates.current(project) == "bottom" and plates.stored(project, "top") is not None
    assert ready.components_list("plate")["saved"] == "top"
    edited = _plate_text(project).replace(b"</Root_Node>", b"<!-- editada --></Root_Node>")
    project.resolve("BasicChar.xml").write_bytes(edited)

    result = ready.catalog_switch_layout(str(project.root), "top")
    assert result["ok"] and result["backup"]
    project = ready._project
    assert plates.current(project) == "top" and _plate_text(project) == above
    assert plates.stored(project, "top") is None  # a que vale não fica repetida
    assert not multi_resolution.ResolutionStore(project.root).load().layout

    info = ready.catalog_submit_info()
    assert info["bottom"]["layout"] == "top" and info["bottom"]["paired"]
    before = _files(project.root)
    result, sent = _send(ready, monkeypatch, {"pair": True})
    assert result["ok"] and result["bottom_error"] is None
    top, bottom = (item["manifest"] for item in sent)
    assert "layout" not in top and bottom["layout"] == "bottom" and bottom["name"] == "MeuTema HP embaixo"
    assert "ui/uiobj-placa-b-duelo.dds" in [entry["path"] for entry in bottom["files"]]
    assert _files(project.root) == before

    assert ready.catalog_switch_layout(str(project.root), "bottom")["ok"]
    assert b"editada" in _plate_text(ready._project)  # com o que a pessoa mudou nela
    _result, again = _send(ready, monkeypatch, {"pair": True})
    # Do outro lado sai o mesmo par, cada um no seu lugar.
    for one, two in zip(sent, again):
        assert one["manifest"].get("layout") == two["manifest"].get("layout")
        assert {e["path"]: e["sha256"] for e in one["manifest"]["files"] if e["path"].endswith("BasicChar.xml")} == \
            {e["path"]: e["sha256"] for e in two["manifest"]["files"] if e["path"].endswith("BasicChar.xml")}


def test_catalog_ui_is_one_project_in_both_layouts(ready, env, tmp_path):  # noqa: F811
    api, fake, _game = env
    source = api._project
    top = tmp_path / "top.zip"
    meta = {"name": "Neon", "type": "ui", "version": "1.0.0"}
    catalog_package.export_package(source, top, meta)
    low = tmp_path / "low.zip"
    with alt_layout.project_with_plate_below(source, "duelo") as below:
        catalog_package.export_package(below, low, {**meta, "name": "Neon HP embaixo", "layout": "bottom"})
    fake.add_zip(top.read_bytes(), package_id="pkg_neon_top")
    fake.add_zip(low.read_bytes(), package_id="pkg_neon_low", variant_of="pkg_neon_top", layout="bottom")
    layouts = [{"layout": "top", "id": "pkg_neon_top"}, {"layout": "bottom", "id": "pkg_neon_low"}]
    for package in ("pkg_neon_top", "pkg_neon_low"):
        fake.packages[package]["layouts"] = layouts

    result = api.catalog_install("pkg_neon_low", "edit")
    assert result["ok"] and result["name"] == "Neon"  # a UI, não "Neon HP embaixo"
    root = api._project.root
    row, = api.catalog_detail("pkg_neon_top")["installed"]
    assert row["layout"] == "bottom" and row["root"] == str(root)
    assert catalog_install.origin(root)["family"] == "pkg_neon_top"

    downloads = fake.packages["pkg_neon_top"]["stats"]["downloads"]
    assert api.catalog_switch_layout(str(root), "top", "pkg_neon_top")["ok"]
    assert plates.current(api._project) == "top" and api._project.root == root
    origin = catalog_install.origin(root)
    assert origin["package_id"] == "pkg_neon_top" and origin["family"] == "pkg_neon_top"
    assert "uiobj-placa-b-duelo.dds" not in origin["files"] and not (root / "ui" / "uiobj-placa-b-duelo.dds").exists()
    assert not any("/" in name for name in origin["files"])  # as cópias por resolução saíram com a placa de baixo
    assert catalog_install.local_changes(api._project) == []  # trocar não é editar
    assert fake.packages["pkg_neon_top"]["stats"]["downloads"] == downloads
    # De volta sem internet: a de baixo ficou guardada.
    fake.removed.add("pkg_neon_low")
    assert api.catalog_switch_layout(str(root), "bottom", "pkg_neon_low")["ok"]
    assert plates.current(api._project) == "bottom" and catalog_install.origin(root)["package_id"] == "pkg_neon_low"
    assert catalog_install.local_changes(api._project) == []
    assert api.catalog_switch_layout(str(root), "lado")["error"] == "no_other_layout"
