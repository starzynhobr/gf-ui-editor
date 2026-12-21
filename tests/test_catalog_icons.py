"""Pacotes de ícones de skill (type=icons): exportar, validar, instalar por cima da UI e a ponte."""

from __future__ import annotations

import base64
import io
import json
import zipfile

import pytest

from gf_ui_editor import catalog_icons as ck, catalog_package as cp, game_updates, project as project_module, skill_icons
from gf_ui_editor.project import Project

from catalog_helpers import OFFICIAL, make_dds, make_game, package_bytes, write_list, write_package, xml

BLUE = b"\xe0\x40\x20\xff"
GREEN = b"\x40\xc0\x20\xff"
RED = b"\x20\x20\xe0\xff"
ICONS = {"skillicon/E4907.dds": make_dds(32, 32, RED), "skillicon/E4908.dds": make_dds(32, 32, RED)}


def icon_game(tmp_path):
    """Jogo falso com dois ícones de skill oficiais, C_Spell e T_Spell (Lampejo Real)."""
    game = make_game(tmp_path)
    for name, data in ICONS.items():
        path = game / "UI" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    write_list(game, {**OFFICIAL, **ICONS})
    (game / "data" / "db").mkdir(parents=True)
    (game / "data" / "db" / "C_Spell.ini").write_bytes(
        "|V.10|4|\r\n56858|E4907||1|\r\n56859|E4907||1|\r\n56862|E4908||1|\r\n".encode("cp950")
    )
    (game / "data" / "Translate" / "T_Spell.ini").write_bytes(
        "56858|Lampejo Real - Silêncio 1|x|\r\n56859|Lampejo Real - Silêncio 2|x|\r\n56862|Lampejo Real - Destruição 1|x|\r\n".encode("cp1252")
    )
    return game


def icon_project(tmp_path, game, name="Icones"):
    project = Project.create(name, game / "UI", game, tmp_path / "projects", include_assets=True)
    (project.ui_dir / "skillicon" / "E4907.dds").write_bytes(make_dds(32, 32, BLUE))
    return project


def refused(tmp_path, data: bytes, code: str) -> None:
    path = tmp_path / "pkg.zip"
    path.write_bytes(data)
    with pytest.raises(cp.PackageError) as info:
        cp.validate_package(path, tmp_path / "out")
    assert info.value.code == code, info.value


# ---- exportar --------------------------------------------------------------------------
def test_export_takes_only_changed_icons(tmp_path):
    game = icon_game(tmp_path)
    project = icon_project(tmp_path, game)
    (project.ui_dir / "Window.xml").write_bytes(xml(77))  # XML alterado não entra no pacote de ícones
    result = cp.export_package(project, tmp_path / "i.zip", {"name": "Icones", "type": "icons", "version": "1.0.0", "language": "pt"})
    assert result.icons == ["E4907.dds"] and result.ui_files == [] and result.texts == 0
    assert result.manifest["type"] == "icons" and result.manifest["language"] is None
    with zipfile.ZipFile(result.path) as archive:
        assert sorted(archive.namelist()) == ["manifest.json", "ui/skillicon/E4907.dds"]
    contents = cp.validate_package(result.path, tmp_path / "check")
    assert contents.icon_files == ["E4907.dds"] and contents.ui_files == []


def test_export_icons_without_assets_folder_and_other_types_skip_icons(tmp_path):
    game = icon_game(tmp_path)
    project = Project.create("Sem", game / "UI", game, tmp_path / "projects", light=True)
    with pytest.raises(cp.PackageError) as info:
        cp.export_package(project, tmp_path / "i.zip", {"name": "Sem", "type": "icons", "version": "1.0.0"})
    assert info.value.code == "empty"
    # Pasta criada à mão num projeto sem "incluir ícones": o exportar lê direto.
    (project.ui_dir / "skillicon").mkdir()
    (project.ui_dir / "skillicon" / "E4908.dds").write_bytes(make_dds(32, 32, GREEN))
    (project.ui_dir / "Window.xml").write_bytes(xml(77))
    assert cp.export_package(project, tmp_path / "i.zip", {"name": "Sem", "type": "icons", "version": "1.0.0"}).icons == ["E4908.dds"]
    partial = cp.export_package(project, tmp_path / "p.zip", {"name": "Sem", "type": "partial", "version": "1.0.0"})
    with zipfile.ZipFile(partial.path) as archive:
        assert not any("skillicon" in name for name in archive.namelist())


