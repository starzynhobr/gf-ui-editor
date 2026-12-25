"""Servidor falso do catálogo, seguindo vault/catalogo-api.md, para desenvolver e testar.

    python harness/catalog_fake.py [--port 8787] [--packages <pasta com .zip>] [--auto-login]
    $env:GF_UI_CATALOG_URL = "http://127.0.0.1:8787"; python -m gf_ui_editor --ui web

- Só escuta em 127.0.0.1. Dados em memória; some ao fechar.
- Pacotes de exemplo gerados na hora (XML e DDS pequenos, kit de textos em pt, ícones de
  skill `type=icons` com `ui/skillicon/*.dds`) e,
  com `--packages`, os `.zip` da pasta (lidos pelo manifest.json).
- Login: `/v1/auth/discord?d=…` é uma página "pode voltar ao editor" que aprova o código;
  com `--auto-login`, o primeiro poll já aprova (testes).
- Envio: links PUT em `/upload/<chave>` (como os do R2), `complete` confere tamanho e
  sha256 do pacote contra o manifesto e põe na fila (`queued`).
- `FakeCatalog.state` fica exposto para os testes conferirem downloads, curtidas, envios.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import secrets
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.parse
import zipfile

XML = (
    '<?xml version="1.0" encoding="big5"?>\r\n<Root_Node><BaseWndProperty WindowID="1" WindowLeft="400" '
    'WindowTop="300" WindowHeight="160" WindowWidth="240" WindowText="Exemplo">'
    '<BackGroundMap BGmap="FakeSample.dds"><NorUV NorUVLeft="0" NorUVTop="0" NorUVWidth="16" NorUVHeight="16"/>'
    '</BackGroundMap></BaseWndProperty></Root_Node>\r\n'
).encode("big5")


PIECES = {"plate": "basicchar.xml", "target": "target.xml", "character": "selfequipment.xml"}


def make_dds(width: int = 16, height: int = 16, color: bytes = b"\x80\x40\xc0\xff") -> bytes:
    """DDS RGBA 32 bits sem compressão (o formato mais simples que o editor lê)."""
    header = struct.pack(
        "<4s7I44x2I4s5I5I",
        b"DDS ", 124, 0x100F, height, width, width * 4, 0, 0,
        32, 0x41, b"\0\0\0\0", 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000,
        0x1000, 0, 0, 0, 0,
    )
    return header + color * (width * height)


ICON_PREFIX = "ui/skillicon/"


def icon_paths(files: list, *, icons: bool) -> list[str]:
    return [entry["path"] for entry in files if entry["path"].lower().startswith(ICON_PREFIX) == icons]


def build_package(manifest: dict, files: dict[str, bytes]) -> bytes:
    """Zip no formato do contrato, com sha256 e tamanho de cada arquivo no manifesto."""
    manifest = {
        "format": 1, "summary": "", "description": "", "language": None, "based_on": None,
        "allows_derivatives": True, "game": {"ui_list_crc": None, "texts_list_crc": None},
        "editor_version": "0.0.0", **manifest,
        "files": [{"path": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)} for name, data in files.items()],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _cover_png(label: str, hue: tuple[int, int, int]) -> bytes:
    try:
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (1280, 768), hue)
        draw = ImageDraw.Draw(image)
        draw.rectangle((420, 260, 860, 508), fill=(24, 22, 36), outline=(160, 120, 255), width=6)
        draw.text((450, 290), label, fill=(240, 240, 250))
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return buffer.getvalue()
    except ImportError:  # pragma: no cover - Pillow vem com o editor
        return b""


class FakeCatalog:
    def __init__(self, *, auto_login: bool = False, packages_dir: Path | None = None):
        self.lock = threading.RLock()
        self.auto_login = auto_login
        self.base = ""
        self.packages: dict[str, dict] = {}
        self.blobs: dict[str, tuple[bytes, str]] = {}  # chave -> (conteúdo, content-type)
        self.downloads: dict[str, set[str]] = {}
        self.likes: dict[str, set[str]] = {}
        self.reports: list[dict] = []
        self.devices: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.submissions: dict[str, dict] = {}
        self.uploads: dict[str, dict] = {}
        self.removed: set[str] = set()
        self.hidden: set[str] = set()
        self.banned: set[str] = set()
        self.requests: list[tuple[str, str, dict]] = []  # (método, caminho, cabeçalhos)
        self.user = {"id": "usr_fake", "name": "Pessoa de Teste", "avatar_url": None, "role": "user"}
        self._samples()
        if packages_dir is not None:
            for path in sorted(packages_dir.glob("*.zip")):
                self.add_zip(path.read_bytes())

    # ---- dados -----------------------------------------------------------------------
    def add_package(self, manifest: dict, files: dict[str, bytes], *, package_id: str | None = None, **extra) -> dict:
        data = build_package(manifest, files)
        return self.add_zip(data, package_id=package_id, **extra)

    def add_zip(self, data: bytes, *, package_id: str | None = None, **extra) -> dict:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            # UI no formato do launcher traz tudo numa pasta com o nome dela.
            root = next(name for name in archive.namelist() if name.split("/")[-1] == "manifest.json")
            manifest = json.loads(archive.read(root).decode("utf-8"))
        package_id = package_id or f"pkg_{secrets.token_hex(4)}"
        key = f"pkg/{package_id}/{manifest['version']}.zip"
        self.blobs[key] = (data, "application/zip")
        cover_key = f"cover/{package_id}.png"
        self.blobs[cover_key] = (_cover_png(manifest["name"], (40, 36, 70)), "image/png")
        files = manifest.get("files", [])
        icons = [path[len(ICON_PREFIX):] for path in icon_paths(files, icons=True)]
        files = [entry for entry in files if not entry["path"].lower().startswith(ICON_PREFIX)]
        extras = [entry["path"] for entry in files if entry["path"].startswith("extras/")]
        files = [entry for entry in files if entry["path"] not in extras]
        texts_counts = {}
        if any(entry["path"] == "texts.json" for entry in files):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                kit = json.loads(archive.read(root.replace("manifest.json", "texts.json")))
            texts_counts = {name: len(records) for name, records in kit.get("files", {}).items()}
        variant_of = extra.pop("variant_of", None)
        parent = self.packages.get(variant_of) if variant_of else None
        paths = {entry["path"].lower() for entry in files}
        pieces = [kind for kind, window in PIECES.items() if f"ui/{window}" in paths]
        if manifest["type"] not in ("ui", "partial", "component") or (manifest["type"] != "component" and not manifest.get("allows_derivatives", True)):
            pieces = []
        package = {
            "component": manifest.get("component"),
            "pieces": pieces,
            "id": package_id,
            "slug": package_id,
            "family": (parent.get("family") or parent["id"]) if parent else package_id,
            "name": manifest["name"],
            "type": manifest["type"],
            "badges": extra.pop("badges", ["approved"]),
            "author": extra.pop("author", {"id": "usr_author", "name": "Autor de Exemplo", "avatar_url": None}),
            "summary": manifest.get("summary", ""),
            "language": manifest.get("language"),
            "version": manifest["version"],
            "cover_url": f"/v1/files/{cover_key}",
            "changes": {
                "xml": sum(entry["path"].lower().endswith(".xml") for entry in files),
                "dds": sum(entry["path"].lower().endswith(".dds") for entry in files),
                "texts": sum(texts_counts.values()),
                "icons": len(icons),
                "extras": len(extras),
            },
            "stats": {"downloads": 0, "downloads_30d": 0, "likes": 0},
            "updated_at": extra.pop("updated_at", "2026-12-01T05:00:00Z"),
            "description": manifest.get("description", ""),
            "screenshots": [],
            "files": {
                "xml": [entry["path"][3:] for entry in files if entry["path"].lower().endswith(".xml")],
                "dds": [entry["path"][3:] for entry in files if entry["path"].lower().endswith(".dds")],
                "texts": texts_counts,
                "icons": icons,
                "extras": extras,
            },
            "game": {**manifest.get("game", {}), "built_at": None},
            "based_on": None,
            "allows_derivatives": manifest.get("allows_derivatives", True),
            "text_samples": [
                {"file": x.get("file"), "id": x.get("id"), "before": x.get("before") or "", "after": x.get("after")}
                for x in (manifest.get("samples") or [])[:5]
            ],
            "download": {"version": manifest["version"], "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)},
            "_key": key,
            **extra,
        }
        with self.lock:
            self.packages[package_id] = package
        return package

    def _samples(self) -> None:
        self.add_package(
            {"name": "Janela de Exemplo", "type": "partial", "version": "1.0.0",
             "summary": "Pacote de teste do servidor falso.",
             "description": "Uma janela e uma textura de exemplo.\n<b>HTML aparece como texto</b>."},
            {"ui/FakeSample.xml": XML, "ui/FakeSample.dds": make_dds()},
            package_id="pkg_sample_ui", badges=["official", "approved"],
        )
        kit = {"language": "pt", "files": {"T_Item.ini": {"15270": {"fields": ["Armadura de Teste", "Descrição"], "original": ["Armadura", "Desc"]}}}}
        self.add_package(
            {"name": "Kit de Exemplo", "type": "texts", "version": "1.0.0", "language": "pt",
             "summary": "Um texto trocado.", "texts": {"T_Item.ini": 1},
             "samples": [{"file": "T_Item.ini", "id": "15270", "before": "Armadura", "after": "Armadura de Teste"}]},
            {"texts.json": json.dumps(kit, ensure_ascii=False).encode("utf-8")},
            package_id="pkg_sample_texts",
        )
        # Variante em inglês do mesmo kit (família de pkg_sample_texts).
        kit_en = {"language": "en", "files": {"T_Item.ini": {"15270": {"fields": ["Test Armor", "Description"], "original": ["Armor", "Desc"]}}}}
        self.add_package(
            {"name": "Sample Kit", "type": "texts", "version": "1.0.0", "language": "en",
             "summary": "One text changed.", "texts": {"T_Item.ini": 1},
             "samples": [{"file": "T_Item.ini", "id": "15270", "before": "Armor", "after": "Test Armor"}]},
            {"texts.json": json.dumps(kit_en, ensure_ascii=False).encode("utf-8")},
            package_id="pkg_sample_texts_en", variant_of="pkg_sample_texts",
        )
        # Ícones de skill: dois do jogo (Lampejo Real) com cores trocadas para diferenciar.
        self.add_package(
            {"name": "Ícones de Exemplo", "type": "icons", "version": "1.0.0",
             "summary": "Lampejo Real com ícones diferentes para cada variante."},
            {"ui/skillicon/E4907.dds": make_dds(32, 32, bytes((0x20, 0x40, 0xE0, 0xFF))),
             "ui/skillicon/E4908.dds": make_dds(32, 32, bytes((0x20, 0xC0, 0x40, 0xFF)))},
            package_id="pkg_sample_icons",
        )

    def family(self, package: dict) -> list[dict]:
        """Variantes ativas da família (inclusive o próprio pacote), como o Worker."""
        family = package.get("family") or package["id"]
        return sorted(
            (item for item in self.packages.values() if (item.get("family") or item["id"]) == family and item["id"] not in self.removed),
            key=lambda item: item.get("language") or "",
        )

    def summary(self, package: dict) -> dict:
        keys = ("id", "slug", "name", "type", "badges", "author", "summary", "language", "version",
                "cover_url", "changes", "stats", "updated_at", "family", "component", "pieces")
        item = {key: self._absolute(package[key]) if key == "cover_url" else package[key] for key in keys}
        item["variant_count"] = len(self.family(package))
        return item

    def detail(self, package: dict, user: dict | None) -> dict:
        item = {key: value for key, value in package.items() if not key.startswith("_")}
        item["variant_count"] = len(self.family(package))
        item["variants"] = [{"id": variant["id"], "language": variant.get("language")} for variant in self.family(package)]
        item["cover_url"] = self._absolute(item["cover_url"])
        item["screenshots"] = [self._absolute(url) for url in item["screenshots"]]
        if user is not None:
            item["liked_by_me"] = user["id"] in self.likes.get(package["id"], set())
        return item

    def _absolute(self, path: str) -> str:
        return f"{self.base}{path}" if path.startswith("/") else path


class _Handler(BaseHTTPRequestHandler):
    server: "_Server"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:  # noqa: ANN002
        pass

    # ---- respostas ---------------------------------------------------------------------
    def _send(self, status: int, body: bytes, content_type: str = "application/json", headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data: object) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _error(self, status: int, code: str, message: str = "") -> None:
        self._json(status, {"error": {"code": code, "message": message or code}})

    def _body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _user(self) -> dict | None:
        header = self.headers.get("Authorization", "")
        token = header[7:] if header.startswith("Bearer ") else ""
        return self.server.fake.sessions.get(token)

    # ---- rotas ---------------------------------------------------------------------------
    def do_GET(self) -> None:
        self._route("GET")

    def do_POST(self) -> None:
        self._route("POST")

    def do_DELETE(self) -> None:
        self._route("DELETE")

    def do_PUT(self) -> None:
        self._route("PUT")

    def _route(self, method: str) -> None:
        fake = self.server.fake
        url = urllib.parse.urlsplit(self.path)
        path = url.path
        query = dict(urllib.parse.parse_qsl(url.query))
        with fake.lock:
            fake.requests.append((method, path, dict(self.headers.items())))
        parts = [part for part in path.split("/") if part]
        try:
            if method == "PUT" and parts[:1] == ["upload"]:
                return self._upload("/".join(parts[1:]))
            if method == "GET" and parts[:1] == ["blob"]:
                blob = fake.blobs.get("/".join(parts[1:]))
                return self._send(200, blob[0], blob[1]) if blob else self._error(404, "not_found")
            if parts[:1] != ["v1"]:
                return self._error(404, "not_found")
            parts = parts[1:]
            is_signed_mod_pkg = method == "GET" and len(parts) == 4 and parts[0] == "mod" and parts[1] == "submissions" and parts[3] == "package"
            if not self.headers.get("X-Install-Id") and parts[:2] != ["auth", "discord"] and parts[:1] != ["files"] and not is_signed_mod_pkg:
                return self._error(400, "install_id_required")
            handler = {
                ("GET", "health"): self._health,
                ("GET", "packages"): self._packages,
                ("POST", "updates"): self._updates,
                ("GET", "files"): self._file,
                ("POST", "auth"): self._auth,
                ("GET", "auth"): self._auth_page,
                ("GET", "me"): self._me,
                ("POST", "submissions"): self._submissions,
            }.get((method, parts[0] if parts else ""))
            if parts and parts[0] == "packages" and len(parts) >= 2:
                handler = self._package
            elif parts and parts[0] == "mod":
                handler = self._mod
            if handler is None:
                return self._error(404, "not_found")
            handler(method, parts, query)
        except (ValueError, KeyError) as exc:
            self._error(400, "bad_request", str(exc))

    def _health(self, *_) -> None:
        self._json(200, {"ok": True, "version": "fake"})

    def _packages(self, method: str, parts: list[str], query: dict) -> None:
        fake = self.server.fake
        items = [package for package in fake.packages.values() if package["id"] not in fake.removed and package["id"] not in fake.hidden]
        if "components" not in self.headers.get("X-Package-Features", ""):
            items = [package for package in items if package["type"] != "component"]
        if query.get("component"):
            items = [package for package in items if package["component"] == query["component"]]
        if query.get("type"):
            items = [package for package in items if package["type"] == query["type"]]
        lang = query.get("lang")
        if lang:
            if lang not in ("pt", "en", "es", "fr"):
                return self._error(400, "invalid", "lang inválido.")
            # Uma linha por família: a variante do idioma pedido; sem ela, o principal.
            items = [
                package for package in items
                if package["language"] == lang
                or (
                    (package["language"] is None or package["id"] == package["family"])
                    and not any(other["id"] != package["id"] and other["language"] == lang for other in fake.family(package))
                )
            ]
        else:
            items = [package for package in items if package["id"] == package["family"]]  # só o principal
        if query.get("q"):
            needle = query["q"].lower()
            items = [
                package for package in items
                if needle in package["name"].lower() or needle in package["author"]["name"].lower()
                or any(needle in name.lower() for name in package["files"]["xml"])
            ]
        sort = query.get("sort", "recent")
        key = {
            "downloads": lambda package: -package["stats"]["downloads"],
            "likes": lambda package: -package["stats"]["likes"],
            "trending": lambda package: -package["stats"]["downloads_30d"],
        }.get(sort, lambda package: package["updated_at"])
        items.sort(key=key, reverse=sort == "recent")
        start = int(query.get("cursor") or 0)
        page = items[start:start + 20]
        next_cursor = str(start + 20) if start + 20 < len(items) else None
        self._json(200, {"items": [fake.summary(package) for package in page], "next": next_cursor})

    def _package(self, method: str, parts: list[str], query: dict) -> None:
        fake = self.server.fake
        package = fake.packages.get(parts[1])
        if package is None or package["id"] in fake.removed:
            return self._error(404, "not_found")
        action = parts[2] if len(parts) > 2 else ""
        install_id = self.headers.get("X-Install-Id", "")
        if method == "GET" and not action:
            return self._json(200, fake.detail(package, self._user()))
        if method == "GET" and action == "download":
            if package["files"]["extras"] and "extras" not in self.headers.get("X-Package-Features", ""):
                return self._error(426, "update_editor", "Atualize o STZ GF UI para instalar esta UI.")
            if query.get("preview") != "1":
                with fake.lock:
                    seen = fake.downloads.setdefault(package["id"], set())
                    if install_id not in seen:
                        seen.add(install_id)
                        package["stats"]["downloads"] += 1
                        package["stats"]["downloads_30d"] += 1
            return self._send(302, b"", "text/plain", {"Location": f"/blob/{package['_key']}"})
        if method == "POST" and action == "use":
            with fake.lock:
                seen = fake.downloads.setdefault(package["id"], set())
                if install_id not in seen:
                    seen.add(install_id)
                    package["stats"]["downloads"] += 1
            return self._json(200, {"ok": True})
        user = self._user()
        if user is None:
            return self._error(401, "unauthorized")
        if action == "like" and method in ("POST", "DELETE"):
            if install_id not in fake.downloads.get(package["id"], set()):
                return self._error(403, "not_installed", "Só quem instalou pode curtir.")
            likes = fake.likes.setdefault(package["id"], set())
            (likes.add if method == "POST" else likes.discard)(user["id"])
            package["stats"]["likes"] = len(likes)
            return self._json(200, {"likes": len(likes), "liked_by_me": user["id"] in likes})
        if action == "report" and method == "POST":
            body = json.loads(self._body() or b"{}")
            if body.get("category") not in ("inappropriate", "mine", "scam", "other"):
                return self._error(400, "bad_category")
            fake.reports.append({"package": package["id"], "user": user["id"], **body})
            return self._json(200, {"ok": True})
        self._error(404, "not_found")

    def _updates(self, method: str, parts: list[str], query: dict) -> None:
        fake = self.server.fake
        body = json.loads(self._body() or b"{}")
        updates, removed = [], []
        for item in body.get("installed", []):
            package = fake.packages.get(item.get("id"))
            if package is None or package["id"] in fake.removed:
                removed.append(item.get("id"))
            elif package["version"] != item.get("version"):
                updates.append({"id": package["id"], "version": package["version"], "sha256": package["download"]["sha256"]})
        self._json(200, {"updates": updates, "removed": removed})

    def _file(self, method: str, parts: list[str], query: dict) -> None:
        blob = self.server.fake.blobs.get("/".join(parts[1:]))
        if blob is None:
            return self._error(404, "not_found")
        self._send(200, blob[0], blob[1], {"Cache-Control": "public, max-age=86400"})

    def _auth(self, method: str, parts: list[str], query: dict) -> None:
        fake = self.server.fake
        action = parts[1] if len(parts) > 1 else ""
        if action == "start":
            code = secrets.token_urlsafe(16)
            fake.devices[code] = {"approved": fake.auto_login}
            return self._json(200, {
                "device_code": code, "login_url": f"{fake.base}/v1/auth/discord?d={code}", "interval": 1, "expires_in": 600,
            })
        if action == "poll":
            code = json.loads(self._body() or b"{}").get("device_code")
            device = fake.devices.get(code)
            if device is None:
                return self._error(400, "bad_device_code")
            if device.get("denied"):
                return self._json(200, {"status": "denied", "reason": device["denied"]})
            if not device["approved"]:
                return self._json(200, {"status": "pending"})
            token = secrets.token_urlsafe(24)
            fake.sessions[token] = fake.user
            del fake.devices[code]
            return self._json(200, {"status": "ok", "token": token, "user": fake.user})
        if action == "logout":
            header = self.headers.get("Authorization", "")
            fake.sessions.pop(header[7:], None)
            return self._json(200, {"ok": True})
        self._error(404, "not_found")

    def _auth_page(self, method: str, parts: list[str], query: dict) -> None:
        device = self.server.fake.devices.get(query.get("d", ""))
        if device is not None:
            device["approved"] = True
        text = "Pode voltar ao editor." if device is not None else "Código expirado."
        self._send(200, f"<!doctype html><meta charset=utf-8><title>Catálogo (falso)</title><p>{text}</p>".encode(), "text/html; charset=utf-8")

    def _me(self, method: str, parts: list[str], query: dict) -> None:
        user = self._user()
        if user is None:
            return self._error(401, "unauthorized")
        if len(parts) > 1 and parts[1] == "packages":
            mine = [
                {"submission_id": sid, "status": item["status"], "name": item["manifest"]["name"],
                 "version": item["manifest"]["version"], "type": item["manifest"].get("type"),
                 "language": item["manifest"].get("language"), "reason": item.get("reason")}
                for sid, item in self.server.fake.submissions.items() if item["user"] == user["id"]
            ]
            # Pacotes publicados desta conta (como o Worker: id, tipo, idioma, família e status).
            mine += [
                {"id": package["id"], "submission_id": None, "status": "approved", "package_status": "active",
                 "type": package.get("type"), "language": package.get("language"),
                 "family": package.get("family") or package["id"], "layout": package.get("layout"),
                 "name": package["name"], "version": package["version"], "reason": None}
                for package in self.server.fake.packages.values()
                if package["author"]["id"] == user["id"] and package["id"] not in self.server.fake.removed
            ]
            return self._json(200, {"items": mine})
        self._json(200, user)

    def _submissions(self, method: str, parts: list[str], query: dict) -> None:
        fake = self.server.fake
        user = self._user()
        if user is None:
            return self._error(401, "unauthorized")
        if len(parts) == 3 and parts[2] == "complete":
            submission = fake.submissions.get(parts[1])
            if submission is None or submission["user"] != user["id"]:
                return self._error(404, "not_found")
            declared = submission["manifest"]["upload"]
            for name, key in submission["keys"].items():
                blob = fake.blobs.get(key)
                expected = declared["screenshots"][int(name[4:])] if name.startswith("shot") else declared[name]
                if blob is None:
                    return self._error(400, "missing_upload", name)
                if len(blob[0]) != expected["size"] or hashlib.sha256(blob[0]).hexdigest() != expected["sha256"]:
                    return self._error(400, "hash_mismatch", name)
            submission["status"] = "queued"
            return self._json(200, {"status": "queued"})
        body = json.loads(self._body() or b"{}")
        if not isinstance(body.get("name"), str) or body.get("format") != 1:
            return self._error(400, "bad_manifest")
        # Como o Worker: pacote de ícones só com ui/skillicon/*.dds; ícone fora dele é recusado.
        listed = body.get("files") if isinstance(body.get("files"), list) else []
        if body.get("type") == "icons":
            if icon_paths(listed, icons=False) or len(listed) > 5000:
                return self._error(400, "invalid_path")
        elif icon_paths(listed, icons=True) or len(listed) > 600:
            return self._error(400, "invalid_path")
        # Variante de idioma (só ao criar): mesmo tipo, com idioma, do autor, um por idioma na família.
        variant_of = body.get("variant_of")
        if variant_of is not None:
            if body.get("package_id"):
                return self._error(400, "invalid", "variant_of só ao criar um pacote novo.")
            parent = fake.packages.get(variant_of) if isinstance(variant_of, str) else None
            if parent is None or parent["id"] in fake.removed:
                return self._error(404, "not_found", "variant_of")
            if parent["author"]["id"] != user["id"] and user.get("role") != "moderator":
                return self._error(403, "forbidden", "Só o autor cria variantes do próprio pacote.")
            if parent["type"] != body.get("type") or not body.get("language"):
                return self._error(400, "invalid", "Variante precisa ser do mesmo tipo e ter idioma.")
            if any(item.get("language") == body["language"] for item in fake.family(parent)):
                return self._error(409, "variant_exists", "Já existe uma variante neste idioma.")
        if sum(item["user"] == user["id"] for item in fake.submissions.values()) >= 3:
            return self._error(429, "daily_limit", "Limite de 3 envios por dia.")
        upload = body.get("upload")
        if not isinstance(upload, dict) or not isinstance(upload.get("package"), dict) or not isinstance(upload.get("cover"), dict):
            return self._error(400, "bad_upload", "upload")
        if upload["package"]["size"] > 50 * 1024 * 1024 or upload["cover"]["size"] > 1024 * 1024:
            return self._error(413, "too_large")
        sid = f"sub_{secrets.token_hex(4)}"
        keys = {"package": f"sub/{sid}/package.zip", "cover": f"sub/{sid}/cover"}
        screenshots = upload.get("screenshots") or []
        if len(screenshots) > 4:
            return self._error(400, "too_many_screenshots")
        keys.update({f"shot{index}": f"sub/{sid}/shot{index}" for index in range(len(screenshots))})
        slots: dict = {"screenshots": []}
        for name, key in keys.items():
            token = secrets.token_urlsafe(12)
            fake.uploads[token] = {"key": key, "max": 50 * 1024 * 1024 if name == "package" else 1024 * 1024}
            slot = {"url": f"{fake.base}/upload/{token}", "headers": {}}
            if name.startswith("shot"):
                slots["screenshots"].append(slot)
            else:
                slots[name] = slot
        pkg_id = body.get("package_id") or f"pkg_{sid[4:]}"
        fake.submissions[sid] = {"user": user["id"], "package_id": pkg_id, "manifest": body, "keys": keys, "status": "uploading"}
        self._json(200, {"submission_id": sid, "package_id": pkg_id, "uploads": slots})

    def _upload(self, token: str) -> None:
        fake = self.server.fake
        slot = fake.uploads.pop(token, None)  # um uso
        if slot is None:
            return self._error(403, "expired")
        if self.headers.get("Authorization") or self.headers.get("X-Install-Id"):
            return self._error(400, "leaked_headers", "O link do R2 não recebe token nem ID da instalação.")
        data = self._body()
        if len(data) > slot["max"]:
            return self._error(413, "too_large")
        fake.blobs[slot["key"]] = (data, self.headers.get("Content-Type", "application/octet-stream"))
        self._send(200, b"", "text/plain")

    def _mod(self, method: str, parts: list[str], query: dict) -> None:
        fake = self.server.fake
        if method == "GET" and len(parts) == 4 and parts[1] == "submissions" and parts[3] == "package":
            submission = fake.submissions.get(parts[2])
            if submission is None:
                return self._error(404, "not_found")
            blob = fake.blobs.get(submission["keys"]["package"])
            if blob is None:
                return self._error(404, "not_found")
            return self._send(200, blob[0], "application/zip", {"X-Content-SHA256": hashlib.sha256(blob[0]).hexdigest()})
        user = self._user()
        if user is None:
            return self._error(401, "unauthorized")
        if user.get("role") != "moderator":
            return self._error(403, "forbidden", "Só moderadores.")
        if method == "GET" and parts == ["mod", "queue"]:
            items = [
                {
                    "id": sid,
                    "package_id": sub.get("package_id") or f"pkg_{sid[4:]}",
                    "version": sub["manifest"]["version"],
                    "name": sub["manifest"]["name"],
                    "summary": sub["manifest"].get("summary", ""),
                    "flags": sub.get("flags", []),
                    "created_at": sub.get("created_at", "2026-12-01T05:00:00Z"),
                    "type": sub["manifest"].get("type", "ui"),
                    "language": sub["manifest"].get("language"),
                    "package_status": "pending",
                    "author_id": sub["user"],
                    "author_name": sub.get("author_name", "Autor"),
                }
                for sid, sub in fake.submissions.items() if sub["status"] == "queued"
            ]
            return self._json(200, {"items": items})
        if method == "GET" and len(parts) == 3 and parts[1] == "submissions":
            sid = parts[2]
            sub = fake.submissions.get(sid)
            if sub is None:
                return self._error(404, "not_found")
            blob = fake.blobs.get(sub["keys"]["package"])
            data = blob[0] if blob else b""
            cover_key = sub["keys"].get("cover")
            shot_keys = [sub["keys"][k] for k in sorted(sub["keys"]) if k.startswith("shot")]
            return self._json(200, {
                "id": sid,
                "package_id": sub.get("package_id") or f"pkg_{sid[4:]}",
                "version": sub["manifest"]["version"],
                "status": sub["status"],
                "name": sub["manifest"]["name"],
                "summary": sub["manifest"].get("summary", ""),
                "description": sub["manifest"].get("description", ""),
                "type": sub["manifest"].get("type", "ui"),
                "language": sub["manifest"].get("language"),
                "package_status": "pending",
                "current_version_id": None,
                "author": {"id": sub["user"], "name": sub.get("author_name", "Autor"), "discord_id": "123456789012345678"},
                "manifest": sub["manifest"],
                "flags": sub.get("flags", []),
                "sha256": hashlib.sha256(data).hexdigest(),
                "size": len(data),
                "links": {
                    "package": f"{fake.base}/v1/mod/submissions/{sid}/package?e=9999999999&t=fake",
                    "cover": f"{fake.base}/v1/files/{cover_key}" if cover_key else None,
                    "screenshots": [f"{fake.base}/v1/files/{k}" for k in shot_keys],
                },
            })
        if method == "POST" and len(parts) == 4 and parts[1] == "submissions" and parts[3] == "approve":
            sub = fake.submissions.get(parts[2])
            if sub is None:
                return self._error(404, "not_found")
            if sub["status"] != "queued":
                return self._error(409, "not_queued")
            body = json.loads(self._body() or b"{}")
            badges = [b for b in (body.get("badges") or []) if b in ("official", "approved", "tested")]
            if "approved" not in badges and "official" not in badges:
                badges.append("approved")
            sub["status"] = "approved"
            sub["badges"] = badges
            blob = fake.blobs.get(sub["keys"]["package"])
            if blob:
                fake.add_zip(
                    blob[0],
                    package_id=sub.get("package_id") or f"pkg_{parts[2][4:]}",
                    badges=badges,
                    author={"id": sub["user"], "name": sub.get("author_name", "Autor"), "avatar_url": None},
                )
            return self._json(200, {"ok": True})
        if method == "POST" and len(parts) == 4 and parts[1] == "submissions" and parts[3] == "reject":
            sub = fake.submissions.get(parts[2])
            if sub is None:
                return self._error(404, "not_found")
            if sub["status"] != "queued":
                return self._error(409, "not_queued")
            body = json.loads(self._body() or b"{}")
            reason = str(body.get("reason") or "").strip()
            if len(reason) < 3:
                return self._error(400, "invalid", "Motivo obrigatório.")
            sub["status"] = "rejected"
            sub["reason"] = reason
            return self._json(200, {"ok": True})
        if method == "POST" and len(parts) == 4 and parts[1] == "packages" and parts[3] in ("hide", "unhide", "remove"):
            pkg_id, action = parts[2], parts[3]
            if pkg_id not in fake.packages:
                return self._error(404, "not_found")
            if action == "hide":
                fake.hidden.add(pkg_id)
            elif action == "unhide":
                fake.hidden.discard(pkg_id)
                for rep in fake.reports:
                    if rep.get("package") == pkg_id:
                        rep["status"] = "closed"
            elif action == "remove":
                fake.removed.add(pkg_id)
                fake.hidden.discard(pkg_id)
                for rep in fake.reports:
                    if rep.get("package") == pkg_id:
                        rep["status"] = "closed"
            return self._json(200, {"ok": True})
        if method == "GET" and parts == ["mod", "reports"]:
            items = [
                {
                    "id": rep.get("id", f"rep_{idx}"),
                    "package_id": rep["package"],
                    "category": rep.get("category", "other"),
                    "text": rep.get("text", ""),
                    "created_at": rep.get("created_at", "2026-12-01T06:00:00Z"),
                    "reporter": rep.get("reporter", "Pessoa"),
                    "package_status": "removed" if rep["package"] in fake.removed else ("hidden" if rep["package"] in fake.hidden else "active"),
                    "package_name": (fake.packages.get(rep["package"]) or {}).get("name", rep["package"]),
                }
                for idx, rep in enumerate(fake.reports) if rep.get("status", "open") == "open"
            ]
            return self._json(200, {"items": items})
        if method == "POST" and len(parts) == 4 and parts[1] == "users" and parts[3] == "ban":
            if parts[2] == user["id"]:
                return self._error(400, "invalid", "Não dá para bloquear a si mesmo.")
            fake.banned.add(parts[2])
            return self._json(200, {"ok": True})
        self._error(404, "not_found")


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    fake: FakeCatalog


def serve(port: int = 0, **options) -> tuple[_Server, FakeCatalog, threading.Thread]:
    """Sobe o servidor numa thread. `port=0` escolhe uma porta livre."""
    fake = FakeCatalog(**options)
    server = _Server(("127.0.0.1", port), _Handler)
    server.fake = fake
    fake.base = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, name="catalog-fake", daemon=True)
    thread.start()
    return server, fake, thread


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--packages", type=Path)
    parser.add_argument("--auto-login", action="store_true")
    args = parser.parse_args()
    server, fake, thread = serve(args.port, auto_login=args.auto_login, packages_dir=args.packages)
    print(f"Catálogo falso em {fake.base} ({len(fake.packages)} pacotes). Ctrl+C para sair.")
    print(f'  $env:GF_UI_CATALOG_URL = "{fake.base}"')
    try:
        thread.join()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
