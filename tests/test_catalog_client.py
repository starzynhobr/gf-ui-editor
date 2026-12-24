"""Cliente do catálogo contra o servidor falso (harness/catalog_fake.py)."""

from __future__ import annotations

import io
import os
import uuid

import pytest

from gf_ui_editor import catalog_client as cc, catalog_install as ci, catalog_package as cp, catalog_submit as cs, credentials, project as project_module, text_data
from gf_ui_editor.preferences import MemoryStore, Preferences
from gf_ui_editor.project import Project

from catalog_helpers import make_game, xml
from catalog_fake import serve

INSTALL_ID = str(uuid.uuid4())


@pytest.fixture
def fake():
    server, catalog, _thread = serve(auto_login=True)
    yield catalog
    server.shutdown()
    server.server_close()


@pytest.fixture
def client(fake):
    return cc.CatalogClient(INSTALL_ID, base=fake.base, tokens=credentials.MemoryTokenStore())


def test_base_rules(monkeypatch):
    assert cc.check_base("https://catalog.stzlabs.com/") == "https://catalog.stzlabs.com"
    assert cc.check_base("http://127.0.0.1:8787") == "http://127.0.0.1:8787"
    for bad in ("http://catalog.stzlabs.com", "ftp://x", "file:///C:/x", "https://user:pw@x.com", "javascript:alert(1)"):
        with pytest.raises(cc.CatalogError):
            cc.check_base(bad)
    assert cc.base_url() == cc.DEFAULT_BASE
    monkeypatch.setenv(cc.ENV_BASE, "http://localhost:9000")
    assert cc.base_url() == "http://localhost:9000"


def test_install_id_is_created_once():
    prefs = Preferences(MemoryStore())
    first = cc.ensure_install_id(prefs)
    assert uuid.UUID(first).version == 4 and cc.ensure_install_id(prefs) == first


def test_headers_on_every_request(client, fake):
    client.health()
    method, path, headers = fake.requests[-1]
    assert headers["X-Install-Id"] == INSTALL_ID
    assert headers["User-Agent"].startswith("STZ-GF-UI/")
    assert "Authorization" not in headers


def test_list_detail_and_errors(client):
    listing = client.list_packages(sort="recent")
    names = {item["name"] for item in listing["items"]}
    assert {"Janela de Exemplo", "Kit de Exemplo"} <= names
    assert client.list_packages(type="texts")["items"][0]["language"] == "pt"
    assert client.list_packages(q="fakesample")["items"][0]["id"] == "pkg_sample_ui"
    detail = client.package("pkg_sample_ui")
    assert detail["download"]["sha256"] and client.is_catalog_file(detail["cover_url"])
    assert not client.is_catalog_file("https://evil.example/v1/files/x.png")
    assert not client.is_catalog_file(client.base + "/v1/../x")
    with pytest.raises(cc.CatalogError) as info:
        client.package("pkg_nope")
    assert info.value.code == "not_found" and info.value.status == 404
    with pytest.raises(cc.CatalogError):
        client.package("../admin")
    with pytest.raises(ValueError):
        client.list_packages(sort="random")


def test_offline():
    client = cc.CatalogClient(INSTALL_ID, base="http://127.0.0.1:9", tokens=credentials.MemoryTokenStore(), timeout=2)
    with pytest.raises(cc.CatalogError) as info:
        client.health()
    assert info.value.code == "offline"


def test_download_follows_redirect_without_our_headers_and_installs(tmp_path, client, fake, monkeypatch):
    game = make_game(tmp_path)
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    detail = client.package("pkg_sample_ui")
    target = client.download("pkg_sample_ui", tmp_path / "dl" / "p.zip")
    blob_request = [entry for entry in fake.requests if entry[1].startswith("/blob/")][-1]
    assert blob_request[2].get("X-Install-Id") == INSTALL_ID  # mesmo servidor (dev): cabeçalhos normais
    assert fake.packages["pkg_sample_ui"]["stats"]["downloads"] == 1
    client.download("pkg_sample_ui", tmp_path / "dl" / "p2.zip")
    assert fake.packages["pkg_sample_ui"]["stats"]["downloads"] == 1  # um por instalação
    contents = cp.validate_package(target, tmp_path / "out", expected_sha256=detail["download"]["sha256"])
    result = ci.install(contents, {"id": detail["id"], "sha256": detail["download"]["sha256"]},
                        game_dir=game, projects_root=tmp_path / "projects", send_to_game=True)
    assert (game / "UI" / "FakeSample.xml").is_file()
    assert ci.origin(result.project.root)["package_id"] == "pkg_sample_ui"
    # Atualizações: nada novo; depois uma versão nova e um removido.
    installed = [{"id": "pkg_sample_ui", "version": "1.0.0"}, {"id": "pkg_gone", "version": "1.0.0"}]
    assert client.updates(installed) == {"updates": [], "removed": ["pkg_gone"]}
    fake.packages["pkg_sample_ui"]["version"] = "1.1.0"
    assert client.updates(installed)["updates"][0]["version"] == "1.1.0"


