"""Ponte do catálogo (web_api/catalog.py) contra o servidor falso, sem janela."""

from __future__ import annotations

import base64
import io

import pytest

from gf_ui_editor import game_updates, project as project_module
from gf_ui_editor.web_api import catalog as web_catalog
from gf_ui_editor.web_shell import WebApi

from catalog_helpers import make_game, xml  # põe harness/ no caminho
from catalog_fake import serve


class Api(WebApi):
    def __init__(self, game, answers=None):
        super().__init__("pt_BR", False, default_ui_directory=game / "UI", xml=None)
        self.events: list[tuple[str, object]] = []
        self.answers = list(answers or [])
        self._dialogs = lambda *args: self.answers.pop(0) if self.answers else None
        self._prefs.game_dir = str(game)
        self._prefs.catalog_preview = True  # catálogo dormente: a prévia local liga

    def _emit(self, event, payload=None):
        self.events.append((event, payload))


@pytest.fixture
def env(tmp_path, monkeypatch):
    server, fake, _thread = serve(auto_login=True)
    monkeypatch.setenv("GF_UI_CATALOG_URL", fake.base)
    projects = tmp_path / "projects"
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", projects)
    game = make_game(tmp_path)
    game_updates.snapshot_official_ui(game)
    yield Api(game), fake, game
    server.shutdown()
    server.server_close()


def test_browse_install_and_update(env):
    api, fake, game = env
    state = api.catalog_state()
    assert state["base"] == fake.base and state["game_language"] == "pt" and not state["logged_in"]
    listing = api.catalog_list({"sort": "recent"})
    assert {item["id"] for item in listing["items"]} == {"pkg_sample_ui", "pkg_sample_texts", "pkg_sample_icons"}
    assert all(item["cover_url"].startswith(state["files_base"]) for item in listing["items"])
    detail = api.catalog_detail("pkg_sample_ui")
    assert detail["description"].endswith("<b>HTML aparece como texto</b>.") and detail["installed"] == []
    assert api.catalog_detail("pkg_nope") == {"error": "not_found", "message": "not_found", "status": 404}

    result = api.catalog_install("pkg_sample_ui", "install")
    assert result["ok"] and result["published"] and result["state"]["project"]["name"] == "Janela de Exemplo"
    assert (game / "UI" / "FakeSample.xml").is_file()
    assert [step for event, step in api.events if event == "catalog_step"][:3] == [
        {"step": "download"}, {"step": "validate"}, {"step": "install"},
    ]
    assert api.catalog_detail("pkg_sample_ui")["installed"][0]["version"] == "1.0.0"
    installed = api.catalog_installed()
    assert installed["items"][0]["update"] is None and not installed["offline"]

    # Versão nova no catálogo e o pacote de textos "removido".
    newer = fake.add_package(
        {"name": "Janela de Exemplo", "type": "partial", "version": "1.1.0"},
        {"ui/FakeSample.xml": xml(5, "FakeSample.dds")}, package_id="pkg_sample_ui",
    )
    assert newer["version"] == "1.1.0"
    row = api.catalog_installed()["items"][0]
    assert row["update"] == {"version": "1.1.0"}
    answer = api.catalog_update(row["root"])
    assert answer["ok"] and answer["version"] == "1.1.0" and answer["backup"]
    assert (game / "UI" / "FakeSample.xml").read_bytes() == xml(5, "FakeSample.dds")
    fake.removed.add("pkg_sample_ui")
    assert api.catalog_installed()["items"][0]["removed"] is True


def test_tampered_download_is_refused(env):
    api, fake, game = env
    package = fake.packages["pkg_sample_ui"]
    data, kind = fake.blobs[package["_key"]]
    fake.blobs[package["_key"]] = (data[:-1] + bytes([data[-1] ^ 1]), kind)
    assert api.catalog_install("pkg_sample_ui")["error"] == "package_hash_mismatch"
    assert not (game / "UICustom").exists()


def test_text_kit_in_another_language(env):
    api, fake, game = env
    (game / "Launcher.ini").write_text("[Config]\nUI=padrao\nLanguage=en\n", encoding="ascii")
    answer = api.catalog_install("pkg_sample_texts")
    assert answer == {"error": "language_mismatch", "details": {"kit": "pt", "game": "en"}}


def test_no_game(tmp_path, monkeypatch):
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    api = Api(tmp_path / "nogame")
    api._prefs.game_dir = ""
    api._default_ui_directory = tmp_path / "nogame" / "UI"
    assert api.catalog_install("pkg_x") == {"error": "game_required"}