def test_export_icon_limit(tmp_path, monkeypatch):
    game = icon_game(tmp_path)
    project = icon_project(tmp_path, game)
    (project.ui_dir / "skillicon" / "New1.dds").write_bytes(make_dds(32, 32))
    monkeypatch.setattr(cp, "MAX_ICON_FILES", 1)
    with pytest.raises(cp.PackageError) as info:
        cp.export_package(project, tmp_path / "i.zip", {"name": "Icones", "type": "icons", "version": "1.0.0"})
    assert info.value.code == "too_many_files"


# ---- validar ---------------------------------------------------------------------------
ICON = {"ui/skillicon/E4907.dds": make_dds(32, 32, BLUE)}


def test_valid_icons_package(tmp_path):
    path = write_package(tmp_path / "i.zip", {**ICON, "ui/skillicon/Big.dds": make_dds(128, 128)}, type="icons")
    contents = cp.validate_package(path, tmp_path / "out")
    assert sorted(contents.icon_files) == ["Big.dds", "E4907.dds"]
    assert (tmp_path / "out" / "ui" / "skillicon" / "E4907.dds").read_bytes() == ICON["ui/skillicon/E4907.dds"]


@pytest.mark.parametrize(
    ("files", "kind", "code"),
    [
        ({**ICON, "ui/Window.xml": xml(1)}, "icons", "bad_type"),  # pacote de ícones com XML
        ({**ICON, "ui/New.dds": make_dds(8, 8)}, "icons", "bad_type"),  # com textura da raiz
        ({"ui/skillicon/Huge.dds": make_dds(256, 256)}, "icons", "icon_too_large"),
        ({"ui/skillicon/Wide.dds": make_dds(129, 32)}, "icons", "icon_too_large"),
        ({"ui/skillicon/sub/E1.dds": make_dds(32, 32)}, "icons", "bad_path"),  # subpasta além de skillicon
        ({"ui/skillicon/E1.png": b"x"}, "icons", "not_allowed"),
        ({"ui/itemicon/E1.dds": make_dds(32, 32)}, "icons", "bad_path"),
        ({"ui/SkillIcon/E1.dds": make_dds(32, 32)}, "icons", "bad_path"),
        ({**ICON, "ui/Window.xml": xml(1)}, "partial", "bad_type"),  # ícone em pacote de outro tipo
        (ICON, "ui", "bad_type"),
    ],
)
def test_icons_package_refused(tmp_path, files, kind, code):
    refused(tmp_path, package_bytes(files, type=kind), code)


def test_icons_package_with_texts_refused(tmp_path):
    kit = json.dumps({"language": "pt", "files": {"T_Item.ini": {"15270": {"fields": ["A", "B"]}}}}).encode()
    refused(tmp_path, package_bytes({**ICON, "texts.json": kit}, type="icons", language="pt"), "bad_type")


def test_icon_file_limit_per_type(tmp_path, monkeypatch):
    monkeypatch.setattr(cp, "MAX_FILES", 2)
    files = {f"ui/skillicon/I{i}.dds": make_dds(32, 32) for i in range(4)}
    assert len(cp.validate_package(write_package(tmp_path / "i.zip", files, type="icons"), tmp_path / "out").icon_files) == 4
    monkeypatch.setattr(cp, "MAX_ICON_FILES", 3)
    again = tmp_path / "again"
    again.mkdir()
    refused(again, package_bytes(files, type="icons"), "too_many_files")


# ---- instalar --------------------------------------------------------------------------
def contents_of(tmp_path, files: dict[str, bytes], name="Ícones", version="1.0.0", folder="c"):
    path = write_package(tmp_path / f"{folder}.zip", files, type="icons", name=name, version=version)
    return cp.validate_package(path, tmp_path / folder)