def test_redirect_to_another_host_drops_headers(tmp_path):
    seen = []

    def transport(request, timeout):
        seen.append((request.full_url, dict(request.header_items())))
        if "download" in request.full_url:
            return cc.Response(302, {"location": "https://r2.example/pkg.zip"}, b"")
        return cc.Response(200, {}, b"zip")

    tokens = credentials.MemoryTokenStore("secret-token")
    client = cc.CatalogClient(INSTALL_ID, base="https://catalog.example", tokens=tokens, transport=transport)
    client.download("pkg_a", tmp_path / "a.zip")
    url, headers = seen[-1]
    assert url == "https://r2.example/pkg.zip"
    assert {key.lower() for key in headers} == {"user-agent"}


def test_redirect_to_http_is_refused(tmp_path):
    def transport(request, timeout):
        return cc.Response(302, {"location": "http://evil.example/pkg.zip"}, b"")

    client = cc.CatalogClient(INSTALL_ID, base="https://catalog.example", tokens=credentials.MemoryTokenStore(), transport=transport)
    with pytest.raises(cc.CatalogError) as info:
        client.download("pkg_a", tmp_path / "a.zip")
    assert info.value.code == "bad_redirect"


def test_download_size_limit(tmp_path, client):
    with pytest.raises(cc.CatalogError) as info:
        client.download("pkg_sample_ui", tmp_path / "x.zip", max_size=10)
    assert info.value.code == "too_large"


def test_login_like_report_and_logout(client, fake):
    opened = []
    result = client.login(opened.append, sleep=lambda _s: None)
    assert result["status"] == "ok" and "token" not in result and result["user"]["name"] == "Pessoa de Teste"
    assert opened and opened[0].startswith(fake.base + "/v1/auth/discord?d=")
    assert client.logged_in() and client.me()["id"] == "usr_fake"
    with pytest.raises(cc.CatalogError) as info:
        client.like("pkg_sample_ui")
    assert info.value.code == "not_installed"  # só quem instalou
    fake.downloads.setdefault("pkg_sample_ui", set()).add(INSTALL_ID)
    assert client.like("pkg_sample_ui")["liked_by_me"] is True
    assert client.package("pkg_sample_ui")["liked_by_me"] is True
    assert client.like("pkg_sample_ui", False)["likes"] == 0
    client.report("pkg_sample_ui", "scam", "golpe")
    assert fake.reports[-1]["category"] == "scam"
    with pytest.raises(ValueError):
        client.report("pkg_sample_ui", "spam", "")
    client.logout()
    assert not client.logged_in()
    with pytest.raises(cc.CatalogError) as info:
        client.me()
    assert info.value.code == "login_required"


def test_login_denied_and_expired_session(fake):
    tokens = credentials.MemoryTokenStore()
    client = cc.CatalogClient(INSTALL_ID, base=fake.base, tokens=tokens)
    fake.auto_login = False
    start = client.auth_start()
    fake.devices[start["device_code"]]["denied"] = "not_in_guild"
    assert client.auth_poll(start["device_code"]) == {"status": "denied", "reason": "not_in_guild"}
    tokens.set("stale")
    with pytest.raises(cc.CatalogError) as info:
        client.me()
    assert info.value.status == 401 and tokens.get() is None  # sessão vencida sai do cofre


def test_login_url_must_be_from_the_catalog():
    def transport(request, timeout):
        return cc.Response(200, {}, b'{"device_code": "x", "login_url": "https://evil.example/login", "interval": 1}')

    client = cc.CatalogClient(INSTALL_ID, base="https://catalog.example", tokens=credentials.MemoryTokenStore(), transport=transport)
    with pytest.raises(cc.CatalogError):
        client.login(lambda url: None, sleep=lambda _s: None)


def _cover_png() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", cs.COVER_SIZE, (20, 30, 40)).save(buffer, "PNG")
    return buffer.getvalue()


def test_submission_flow(tmp_path, client, fake, monkeypatch):
    game = make_game(tmp_path)
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    project = Project.create("Envio", game / "UI", game, tmp_path / "projects", light=True)
    (project.ui_dir / "Window.xml").write_bytes(xml(55))
    text_data.save_edits(project.root, {})
    client.login(lambda url: None, sleep=lambda _s: None)
    prepared = cs.prepare(project, {"name": "Envio", "type": "partial", "version": "1.0.0", "summary": "teste"})
    cover = cs.cover_from_png(_cover_png())
    shot_path = tmp_path / "shot.png"
    from PIL import Image

    big = Image.new("RGB", (3000, 2000), (200, 10, 10))
    big.save(shot_path, "PNG", pnginfo=None)
    shot = cs.screenshot_from_file(shot_path)
    assert shot.size[0] <= 1280 and shot.size[1] <= 768 and len(shot.data) <= cs.MAX_IMAGE
    with pytest.raises(cs.SubmitError):
        cs.submit(client, prepared, cover, [shot], terms_accepted=False)
    result = cs.submit(client, prepared, cover, [shot], terms_accepted=True)
    assert result["status"] == "queued"
    put_requests = [entry for entry in fake.requests if entry[0] == "PUT"]
    assert len(put_requests) == 3
    assert all("Authorization" not in headers and "X-Install-Id" not in headers for _m, _p, headers in put_requests)
    mine = client.my_packages()["items"]
    assert mine[0]["status"] == "queued" and mine[0]["name"] == "Envio"