def _cover() -> str:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (1280, 768), (9, 9, 9)).save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def test_login_and_submit(env, tmp_path, monkeypatch):
    api, fake, game = env
    opened = []
    monkeypatch.setattr("gf_ui_editor.desktop.open_url", opened.append)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    assert api.catalog_login() == {"status": "pending"}
    api._catalog_login_thread.join(10)
    assert opened and ("catalog_login", {"status": "ok", "user": {"id": "usr_fake", "name": "Pessoa de Teste", "avatar_url": None, "role": "user"}}) in api.events
    assert api.catalog_state()["user"]["name"] == "Pessoa de Teste"

    api.create_project({"name": "Minha", "source": str(game / "UI"), "game_dir": str(game), "light": True})
    project = api._project
    (project.ui_dir / "Window.xml").write_bytes(xml(42))
    info = api.catalog_submit_info()
    assert info["xml"] == ["Window.xml"] and info["dds"] == [] and info["texts"] == 0
    assert info["cover_default"] == ["Window.xml"] and info["cover_files"][-1] == "Window.xml"
    assert info["text_files"] == {} and info["text_samples"] == []
    scenes = api.catalog_cover_scenes(info["xml"])
    assert scenes and scenes[0]["name"] == "Window.xml"
    assert api.catalog_cover_scenes(["../Window.xml", "sub\\x.xml", 3]) == []
    from PIL import Image

    shot = tmp_path / "shot.png"
    Image.new("RGB", (1600, 900), (1, 200, 3)).save(shot)
    api.answers = [str(shot)]
    picked = api.catalog_pick_screenshot()
    assert picked["thumb"].startswith("data:image/jpeg;base64,")
    full = api.catalog_screenshot_image(picked["token"])
    assert full.startswith(("data:image/webp;base64,", "data:image/jpeg;base64,")) and len(full) > len(picked["thumb"])
    assert api.catalog_screenshot_image("nope") is None
    form = {"name": "Minha", "type": "partial", "version": "1.0.0", "summary": "s", "terms": True}
    assert api.catalog_submit({**form, "terms": False}, _cover(), [picked["token"]])["error"] == "submit_terms"
    assert api.catalog_submit(form, "data:image/svg+xml;base64,AAAA", [])["error"] == "submit_bad_cover"
    result = api.catalog_submit(form, _cover(), [picked["token"]])
    assert result["ok"] and result["status"] == "queued"
    assert api.catalog_my_packages()["items"][0]["status"] == "queued"
    api.catalog_logout()
    assert not api.catalog_state()["logged_in"]


def test_external_links_only_https(env, monkeypatch):
    api, _fake, _game = env
    opened = []
    monkeypatch.setattr("gf_ui_editor.desktop.open_url", opened.append)
    api.catalog_open_link("https://discord.gg/x")
    for bad in ("javascript:alert(1)", "file:///C:/Windows", "http://x.com"):
        with pytest.raises(ValueError):
            api.catalog_open_link(bad)
    assert opened == ["https://discord.gg/x"]


def test_cover_default_prefers_good_windows():
    from gf_ui_editor.web_api import catalog

    xml = ["ShortcutBar.xml", "Storage.xml", "Fellowship_family.xml", "Target.xml", "Menu.xml", "Quest.xml"]
    chosen = catalog._cover_default(xml, ["BasicChar.xml", "Target.xml", "Fellowship_family.xml"], None)
    # Sugestões primeiro, uma centralizada só (Fellowship_family), nada de barras soltas.
    assert chosen == ["Target.xml", "Fellowship_family.xml"]
    assert catalog._cover_default(["ShortcutBar.xml"], ["BasicChar.xml", "Target.xml"], None) == ["BasicChar.xml", "Target.xml"]
    assert catalog._cover_files(["BasicChar.xml"], ["basicchar.xml", "Bank.xml", "Storage.xml"]) == ["BasicChar.xml", "Storage.xml"]