def test_install_update_remove_icons(tmp_path, monkeypatch):
    game = icon_game(tmp_path)
    root = tmp_path / "projects"
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", root)
    selected = (game / "Launcher.ini").read_bytes()
    official = (game / "UI" / "skillicon" / "E4907.dds").read_bytes()
    window = (game / "UI" / "Window.xml").read_bytes()

    contents = contents_of(tmp_path, {"ui/skillicon/E4907.dds": make_dds(32, 32, BLUE), "ui/skillicon/New.dds": make_dds(32, 32, GREEN)})
    done = ck.install(contents, {"id": "pkg_icons"}, game_dir=game)
    assert done["copied"] == 2 and not done["updated"]
    icons = game / "UI" / "skillicon"
    assert (icons / "E4907.dds").read_bytes() == make_dds(32, 32, BLUE) and (icons / "New.dds").is_file()
    # Por cima: a UI escolhida no launcher e o resto da pasta UI ficam como estavam.
    assert (game / "Launcher.ini").read_bytes() == selected and (game / "UI" / "Window.xml").read_bytes() == window
    assert ck.overlay_keys(game) == {"skillicon/e4907.dds", "skillicon/new.dds"}
    # O oficial ficou guardado: o "antes" continua aparecendo.
    before = skill_icons.official_icon(game, "E4907.dds")
    assert before is not None and before.read_bytes() == official

    # Atualizar com menos ícones: o que saiu volta ao que o jogo tinha (New.dds não existia).
    newer = contents_of(tmp_path, {"ui/skillicon/E4907.dds": make_dds(32, 32, GREEN)}, version="1.1.0", folder="d")
    assert ck.install(newer, {"id": "pkg_icons"}, game_dir=game)["updated"]
    assert (icons / "E4907.dds").read_bytes() == make_dds(32, 32, GREEN) and not (icons / "New.dds").exists()
    assert [row["version"] for row in ck.installed(game)] == ["1.1.0"]

    # Outro pacote no mesmo ícone: vale o último; remover devolve o do outro, depois o oficial.
    other = contents_of(tmp_path, {"ui/skillicon/E4907.dds": make_dds(32, 32, RED[::-1])}, name="Outro", folder="e")
    ck.install(other, {"id": "pkg_other"}, game_dir=game)
    assert (icons / "E4907.dds").read_bytes() == make_dds(32, 32, RED[::-1])
    assert ck.remove("pkg_other", game_dir=game) == 1
    assert (icons / "E4907.dds").read_bytes() == make_dds(32, 32, GREEN)
    assert ck.remove("pkg_icons", game_dir=game) == 1
    assert (icons / "E4907.dds").read_bytes() == official and ck.installed(game) == []
    with pytest.raises(ck.IconsError):
        ck.remove("pkg_icons", game_dir=game)


def test_f5_keeps_installed_icons(tmp_path, monkeypatch):
    """Projeto com "incluir ícones": o F5 não devolve o oficial por cima do pacote; ícone que o
    projeto mudou vence (como no launcher)."""
    game = icon_game(tmp_path)
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    project = Project.create("Com icones", game / "UI", game, tmp_path / "projects", include_assets=True)
    ck.install(contents_of(tmp_path, {"ui/skillicon/E4907.dds": make_dds(32, 32, BLUE), "ui/skillicon/E4908.dds": make_dds(32, 32, BLUE)}),
               {"id": "pkg_icons"}, game_dir=game)
    (project.ui_dir / "Window.xml").write_bytes(xml(5))
    (project.ui_dir / "skillicon" / "E4908.dds").write_bytes(make_dds(32, 32, GREEN))
    result = project.publish(select_in_launcher=False)
    icons = game / "UI" / "skillicon"
    assert (icons / "E4907.dds").read_bytes() == make_dds(32, 32, BLUE)  # do pacote
    assert (icons / "E4908.dds").read_bytes() == make_dds(32, 32, GREEN)  # do projeto
    assert (game / "UI" / "Window.xml").read_bytes() == xml(5) and not result.game_backups


def test_install_refuses_other_types(tmp_path):
    game = icon_game(tmp_path)
    path = write_package(tmp_path / "p.zip", {"ui/Window.xml": xml(3)})
    with pytest.raises(ck.IconsError):
        ck.install(cp.validate_package(path, tmp_path / "out"), {"id": "pkg_x"}, game_dir=game, root=tmp_path / "r")
    contents = contents_of(tmp_path, ICON)
    with pytest.raises(ck.IconsError):
        ck.install(contents, {"id": "../evil"}, game_dir=game, root=tmp_path / "r")


def test_skill_names_from_the_game(tmp_path):
    game = icon_game(tmp_path)
    names = skill_icons.skill_names(game)
    assert names == {"e4907": "Lampejo Real - Silêncio", "e4908": "Lampejo Real - Destruição"}
    assert skill_icons.skill_name(names, "E4907.dds") == "Lampejo Real - Silêncio"
    assert skill_icons.icon_data_url(game / "UI" / "skillicon" / "E4907.dds").startswith("data:image/png;base64,")
    assert skill_icons.icon_data_url(tmp_path / "missing.dds") is None