def test_cover_must_be_generated_size():
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (640, 480)).save(buffer, "PNG")
    with pytest.raises(cs.SubmitError):
        cs.cover_from_png(buffer.getvalue())
    with pytest.raises(cs.SubmitError):
        cs.cover_from_png(b"<svg onload=alert(1)>")


def test_screenshot_metadata_is_dropped(tmp_path):
    from PIL import Image

    path = tmp_path / "exif.jpg"
    image = Image.new("RGB", (200, 100), (1, 2, 3))
    exif = Image.Exif()
    exif[0x010E] = "segredo"  # ImageDescription
    image.save(path, "JPEG", exif=exif)
    shot = cs.screenshot_from_file(path)
    assert b"segredo" not in shot.data
    reopened = Image.open(io.BytesIO(shot.data))
    assert not reopened.getexif()


@pytest.mark.skipif(os.name != "nt" or not os.environ.get("GF_TEST_WINCRED"), reason="só com GF_TEST_WINCRED=1 (usa o cofre real)")
def test_windows_credential_vault_roundtrip():
    store = credentials.WindowsTokenStore("STZ-GF-UI/catalog-test")
    store.set("abc123")
    try:
        assert store.get() == "abc123"
    finally:
        store.clear()
    assert store.get() is None
    store.clear()  # apagar de novo não falha


def test_moderator_client_flow_and_url_validation(tmp_path, client, fake):
    fake.user = {"id": "usr_mod", "name": "Mod", "avatar_url": None, "role": "moderator"}
    client.login(lambda url: None, sleep=lambda _s: None)

    # Seed a queued submission in the fake server.
    from harness.catalog_fake import build_package, make_dds

    zip_bytes = build_package(
        {"name": "Mod Pkg", "type": "partial", "version": "1.0.0"},
        {"ui/FakeSample.dds": make_dds()},
    )
    fake.blobs["sub/sub_mod1/package.zip"] = (zip_bytes, "application/zip")
    fake.submissions["sub_mod1"] = {
        "user": "usr_author",
        "author_name": "Author",
        "manifest": {"name": "Mod Pkg", "type": "partial", "version": "1.0.0"},
        "keys": {"package": "sub/sub_mod1/package.zip"},
        "status": "queued",
    }

    queue = client.mod_queue()["items"]
    assert any(item["id"] == "sub_mod1" for item in queue)

    detail = client.mod_submission("sub_mod1")
    with pytest.raises(cc.CatalogError) as err:
        client.mod_download("https://evil.example/v1/mod/submissions/sub_mod1/package", tmp_path / "x.zip")
    assert err.value.code == "bad_download_url"

    dest = client.mod_download(detail["links"]["package"], tmp_path / "pkg.zip")
    assert dest.read_bytes() == zip_bytes

    assert client.mod_approve("sub_mod1", ["official", "tested", "invalid_badge"])["ok"] is True
    assert fake.submissions["sub_mod1"]["badges"] == ["official", "tested"]

    assert client.mod_package_status("pkg_mod1", "hide")["ok"] is True
    assert "pkg_mod1" in fake.hidden
    assert client.mod_package_status("pkg_mod1", "unhide")["ok"] is True
    assert "pkg_mod1" not in fake.hidden
    assert client.mod_ban("usr_author")["ok"] is True
    assert "usr_author" in fake.banned


def test_a_test_server_never_touches_the_saved_session(monkeypatch):
    saved = credentials._FallbackStore(None)
    saved.set("real-session")
    monkeypatch.setattr(credentials, "_default", saved)
    fake = cc.CatalogClient(INSTALL_ID, base="http://127.0.0.1:9")
    assert not fake.logged_in()
    fake.tokens.set("fake-session")
    fake.tokens.clear()
    assert saved.get() == "real-session"
    monkeypatch.delenv(cc.ENV_BASE, raising=False)
    assert cc.CatalogClient(INSTALL_ID).logged_in()


def test_rarity_goes_in_its_own_route_and_only_accepts_known_values(monkeypatch):
    client = cc.CatalogClient("https://catalog.example")
    sent = []
    monkeypatch.setattr(client, "request", lambda method, path, **kw: sent.append((method, path, kw)) or {"ok": True})
    client.mod_rarity("pkg_1", "epic")
    client.mod_rarity("pkg_1", None)
    assert sent == [
        ("POST", "/v1/mod/packages/pkg_1/rarity", {"body": {"rarity": "epic"}, "auth": True}),
        ("POST", "/v1/mod/packages/pkg_1/rarity", {"body": {"rarity": None}, "auth": True}),
    ]
    with pytest.raises(ValueError):
        client.mod_rarity("pkg_1", "mythic")