# ---- variantes por idioma (vault/catalogo-api.md, "Variantes por idioma") -------------------
def test_variants_in_explore_and_detail(env):
    api, fake, _game = env
    # Sem idioma: uma linha por família (o principal); com idioma: a variante dele, senão o principal.
    plain = {item["id"]: item for item in api.catalog_list({})["items"]}
    assert "pkg_sample_texts" in plain and "pkg_sample_texts_en" not in plain
    assert plain["pkg_sample_texts"]["variant_count"] == 2 and plain["pkg_sample_ui"]["variant_count"] == 1
    english = {item["id"] for item in api.catalog_list({"lang": "en"})["items"]}
    assert english == {"pkg_sample_ui", "pkg_sample_texts_en", "pkg_sample_icons"}
    french = {item["id"] for item in api.catalog_list({"lang": "fr"})["items"]}
    assert french == {"pkg_sample_ui", "pkg_sample_texts", "pkg_sample_icons"}
    detail = api.catalog_detail("pkg_sample_texts_en")
    assert detail["family"] == "pkg_sample_texts"
    assert detail["variants"] == [{"id": "pkg_sample_texts_en", "language": "en"}, {"id": "pkg_sample_texts", "language": "pt"}]


def test_installed_kit_after_launcher_changed_language(env):
    api, fake, game = env
    assert api.catalog_install("pkg_sample_texts", "install")["texts"]
    row = api.catalog_installed()["items"][0]
    assert row["other_language"] is False and row["variant"] is None
    (game / "Launcher.ini").write_text("[Config]\nUI=padrao\nLanguage=en\n", encoding="ascii")
    row = api.catalog_installed()["items"][0]
    assert row["other_language"] is True and row["game_language"] == "en"
    assert row["variant"] == {"id": "pkg_sample_texts_en", "language": "en"}
    # Francês: sem variante na família.
    (game / "Launcher.ini").write_text("[Config]\nUI=padrao\nLanguage=fr\n", encoding="ascii")
    row = api.catalog_installed()["items"][0]
    assert row["other_language"] is True and row["variant"] is None


def test_variant_parents_and_variant_of(env, monkeypatch):
    api, fake, _game = env
    monkeypatch.setattr("time.sleep", lambda _s: None)
    monkeypatch.setattr("gf_ui_editor.desktop.open_url", lambda _url: None)
    me = {"id": "usr_fake", "name": "Pessoa de Teste", "avatar_url": None}
    kit = {"language": "pt", "files": {"T_Item.ini": {"1": {"fields": ["a"], "original": ["b"]}}}}
    import json as _json

    fake.add_package(
        {"name": "Mesa", "type": "texts", "version": "1.0.0", "language": "pt", "texts": {"T_Item.ini": 1}},
        {"texts.json": _json.dumps(kit).encode()}, package_id="pkg_mesapt01", author=me,
    )
    fake.add_package(
        {"name": "Table", "type": "texts", "version": "1.0.0", "language": "en", "texts": {"T_Item.ini": 1}},
        {"texts.json": _json.dumps({**kit, "language": "en"}).encode()}, package_id="pkg_mesaen01", author=me, variant_of="pkg_mesapt01",
    )
    fake.add_package({"name": "Minha UI", "type": "partial", "version": "1.0.0"}, {"ui/A.xml": xml()}, package_id="pkg_minhaui1", author=me)
    api.catalog_login()
    api._catalog_login_thread.join(10)
    parents = api.catalog_variant_parents("texts")["items"]
    assert parents == [{"id": "pkg_mesapt01", "name": "Mesa", "language": "pt", "languages": ["en", "pt"]}]
    assert [item["id"] for item in api.catalog_variant_parents("partial")["items"]] == ["pkg_minhaui1"]

    # O servidor falso confere variant_of como o Worker.
    client = api._catalog()
    base = {"name": "Mesa", "format": 1, "type": "texts", "language": "en", "files": [],
            "upload": {"package": {"size": 1, "sha256": "0" * 64}, "cover": {"size": 1, "sha256": "0" * 64}}}
    from gf_ui_editor import catalog_client as cc

    with pytest.raises(cc.CatalogError) as error:
        client.submit(base, None, {"variant_of": "pkg_mesapt01"})
    assert error.value.code == "variant_exists"
    with pytest.raises(cc.CatalogError) as error:
        client.submit({**base, "language": "es", "type": "partial"}, None, {"variant_of": "pkg_mesapt01"})
    assert error.value.code == "invalid"
    assert client.submit({**base, "language": "es"}, None, {"variant_of": "pkg_mesapt01"})["submission_id"]

    # A ponte passa variant_of (só ao criar e só com um ID válido) para o envio.
    seen = []

    def fake_submit(*_args, **kwargs):
        seen.append(kwargs.get("variant_of"))
        return {"submission_id": "sub_x", "status": "queued"}

    monkeypatch.setattr("gf_ui_editor.catalog_submit.submit", fake_submit)
    monkeypatch.setattr("gf_ui_editor.catalog_submit.prepare", lambda *_a, **_k: type("P", (), {"folder": _game / "nada"})())
    monkeypatch.setattr("gf_ui_editor.catalog_submit.cover_from_png", lambda png: png)
    api.create_project({"name": "Kit", "source": str(_game / "UI"), "game_dir": str(_game), "light": True})
    form = {"name": "Mesa", "type": "texts", "version": "1.0.0", "language": "es", "terms": True}
    for extra, expected in (
        ({"variant_of": "pkg_mesapt01"}, "pkg_mesapt01"),
        ({"variant_of": "pkg_mesapt01", "package_id": "pkg_outro01"}, None),
        ({"variant_of": "../x"}, None),
        ({}, None),
    ):
        assert api.catalog_submit({**form, **extra}, _cover(), [])["ok"]
    assert seen == ["pkg_mesapt01", None, None, None]