# ---- ponte -----------------------------------------------------------------------------
@pytest.fixture
def env(tmp_path, monkeypatch):
    from catalog_fake import serve
    from test_web_catalog import Api

    server, fake, _thread = serve(auto_login=True)
    monkeypatch.setenv("GF_UI_CATALOG_URL", fake.base)
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    game = icon_game(tmp_path)
    game_updates.snapshot_official_ui(game)
    yield Api(game), fake, game
    server.shutdown()
    server.server_close()


def _cover() -> str:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (1280, 768), (10, 20, 30)).save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def test_bridge_icons_flow(env, monkeypatch):
    api, fake, game = env
    listing = api.catalog_list({"type": "icons"})
    assert [item["id"] for item in listing["items"]] == ["pkg_sample_icons"]
    detail = api.catalog_detail("pkg_sample_icons")
    assert detail["changes"]["icons"] == 2 and detail["files"]["icons"] == ["E4907.dds", "E4908.dds"]

    # Detalhe: o "antes" vem do jogo; o "depois" só depois de baixar para ver.
    images = api.catalog_icon_images(["E4907.dds", "../x.dds", "E4908.dds"], "game")
    assert [item["name"] for item in images] == ["E4907.dds", "E4908.dds"]
    assert images[0]["skill"] == "Lampejo Real - Silêncio" and images[0]["before"] and images[0]["after"] is None
    assert api.catalog_icon_preview("pkg_sample_icons") == {"ok": True, "icons": ["E4907.dds", "E4908.dds"]}
    assert all(item["after"] for item in api.catalog_icon_images(["E4907.dds", "E4908.dds"], "package:pkg_sample_icons"))
    assert api.catalog_icon_preview("pkg_sample_ui")["error"] == "icons_not_icons"

    assert api.catalog_install("pkg_sample_icons", "edit") == {"error": "icons_no_project"}
    result = api.catalog_install("pkg_sample_icons", "install")
    assert result["ok"] and result["icons"] and result["count"] == 2 and api._project is None
    assert (game / "UI" / "skillicon" / "E4907.dds").read_bytes() != ICONS["skillicon/E4907.dds"]
    rows = api.catalog_installed()["items"]
    assert rows == [{**rows[0], "root": "icons:pkg_sample_icons", "type": "icons", "count": 2, "update": None, "removed": False}]
    assert api.catalog_detail("pkg_sample_icons")["installed"][0]["type"] == "icons"

    fake.add_package({"name": "Ícones de Exemplo", "type": "icons", "version": "1.1.0"},
                     {"ui/skillicon/E4907.dds": make_dds(32, 32, GREEN)}, package_id="pkg_sample_icons")
    assert api.catalog_installed()["items"][0]["update"] == {"version": "1.1.0"}
    assert api.catalog_update("icons:pkg_sample_icons")["version"] == "1.1.0"
    assert (game / "UI" / "skillicon" / "E4908.dds").read_bytes() == ICONS["skillicon/E4908.dds"]
    assert api.catalog_remove_icons("pkg_sample_icons") == {"ok": True, "restored": 1}
    assert (game / "UI" / "skillicon" / "E4907.dds").read_bytes() == ICONS["skillicon/E4907.dds"]
    assert api.catalog_installed()["items"] == []


def test_bridge_submit_icons(env):
    api, fake, game = env
    api.catalog_login()
    api._catalog_login_thread.join(10)
    api.create_project({"name": "Meus Icones", "source": str(game / "UI"), "game_dir": str(game), "include_assets": True})
    project = api._project
    assert project.include_assets
    (project.ui_dir / "skillicon" / "E4907.dds").write_bytes(make_dds(32, 32, BLUE))
    info = api.catalog_submit_info()
    assert info["icons"] == ["E4907.dds"] and info["icon_skills"] == {"E4907.dds": "Lampejo Real - Silêncio"}
    assert info["xml"] == [] and info["dds"] == [] and info["skipped"] == []
    pair = api.catalog_icon_images(info["icons"], "project")[0]
    assert pair["before"] and pair["after"] and pair["before"] != pair["after"]
    form = {"name": "Meus Icones", "type": "icons", "version": "1.0.0", "terms": True}
    result = api.catalog_submit(form, _cover(), [])
    assert result["ok"]
    sent = fake.submissions[result["submission_id"]]["manifest"]
    assert sent["type"] == "icons" and [entry["path"] for entry in sent["files"]] == ["ui/skillicon/E4907.dds"]