# ---- catálogo dormente ----------------------------------------------------------------------
def test_hidden_catalog_makes_no_requests(env):
    from gf_ui_editor import remote_manifest

    api, fake, _game = env
    api._prefs.catalog_preview = False
    fake.requests.clear()
    assert api.catalog_visibility() == {"visible": False, "remote": False, "blocked": False, "preview": False}
    assert api.catalog_state()["enabled"] is False
    for call in (
        lambda: api.catalog_list({}), lambda: api.catalog_detail("pkg_sample_ui"), lambda: api.catalog_install("pkg_sample_ui"),
        api.catalog_installed, lambda: api.catalog_update("x"), lambda: api.catalog_icon_preview("pkg_sample_icons"),
        api.catalog_login, api.catalog_me, api.catalog_logout, lambda: api.catalog_like("pkg_sample_ui", True),
        lambda: api.catalog_report("pkg_sample_ui", "other", ""), api.catalog_my_packages,
        lambda: api.catalog_variant_parents("texts"), lambda: api.catalog_submit({}, "", []),
        api.catalog_mod_queue, api.catalog_mod_reports, lambda: api.catalog_mod_open("sub_1"),
        lambda: api.catalog_mod_approve("sub_1", ["approved"]), lambda: api.catalog_mod_reject("sub_1", "motivo"),
        lambda: api.catalog_mod_package_status("pkg_1", "hide"), lambda: api.catalog_mod_ban("usr_1"),
    ):
        assert call() == {"error": "catalog_disabled"}
    with pytest.raises(Exception):
        api._catalog()
    assert fake.requests == []

    # Ligado pelo manifesto remoto, sem a prévia.
    api._manifest = remote_manifest.Manifest(enabled_features=frozenset({"catalog"}))
    assert api.catalog_visibility()["visible"] is True and api.catalog_visibility()["remote"] is True
    assert "items" in api.catalog_list({})
    # disabled_features ganha, mesmo com a prévia ligada.
    api._prefs.catalog_preview = True
    api._manifest = remote_manifest.Manifest(
        enabled_features=frozenset({"catalog"}), disabled_features=frozenset({"catalog"}),
    )
    assert api.catalog_visibility() == {"visible": False, "remote": False, "blocked": True, "preview": True}
    assert api.catalog_list({}) == {"error": "catalog_disabled"}
    # Só a prévia.
    api._manifest = remote_manifest.Manifest()
    assert api.catalog_visibility()["visible"] is True


def test_catalog_preview_is_a_setting(env):
    api, _fake, _game = env
    api._prefs.catalog_preview = False
    assert api.settings_state()["values"]["catalog_preview"] is False
    assert api.settings_set("catalog_preview", True)["values"]["catalog_preview"] is True
    assert api.catalog_visibility()["preview"] is True


def test_text_kit_installs_in_the_game_without_a_project(env):
    api, _fake, game = env
    assert api.catalog_install("pkg_sample_texts", "edit") == {"error": "texts_no_project"}
    before = sorted(path.name for path in api._projects_root().glob("*"))
    done = api.catalog_install("pkg_sample_texts", "install")
    assert done["texts"] and done["count"] >= 1
    assert sorted(path.name for path in api._projects_root().glob("*") if not path.name.startswith(".")) == [
        name for name in before if not name.startswith(".")
    ]
    row = api.catalog_installed()["items"][0]
    assert row["root"] == "texts:pkg_sample_texts" and row["project"] is None and row["pending"] == 0
    assert api.catalog_remove_texts("pkg_sample_texts")["ok"]
    assert api.catalog_installed()["items"] == []


def test_moderator_bridge_open_review_and_reject(env):
    from harness.catalog_fake import build_package, make_dds

    api, fake, _game = env
    fake.user = {"id": "usr_mod", "name": "Mod", "avatar_url": None, "role": "moderator"}
    token = "tok_mod"
    fake.sessions[token] = fake.user
    api._catalog().tokens.set(token)

    zip_bytes = build_package(
        {"name": "Review UI", "type": "partial", "version": "1.0.0"},
        {"ui/FakeSample.dds": make_dds()},
    )
    fake.blobs["sub/sub_rev1/package.zip"] = (zip_bytes, "application/zip")
    fake.submissions["sub_rev1"] = {
        "user": "usr_author",
        "author_name": "Author",
        "manifest": {"name": "Review UI", "type": "partial", "version": "1.0.0"},
        "keys": {"package": "sub/sub_rev1/package.zip"},
        "status": "queued",
    }

    opened = api.catalog_mod_open("sub_rev1")
    assert opened["id"] == "sub_rev1"
    assert opened["review"]["counts"]["dds_total"] == 1
    rendered = api.catalog_mod_dds("FakeSample.dds")
    assert rendered["new"].startswith("data:image/png;base64,")

    assert api.catalog_mod_reject("sub_rev1", "ok") == {"error": "reason_too_short"}
    assert api.catalog_mod_reject("sub_rev1", "Área não usada") == {"ok": True}
    assert fake.submissions["sub_rev1"]["status"] == "rejected"
    assert api.catalog_mod_dds("FakeSample.dds")["error"] == "no_review"


def test_submit_from_non_open_project_selector(env, tmp_path, monkeypatch):
    from pathlib import Path

    api, fake, game = env
    api.create_project({"name": "OutroTema", "source": str(game / "UI"), "game_dir": str(game), "light": True})
    other_root = api._project.root
    (other_root / "ui" / "ExtraWin.xml").write_bytes(
        (game / "UI" / "FakeSample.xml").read_bytes()
        if (game / "UI" / "FakeSample.xml").is_file()
        else b'<?xml version="1.0" encoding="big5"?>\r\n<Root_Node><BaseWndProperty WindowID="1" WindowLeft="0" WindowTop="0" WindowHeight="100" WindowWidth="60"/></Root_Node>\r\n'
    )
    api.create_project({"name": "Aberto", "source": str(game / "UI"), "game_dir": str(game), "light": True})
    open_root = api._project.root

    listed = api.catalog_submit_projects()
    assert [row["name"] for row in listed] == ["Aberto", "OutroTema"]
    assert listed[0]["current"] is True and listed[1]["current"] is False

    # Reading submit info for the closed project must not switch api._project.
    info = api.catalog_submit_info(str(other_root))
    assert info["name"] == "OutroTema"
    assert "ExtraWin.xml" in info["xml"]
    assert api._project.root == open_root

    # Outside projects_root must be rejected.
    outside = tmp_path / "evil"
    outside.mkdir()
    assert api.catalog_submit_info(str(outside)) == {"error": "project_not_found"}

    # Submitting the closed project packages ExtraWin.xml without changing the open project.
    token = "tok_sub"
    fake.sessions[token] = fake.user
    api._catalog().tokens.set(token)
    monkeypatch.setattr("gf_ui_editor.catalog_submit.cover_from_png", lambda png: png)
    captured = {}

    def fake_submit(client, prepared, cover, images, **kwargs):
        captured["xml"] = [name for name in prepared.export.ui_files if name.lower().endswith(".xml")]
        return {"submission_id": "sub_other", "status": "queued"}

    monkeypatch.setattr("gf_ui_editor.catalog_submit.submit", fake_submit)
    res = api.catalog_submit(
        {"name": "OutroTema", "type": "ui", "version": "1.0.0", "terms": True},
        _cover(),
        [],
        str(other_root),
    )
    assert res["ok"] is True
    assert "ExtraWin.xml" in captured["xml"]
    assert api._project.root == open_root


def test_custom_cover_strips_exif_resizes_and_submits(env, tmp_path, monkeypatch):
    import io
    from PIL import Image

    api, fake, game = env
    api.create_project({"name": "CapaCustom", "source": str(game / "UI"), "game_dir": str(game), "light": True})
    root = api._project.root
    (root / "ui" / "Win.xml").write_bytes(
        b'<?xml version="1.0" encoding="big5"?>\r\n<Root_Node><BaseWndProperty WindowID="1" WindowLeft="0" WindowTop="0" WindowHeight="100" WindowWidth="60"/></Root_Node>\r\n'
    )

    shot_path = tmp_path / "print.jpg"
    img = Image.new("RGB", (1920, 1080), (40, 80, 120))
    exif = Image.Exif()
    exif[0x010E] = "segredo_exif"
    img.save(shot_path, "JPEG", exif=exif)
    monkeypatch.setattr(api, "_ask_path", lambda *args, **kwargs: shot_path)

    picked = api.catalog_pick_cover()
    assert picked is not None and picked["token"] and picked["preview"].startswith("data:image/")
    stored = api._catalog_covers()[picked["token"]]
    assert b"segredo_exif" not in stored.data
    assert stored.size[0] <= 1280 and stored.size[1] <= 768
    reopened = Image.open(io.BytesIO(stored.data))
    assert not reopened.getexif()

    # Invalid custom token rejected
    assert api.catalog_submit({"name": "CapaCustom", "type": "ui", "version": "1.0.0", "terms": True}, "custom:missing", []) == {"error": "submit_bad_cover"}

    token = "tok_cov"
    fake.sessions[token] = fake.user
    api._catalog().tokens.set(token)
    seen = {}

    def fake_submit(client, prepared, cover, images, **kwargs):
        seen["cover"] = cover
        return {"submission_id": "sub_cov", "status": "queued"}

    monkeypatch.setattr("gf_ui_editor.catalog_submit.submit", fake_submit)
    res = api.catalog_submit(
        {"name": "CapaCustom", "type": "ui", "version": "1.0.0", "terms": True},
        f"custom:{picked['token']}",
        [],
    )
    assert res["ok"] is True
    assert seen["cover"] is stored
    assert picked["token"] not in api._catalog_covers()


def test_submit_persists_published_link_without_polluting_installed(env, monkeypatch):
    api, fake, game = env
    api.create_project({"name": "MeuTema", "source": str(game / "UI"), "game_dir": str(game), "light": True})
    root = api._project.root
    (root / "ui" / "Win.xml").write_bytes(
        b'<?xml version="1.0" encoding="big5"?>\r\n<Root_Node><BaseWndProperty WindowID="1" WindowLeft="0" WindowTop="0" WindowHeight="100" WindowWidth="60"/></Root_Node>\r\n'
    )
    token = "tok_pub"
    fake.sessions[token] = fake.user
    api._catalog().tokens.set(token)
    monkeypatch.setattr("gf_ui_editor.catalog_submit.cover_from_png", lambda png: png)
    monkeypatch.setattr(
        "gf_ui_editor.catalog_submit.submit",
        lambda *args, **kwargs: {"submission_id": "sub_pub1", "package_id": "pkg_pub1", "status": "queued"},
    )
    res = api.catalog_submit({"name": "MeuTema", "type": "ui", "version": "1.0.0", "terms": True}, _cover(), [])
    assert res["ok"] is True and res["package_id"] == "pkg_pub1"

    info = api.catalog_submit_info()
    assert info["published"] == {"package_id": "pkg_pub1", "name": "MeuTema", "version": "1.0.0", "type": "ui"}
    # Authored project must NOT show up as a downloaded/installed package.
    assert api.catalog_installed()["items"] == []


def test_mod_prepare_queue_caches_multiple_and_keeps_others_on_approve(env):
    import threading
    from gf_ui_editor import catalog_mod as cm
    from catalog_fake import build_package

    api, fake, game = env
    api._catalog().tokens.set("tok_mod")
    fake.sessions["tok_mod"] = {**fake.user, "role": "moderator"}

    zip1 = build_package({"name": "Pkg1", "type": "partial", "version": "1.0.0"}, {"ui/Win1.xml": xml(1, "A.dds")})
    zip2 = build_package({"name": "Pkg2", "type": "partial", "version": "1.0.0"}, {"ui/Win2.xml": xml(2, "B.dds")})
    fake.blobs["mod/pkg1.zip"] = (zip1, "application/zip")
    fake.blobs["mod/pkg2.zip"] = (zip2, "application/zip")

    downloads: dict[str, int] = {"ver_1": 0, "ver_2": 0}
    dl_lock = threading.Lock()
    client = api._catalog()
    orig_sub = client.mod_submission
    orig_dl = client.mod_download
    orig_approve = client.mod_approve

    def fake_sub(vid):
        if vid in ("ver_1", "ver_2"):
            return {
                "id": vid,
                "package_id": f"pkg_{vid}",
                "version": "1.0.0",
                "status": "queued",
                "name": vid,
                "summary": "",
                "description": "",
                "type": "partial",
                "language": None,
                "package_status": "pending",
                "current_version_id": None,
                "author": {"name": "Autor", "discord_id": "1"},
                "flags": [],
                "sha256": None,
                "size": len(zip1 if vid == "ver_1" else zip2),
                "links": {"package": f"{fake.base}/v1/files/mod/pkg{'1' if vid == 'ver_1' else '2'}.zip", "cover": None, "screenshots": []},
            }
        return orig_sub(vid)

    def fake_dl(url, dest):
        vid = "ver_1" if "pkg1.zip" in url else "ver_2"
        with dl_lock:
            downloads[vid] += 1
        data = zip1 if vid == "ver_1" else zip2
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return dest

    client.mod_submission = fake_sub
    client.mod_download = fake_dl
    client.mod_approve = lambda vid, badges: {"ok": True, "id": vid, "badges": badges}
    api._catalog_client = client
    api._catalog = lambda: client

    try:
        queued = api.catalog_mod_prepare_queue(["ver_1", "ver_2"])
        assert queued["ok"] is True
        # Wait for background workers to finish
        for fut in list(api._mod_futures_map().values()):
            fut.result(timeout=10)

        statuses = api.catalog_mod_prepare_status()["statuses"]
        assert statuses["ver_1"]["status"] == "ready"
        assert statuses["ver_2"]["status"] == "ready"
        assert downloads == {"ver_1": 1, "ver_2": 1}

        # Opening ver_1 must serve from cache without re-downloading
        opened1 = api.catalog_mod_open("ver_1")
        assert opened1["id"] == "ver_1"
        assert downloads == {"ver_1": 1, "ver_2": 1}

        # Approving ver_1 clears ONLY ver_1, keeping ver_2 cached and ready
        res = api.catalog_mod_approve("ver_1", ["approved"])
        assert res["ok"] is True
        statuses = api.catalog_mod_prepare_status()["statuses"]
        assert "ver_1" not in statuses
        assert statuses["ver_2"]["status"] == "ready"
        assert api._get_mod_session("ver_2") is not None

        # Close all cleans remaining sessions
        api.catalog_mod_close()
        assert api.catalog_mod_prepare_status()["statuses"] == {}
        assert api._get_mod_session("ver_2") is None
    finally:
        api.catalog_mod_close()
        client.mod_submission = orig_sub
        client.mod_download = orig_dl
        client.mod_approve = orig_approve


def test_published_panel_links_projects_and_brings_a_deleted_one_back(env, monkeypatch):
    api, fake, game = env
    monkeypatch.setattr("gf_ui_editor.desktop.open_url", lambda _url: None)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    me = {"id": "usr_fake", "name": "Pessoa de Teste", "avatar_url": None}
    for package_id, name in (("pkg_minhaui1", "STZ Azul"), ("pkg_minhaui2", "STZ-Rosa")):
        fake.add_package({"name": name, "type": "partial", "version": "1.0.0"}, {"ui/A.xml": xml()}, package_id=package_id, author=me)
    assert api.catalog_published() == {"logged_in": False, "items": [], "stale": False}
    api.catalog_login()
    api._catalog_login_thread.join(10)
    api.create_project({"name": "STZ Rosa", "source": str(game / "UI"), "game_dir": str(game), "light": True})

    first = api.catalog_published()  # nada guardado ainda: não espera a rede
    assert first["items"] == [] and first["stale"]
    items = {item["id"]: item for item in api.catalog_published(True)["items"]}
    assert set(items) == {"pkg_minhaui1", "pkg_minhaui2"}  # só os meus
    assert items["pkg_minhaui1"]["projects"] == [] and items["pkg_minhaui1"]["version"] == "1.0.0"
    assert items["pkg_minhaui1"]["cover_url"].startswith(api.catalog_state()["files_base"])
    assert [row["title"] for row in items["pkg_minhaui2"]["projects"]] == ["STZ Rosa"]  # sem vínculo: pelo nome

    # o projeto sumiu: baixar de volta liga de novo, e o próximo envio é versão nova do mesmo pacote
    result = api.catalog_install("pkg_minhaui1", "edit")
    assert result["ok"] and not result["published"]
    again = {item["id"]: item for item in api.catalog_published()["items"]}
    assert [row["root"] for row in again["pkg_minhaui1"]["projects"]] == [result["root"]]
    assert api.catalog_submit_info()["published"]["package_id"] == "pkg_minhaui1"
    # pacote de outra pessoa não vira meu
    api.catalog_install("pkg_sample_ui", "edit")
    assert api.catalog_submit_info().get("published") is None
    api.catalog_logout()
    assert api.catalog_published()["items"] == []


def test_published_panel_is_kept_on_disk(env, monkeypatch):
    api, fake, game = env
    monkeypatch.setattr("gf_ui_editor.desktop.open_url", lambda _url: None)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    me = {"id": "usr_fake", "name": "Pessoa de Teste", "avatar_url": None}
    fake.add_package({"name": "STZ Azul", "type": "partial", "version": "1.0.0"}, {"ui/A.xml": xml()}, package_id="pkg_minhaui1", author=me)
    api.catalog_login()
    api._catalog_login_thread.join(10)
    api.catalog_published(True)
    folder = project_module.PROJECTS_ROOT / ".catalog-cache"
    assert len(list(folder.glob("*.webp"))) == 1
    assert api._catalog().tokens.get() not in (folder / "published.json").read_text(encoding="utf-8")

    def no_network(*_args, **_kwargs):
        raise AssertionError("não devia usar a rede")

    again = Api(game)  # o editor reaberto, com a mesma sessão
    again._catalog().tokens.set(api._catalog().tokens.get())
    monkeypatch.setattr(again._catalog(), "_send", no_network)
    saved = again.catalog_published()
    assert not saved["stale"] and saved["items"][0]["thumb"].startswith("data:image/webp;base64,")
    monkeypatch.setattr("gf_ui_editor.web_api.catalog.PUBLISHED_TTL", 0.0)
    assert again.catalog_published()["stale"] and again.catalog_published()["items"]

    other = Api(game)  # outra conta neste PC não vê a lista
    other._catalog().tokens.set("outra-sessao")
    assert other.catalog_published()["items"] == []
    api.catalog_logout()
    assert not folder.exists()


def test_downloaded_project_is_recognised_by_the_account(env, monkeypatch):
    api, fake, _game = env
    assert api.catalog_install("pkg_sample_ui", "edit")["ok"]
    root = api._project.root
    # Sem conta, ou de outra pessoa: nada vem marcado.
    assert api.catalog_submit_info()["published"] is None
    token = "tok_dono"
    fake.sessions[token] = fake.user
    api._catalog().tokens.set(token)
    assert api.catalog_submit_info()["published"] is None
    # É minha: a próxima versão já sai ligada a ela, com o modelo de baixo do pacote irmão.
    package = fake.packages["pkg_sample_ui"]
    package["author"] = {"id": fake.user["id"], "name": "Eu", "avatar_url": None}
    below = fake.add_package(
        {"name": "Janela HP embaixo", "type": "partial", "version": "1.0.0"},
        {"ui/FakeSample.xml": xml(5, "FakeSample.dds")}, package_id="pkg_sample_low", variant_of="pkg_sample_ui",
        author=package["author"], layout="bottom",
    )
    below["files"]["dds"] = ["Main.dds", "uiobj-placa-b-navio.dds"]
    package["layouts"] = [{"layout": "top", "id": "pkg_sample_ui"}, {"layout": "bottom", "id": below["id"]}]
    info = api.catalog_submit_info()
    assert info["published"] == {"package_id": "pkg_sample_ui", "name": "Janela de Exemplo", "version": "1.0.0", "type": "partial"}
    assert info["bottom"]["model"] == "navio"
    # Recusado ou de outra conta não conta; o número vem do envio mais novo.
    rows = [
        {"id": "pkg_sample_ui", "name": "Nova", "version": "1.0.3", "status": "rejected", "type": "partial"},
        {"id": "pkg_sample_ui", "name": "Nova", "version": "1.0.2", "status": "queued", "type": "partial"},
    ]
    with monkeypatch.context() as patch:
        patch.setattr(type(api._catalog()), "my_packages", lambda self: {"items": rows})
        assert api.catalog_submit_info()["published"]["version"] == "1.0.2"
    # Publiquei a 1.1.0 daqui: o projeto já é ela, sem aviso de atualização.
    fake.add_package({"name": "Janela de Exemplo", "type": "partial", "version": "1.1.0"}, {"ui/FakeSample.xml": xml(5, "FakeSample.dds")}, package_id="pkg_sample_ui")
    row = lambda: next(item for item in api.catalog_installed()["items"] if item["root"] == str(root))  # noqa: E731
    assert row()["update"] == {"version": "1.1.0"}
    web_catalog._save_published_meta(root, {"package_id": "pkg_sample_ui", "name": "X", "version": "1.1.0", "type": "partial"})
    assert row()["update"] is None
