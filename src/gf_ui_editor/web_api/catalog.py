"""Ponte: catálogo de UIs (tela em web/src/catalog).

Só chama os serviços sem Qt: `catalog_client` (API), `catalog_package` (validar e
exportar), `catalog_install` (instalar, atualizar, instalados) e `catalog_submit` (envio).
Erros conhecidos voltam como `{"error": código, "details": {...}}` para o front traduzir;
textos do servidor seguem como dados (o front mostra como texto puro).

Imagens: o front carrega capa e capturas direto da base do catálogo (`/v1/files/`); a
capa gerada no envio sobe do canvas como PNG (data URL), é conferida e regravada aqui.
As capturas escolhidas ficam na memória do Python e só uma miniatura volta ao front.

Catálogo dormente: enquanto o manifesto remoto não o ligar (`enabled_features`) e a
prévia local (`catalog_preview`) estiver desligada, ou se o manifesto o desligar
(`disabled_features`), toda rota que fala com o servidor volta `{"error": "catalog_disabled"}`
sem fazer requisição nenhuma (`_requires_catalog` e `_catalog`).
"""

from __future__ import annotations

import base64
import concurrent.futures
import contextlib
import functools
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import threading
import time
from typing import Any

from .. import (
    alt_layout,
    game_extras,
    catalog_client as cc,
    catalog_icons as ck,
    catalog_install as ci,
    catalog_mod as cm,
    catalog_package as cp,
    catalog_submit as cs,
    catalog_texts as ct,
    components,
    cover_studio,
    desktop,
    game_layout,
    plates,
    remote_manifest,
    skill_icons,
    storage,
    text_data,
)
from ..project import Project, list_projects
from ..published_cache import PublishedCache, owner

COVER_SIZE = list(cs.COVER_SIZE)
COVER_SCENE_LIMIT = 8  # janelas que dá para marcar na capa
COVER_DEFAULT_LIMIT = 4  # marcadas de início
# Sugestões fixas no topo da lista da capa (as que ficam bonitas sozinhas). A janela de
# personagem (tecla C: "Personagem", abas "Equip."/"Fantasia", atributos) é o Equipment.xml
# (CEquipmentUI) no cliente base; com o Violet.dll, o SelfEquipment.xml.
ICON_IMAGES_MAX = 60  # ícones por chamada de catalog_icon_images
ICON_PREVIEWS_MAX = 3  # pacotes de ícones baixados para ver no detalhe, guardados na memória
COVER_SUGGESTIONS = ("BasicChar.xml", "Target.xml", "Fellowship_family.xml", "Equipment.xml")
VIOLET_CHARACTER = "SelfEquipment.xml"
# Ficam estranhas soltas na capa (barras finas, botões, peças de outras janelas): só se marcadas.
COVER_AVOID = frozenset(
    name.lower() for name in (
        "ShortcutBar.xml", "Menu.xml", "Channel.xml", "TinyClock.xml", "QuestTraceWnd.xml", "Radar.xml",
        "MenuShortcut.xml", "ChatInput.xml", "CommonDlgF.xml", "MessageBox.xml", "SelfStat.xml",
    )
)


def _error(exc: Exception) -> dict:
    if isinstance(exc, cc.CatalogError):
        return {"error": exc.code, "message": exc.message, "status": exc.status}
    if isinstance(exc, cp.PackageError):
        return {"error": f"package_{exc.code}", "detail": exc.detail}
    if isinstance(exc, ci.InstallError):
        return {"error": exc.code, "details": exc.details}
    if isinstance(exc, cs.SubmitError):
        return {"error": f"submit_{exc.code}", "detail": exc.detail}
    if isinstance(exc, ck.IconsError):
        return {"error": f"icons_{exc.code}", "details": exc.details}
    if isinstance(exc, ct.TextsKitError):
        # language_mismatch e text_columns têm o mesmo código e mensagem dos kits em projeto.
        code = exc.code if exc.code in ("language_mismatch", "text_columns") else f"texts_{exc.code}"
        return {"error": code, "details": exc.details}
    raise exc


_KNOWN = (cc.CatalogError, cp.PackageError, ci.InstallError, cs.SubmitError, ck.IconsError, ct.TextsKitError)
DISABLED = {"error": "catalog_disabled"}
MANIFEST_WAIT_SECONDS = 10.0  # o mesmo de web_api/updates.py
_BOTTOM_MODEL = re.compile(r"uiobj-placa-b-([a-z0-9_-]+)\.dds")  # textura do modelo de placa (hud_layout)
VARIANT_ID = re.compile(r"pkg_[a-z0-9]{6,20}")
VARIANT_PARENTS_MAX = 20  # pacotes meus consultados para "Variante de outro pacote meu"
PUBLISHED_TTL = 1800.0  # segundos até perguntar de novo ao servidor pelas minhas UIs
PUBLISHED_MAX = 30
PUBLISHED_KEY = "catalog_published"  # vínculo de envio (separado de "catalog", que é só de instalados)
MAX_CACHED_MOD_REVIEWS = 12


def _requires_catalog(method):
    """Rota que fala com o servidor: com o catálogo escondido, nem tenta."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        if not self._catalog_enabled():
            return dict(DISABLED)
        return method(self, *args, **kwargs)

    return wrapper


class CatalogApi:
    """Métodos públicos viram window.pywebview.api.<nome>. Só tipos JSON."""

    # ---- infraestrutura ----------------------------------------------------------------
    def _catalog_enabled(self) -> bool:
        """Catálogo visível agora (manifesto lido ao abrir + prévia das Configurações)."""
        return remote_manifest.catalog_visible(getattr(self, "_manifest", None), bool(self._prefs.get("catalog_preview")))

    def _catalog(self, *, check: bool = True) -> cc.CatalogClient:
        if check and not self._catalog_enabled():
            raise cc.CatalogError("catalog_disabled", "catalog_disabled")
        client = getattr(self, "_catalog_client", None)
        if client is None:
            client = cc.CatalogClient(cc.ensure_install_id(self._prefs))
            self._catalog_client = client
        return client

    def _catalog_screens(self) -> dict[str, cs.EncodedImage]:
        if not hasattr(self, "_catalog_shots"):
            self._catalog_shots: dict[str, cs.EncodedImage] = {}
        return self._catalog_shots

    def _catalog_covers(self) -> dict[str, cs.EncodedImage]:
        if not hasattr(self, "_catalog_custom_covers"):
            self._catalog_custom_covers: dict[str, cs.EncodedImage] = {}
        return self._catalog_custom_covers

    def _installed_rows(self) -> list[dict]:
        """Projetos que vieram do catálogo e pacotes de ícones instalados no jogo atual."""
        rows = [_installed_row(row) for row in ci.installed_packages(self._projects_root())]
        game = self._game_dir()
        if game is not None:
            rows += [_icons_row(row) for row in ck.installed(game, self._projects_root())]
            kits = ct.status(game, self._projects_root())
            rows += [_texts_row(row, kits.get(str(row.get("package_id")), {})) for row in ct.installed(game, self._projects_root())]
        return rows

    def _installed_by_id(self) -> dict[str, list[dict]]:
        rows: dict[str, list[dict]] = {}
        for row in self._installed_rows():
            rows.setdefault(row["package_id"], []).append(row)
        return rows

    def _icon_previews(self) -> dict[str, tuple[Path, cp.PackageContents]]:
        if not hasattr(self, "_catalog_icon_previews"):
            self._catalog_icon_previews: dict[str, tuple[Path, cp.PackageContents]] = {}
        return self._catalog_icon_previews

    # ---- estado e navegação ------------------------------------------------------------
    def catalog_visibility(self) -> dict:
        """Se o ícone do catálogo aparece. Espera o manifesto lido ao abrir (até 10 s); sem ele,
        só a prévia local liga. Não fala com o servidor do catálogo."""
        ready = getattr(self, "_manifest_ready", None)
        if ready is not None:
            ready.wait(MANIFEST_WAIT_SECONDS)
        manifest = getattr(self, "_manifest", None)
        return {
            "visible": self._catalog_enabled(),
            "remote": bool(manifest is not None and manifest.is_enabled(remote_manifest.CATALOG)),
            "blocked": bool(manifest is not None and manifest.is_disabled(remote_manifest.CATALOG)),
            "preview": bool(self._prefs.get("catalog_preview")),
        }

    def catalog_state(self) -> dict:
        """Base (para conferir de onde vêm as imagens), sessão e idioma do jogo (sem rede)."""
        client = self._catalog(check=False)
        game = self._game_dir()
        return {
            "base": client.base,
            "files_base": f"{client.base}/v1/files/",
            "logged_in": client.logged_in(),
            "user": getattr(self, "_catalog_user", None) if client.logged_in() else None,
            # O mesmo idioma que a instalação confere (Launcher.ini, senão o T_TextIndex.ini).
            "game_language": text_data.current_language(game) if game is not None else None,
            "has_game": game is not None,
            "enabled": self._catalog_enabled(),
        }

    @_requires_catalog
    def catalog_list(self, query: dict) -> dict:
        try:
            payload = self._catalog().list_packages(
                type=query.get("type") or None, q=(query.get("q") or "")[:100] or None,
                lang=query.get("lang") or None, sort=query.get("sort") or "recent", cursor=query.get("cursor") or None,
                component=query.get("component") or None,
            )
        except _KNOWN as exc:
            return _error(exc)
        installed = self._installed_by_id()
        client = self._catalog()
        for item in payload["items"]:
            if isinstance(item, dict):
                item["installed"] = installed.get(item.get("id"), [])
                if not client.is_catalog_file(item.get("cover_url")):
                    item["cover_url"] = None
        return payload

    @_requires_catalog
    def catalog_detail(self, package_id: str) -> dict:
        client = self._catalog()
        try:
            detail = client.package(package_id)
        except _KNOWN as exc:
            return _error(exc)
        layouts = [row for row in detail.get("layouts") or [] if isinstance(row, dict) and isinstance(row.get("id"), str)]
        for row in layouts:
            if not client.is_catalog_file(row.get("cover_url")):
                row["cover_url"] = None
        detail["layouts"] = layouts
        installed = self._installed_by_id()
        ids = dict.fromkeys([detail.get("id"), *[row["id"] for row in layouts]])
        detail["installed"] = [row for package in ids for row in installed.get(package, [])]
        detail["installed"] += self._own_projects(set(ids))
        for row in detail["installed"]:
            row["layout"] = plates.layout_at(Path(row["root"])) if layouts else None
        if not client.is_catalog_file(detail.get("cover_url")):
            detail["cover_url"] = None
        detail["screenshots"] = [url for url in detail.get("screenshots") or [] if client.is_catalog_file(url)][:4]
        return detail

    def _own_projects(self, ids: set) -> list[dict]:
        """Os projetos de onde a pessoa publicou esta UI, que não vieram do catálogo."""
        rows = []
        for root in list_projects(self._projects_root()):
            settings = storage.peek_settings(root) or {}
            link = settings.get(PUBLISHED_KEY)
            if isinstance(settings.get(ci.CATALOG_KEY), dict) or not isinstance(link, dict) or link.get("package_id") not in ids:
                continue
            rows.append({
                **_installed_row({**link, "root": str(root), "project": str(settings.get("name") or root.name)}), "mine": True,
            })
        return rows

    def catalog_open_link(self, url: str) -> None:
        """Links externos (perfil, Discord, termos) só no navegador do sistema."""
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError("Só links https.")
        desktop.open_url(url)

    # ---- instalar ----------------------------------------------------------------------
    def _download_validated(self, package_id: str, folder: Path, *, preview: bool = False) -> tuple[cp.PackageContents, dict]:
        client = self._catalog()
        detail = client.package(package_id)
        download = detail["download"]
        sha = download.get("sha256")
        if not isinstance(sha, str) or len(sha) != 64:
            raise cc.CatalogError("bad_response", "sha256")
        size = download.get("size")
        limit = min(cc.MAX_PACKAGE, size) if isinstance(size, int) and size > 0 else cc.MAX_PACKAGE
        self._emit("catalog_step", {"step": "download"})
        archive = client.download(package_id, folder / "package.zip", max_size=limit, preview=preview)
        self._emit("catalog_step", {"step": "validate"})
        contents = cp.validate_package(archive, folder / "content", expected_sha256=sha)
        package = {
            "id": detail.get("id"), "sha256": sha, "author": (detail.get("author") or {}).get("name"),
            "family": detail.get("family") if contents.manifest.get("layout") else None,
        }
        return contents, package

    @_requires_catalog
    def catalog_install(self, package_id: str, mode: str = "install") -> dict:
        """Instala (`install`: projeto + F5) ou só cria o projeto (`edit`). Abre o projeto criado."""
        game = self._game_dir()
        if game is None:
            return {"error": "game_required"}
        folder = Path(tempfile.mkdtemp(prefix="gf-ui-catalog-"))
        try:
            contents, package = self._download_validated(package_id, folder)
            self._emit("catalog_step", {"step": "install"})
            if contents.manifest["type"] == "component":
                return {"error": "component_no_install"}  # vai para dentro de um projeto (ComponentsApi)
            if contents.manifest["type"] == "icons":
                # Ícones: ajuste por cima da pasta UI do jogo, sem projeto (catalog_icons).
                if mode != "install":
                    return {"error": "icons_no_project"}
                done = ck.install(contents, {**package, "id": package_id}, game_dir=game, root=self._projects_root())
                return {
                    "ok": True, "icons": True, "name": done["name"], "version": done["version"],
                    "copied": done["copied"], "count": len(done["files"]), "updated": done["updated"],
                }
            if contents.manifest["type"] == "texts":
                # Kit de textos: só os T_*.ini de data/Translate, sem projeto e sem UI (catalog_texts).
                if mode != "install":
                    return {"error": "texts_no_project"}
                done = ct.install(contents, {**package, "id": package_id}, game_dir=game, root=self._projects_root())
                return {
                    "ok": True, "texts": True, "name": done["name"], "version": done["version"],
                    "count": done["count"], "changed": done["changed"], "updated": done["updated"],
                    "text_warnings": done["warnings"][:20],
                }
            result = ci.install(
                contents, package, game_dir=game, projects_root=self._projects_root(), send_to_game=mode == "install",
                texts_disabled=self._manifest.is_disabled(remote_manifest.PUBLISH_TEXTS), progress=self._progress("catalog"),
            )
        except _KNOWN as exc:
            return _error(exc)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        ui_id = package.get("family") or package_id  # a UI, seja qual for a versão de HP e MP baixada
        mine = next((item for item in (getattr(self, "_published_cache", None) or (0, []))[1] if item["id"] == ui_id), None)
        if mine is not None:  # baixei de volta uma UI minha: o próximo envio é uma versão nova dela
            _save_published_meta(result.project.root, {
                "package_id": ui_id, "name": mine["name"], "version": contents.manifest["version"],
                "type": contents.manifest["type"],
            })
        self._open_path = None
        self._load_project(result.project.root)
        self._open_path = self._last_file()
        return {
            "ok": True,
            "root": str(result.project.root),
            "name": result.project.name,
            "published": result.published,
            "copied": result.copied,
            "texts_changed": result.texts_changed,
            "missing_official": result.missing_official[:20],
            "missing_count": len(result.missing_official),
            "text_warnings": result.text_warnings[:20],
            "select_in_launcher": result.select_in_launcher,
            "custom_name": result.project.custom_name,
            "state": self.shell_state(),
        }

    @_requires_catalog
    def catalog_installed(self) -> dict:
        """Pacotes instalados (projetos com origem no catálogo e pacotes de ícones), com versão nova e removidos."""
        rows = self._installed_rows()
        offline = False
        updates: dict[str, dict] = {}
        removed: set[str] = set()
        if rows:
            # A mesma UI em dois projetos: pergunta pela versão mais antiga, para nenhum ficar sem o aviso.
            unique: dict[str, str] = {}
            for row in rows:
                known = unique.get(row["package_id"])
                if known is None or _version_key(row["version"]) < _version_key(known):
                    unique[row["package_id"]] = row["version"]
            try:
                answer = self._catalog().updates([{"id": key, "version": value} for key, value in unique.items()])
                updates = {item["id"]: item for item in answer["updates"] if isinstance(item, dict) and "id" in item}
                removed = {item for item in answer["removed"] if isinstance(item, str)}
            except _KNOWN:
                offline = True
        hidden = self._hidden_ui_updates()
        for row in rows:
            update = updates.get(row["package_id"])
            row["update"] = {"version": update.get("version")} if update and update.get("version") != row["version"] else None
            if row["update"]:
                # Versão que saiu deste mesmo projeto: ele já é ela.
                sent = _published_meta(Path(row["root"])) or {}
                if sent.get("package_id") == row["package_id"] and _version_key(row["update"]["version"]) <= _version_key(sent.get("version")):
                    row["update"] = None
            row["removed"] = row["package_id"] in removed
            row["update_hidden"] = bool(row["update"]) and f"{row['root']}@{row['update']['version']}" in hidden
        self._mark_other_language(rows, offline)
        return {"items": rows, "offline": offline}

    def _hidden_ui_updates(self) -> list[str]:
        value = self._prefs.get("ui_updates_hidden")
        return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []

    def catalog_hide_updates(self, keys: list[str]) -> None:
        """"Agora não" da tela inicial: cala estas versões ("raiz@versão"); a próxima avisa de novo."""
        new = [str(key) for key in keys]
        self._prefs.set("ui_updates_hidden", [*(k for k in self._hidden_ui_updates() if k not in new), *new][-200:])

    def _mark_other_language(self, rows: list[dict], offline: bool) -> None:
        """Kit de textos de outro idioma (o launcher trocou depois de instalar): marca a linha e
        procura a variante do idioma atual na família (`variants` do detalhe). As edições do
        idioma antigo ficam guardadas (D13) e voltam quando o launcher voltar."""
        game = self._game_dir()
        current = text_data.current_language(game) if game is not None else None
        details: dict[str, dict | None] = {}
        for row in rows:
            language = row.get("language")
            row["other_language"] = bool(row.get("type") == "texts" and current and language and language != current)
            row["game_language"] = current
            row["variant"] = None
            if not row["other_language"] or offline or row.get("removed"):
                continue
            package_id = row["package_id"]
            if package_id not in details:
                try:
                    details[package_id] = self._catalog().package(package_id)
                except _KNOWN:
                    details[package_id] = None
            row["variant"] = _variant_for(details[package_id], current)

    @_requires_catalog
    def catalog_update(self, root: str, force: bool = False) -> dict:
        """Atualiza um instalado. Com mudanças locais devolve {"error": "local_changes"} até `force`.
        `root` = pasta do projeto, ou `icons:<id>` para um pacote de ícones."""
        if isinstance(root, str) and root.startswith(ICONS_ROOT):
            return self._update_icons(root[len(ICONS_ROOT):])
        if isinstance(root, str) and root.startswith(TEXTS_ROOT):
            return self._update_texts(root[len(TEXTS_ROOT):])
        project = Project.load(Path(root))
        origin = ci.origin(project.root)
        if origin is None:
            return {"error": "not_from_catalog"}
        if self._project is not None and self._is_current(project.root):
            project = self._project
        folder = Path(tempfile.mkdtemp(prefix="gf-ui-catalog-"))
        try:
            contents, package = self._download_validated(origin["package_id"], folder)
            self._emit("catalog_step", {"step": "install"})
            result = ci.update(
                project, contents, package, force=bool(force),
                texts_disabled=self._manifest.is_disabled(remote_manifest.PUBLISH_TEXTS), progress=self._progress("catalog"),
            )
        except _KNOWN as exc:
            return _error(exc)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return {
            "ok": True, "version": contents.manifest["version"], "published": result.published,
            "backup": str(result.version_backup) if result.version_backup else None,
            "text_warnings": result.text_warnings[:20], "state": self.shell_state(),
        }

    def _update_icons(self, package_id: str) -> dict:
        game = self._game_dir()
        if game is None:
            return {"error": "game_required"}
        folder = Path(tempfile.mkdtemp(prefix="gf-ui-catalog-"))
        try:
            contents, package = self._download_validated(package_id, folder)
            if contents.manifest["type"] != "icons":
                return {"error": "icons_not_icons"}
            self._emit("catalog_step", {"step": "install"})
            done = ck.install(contents, {**package, "id": package_id}, game_dir=game, root=self._projects_root())
        except _KNOWN as exc:
            return _error(exc)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return {"ok": True, "version": done["version"], "published": True, "backup": None, "text_warnings": [], "state": self.shell_state()}

    def _update_texts(self, package_id: str) -> dict:
        game = self._game_dir()
        if game is None:
            return {"error": "game_required"}
        folder = Path(tempfile.mkdtemp(prefix="gf-ui-catalog-"))
        try:
            contents, package = self._download_validated(package_id, folder)
            if contents.manifest["type"] != "texts":
                return {"error": "texts_not_texts"}
            self._emit("catalog_step", {"step": "install"})
            done = ct.install(contents, {**package, "id": package_id}, game_dir=game, root=self._projects_root())
        except _KNOWN as exc:
            return _error(exc)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return {
            "ok": True, "version": done["version"], "published": True, "backup": None,
            "text_warnings": done["warnings"][:20], "state": self.shell_state(),
        }

    def catalog_remove_texts(self, package_id: str) -> dict:
        """Tira um kit de textos: cada registro volta ao de outro kit ou ao que o jogo tinha."""
        game = self._game_dir()
        if game is None:
            return {"error": "game_required"}
        try:
            restored = ct.remove(str(package_id), game_dir=game, root=self._projects_root())
        except _KNOWN as exc:
            return _error(exc)
        return {"ok": True, "restored": restored}

    def catalog_reapply_texts(self) -> dict:
        """Grava de novo os kits de textos que uma atualização do jogo desfez (idioma atual)."""
        game = self._game_dir()
        if game is None:
            return {"error": "game_required"}
        skip: set[tuple[str, str]] = set()
        if self._project is not None:
            edits = text_data.load_edits(self._project.root, text_data.current_language(game))
            skip = {(name, record_id) for name, records in edits.items() for record_id in records}
        try:
            count = ct.reapply(game, self._projects_root(), skip=skip)
        except _KNOWN as exc:
            return _error(exc)
        return {"ok": True, "count": count}

    def catalog_remove_icons(self, package_id: str) -> dict:
        """Tira um pacote de ícones: cada ícone volta ao de outro pacote ou ao que o jogo tinha."""
        game = self._game_dir()
        if game is None:
            return {"error": "game_required"}
        try:
            restored = ck.remove(str(package_id), game_dir=game, root=self._projects_root())
        except _KNOWN as exc:
            return _error(exc)
        return {"ok": True, "restored": restored}

    # ---- ícones de skill (capa, detalhe) ----------------------------------------------------
    @_requires_catalog
    def catalog_icon_preview(self, package_id: str) -> dict:
        """Baixa e valida um pacote de ícones só para ver os ícones novos no detalhe (fica na memória)."""
        previews = self._icon_previews()
        if package_id in previews:
            return {"ok": True, "icons": previews[package_id][1].icon_files}
        folder = Path(tempfile.mkdtemp(prefix="gf-ui-icons-"))
        try:
            contents, _package = self._download_validated(str(package_id), folder, preview=True)
            if contents.manifest["type"] != "icons":
                raise ck.IconsError("not_icons")
        except _KNOWN as exc:
            shutil.rmtree(folder, ignore_errors=True)
            return _error(exc)
        while len(previews) >= ICON_PREVIEWS_MAX:
            old_folder, _ = previews.pop(next(iter(previews)))
            shutil.rmtree(old_folder, ignore_errors=True)
        previews[package_id] = (folder, contents)
        return {"ok": True, "icons": contents.icon_files}

    def catalog_icon_images(self, names: list[str], source: str = "project", project_root: str | None = None) -> list[dict]:
        """Ícones lado a lado: `before` (oficial do jogo), `after` (do projeto, `project`, ou de um
        pacote baixado para ver, `package:<id>`; `game` = só o oficial) e o nome da skill.
        PNG 32×32 em data URL; até ICON_IMAGES_MAX por chamada."""
        game = self._game_dir()
        root = self._projects_root()
        after_folder: Path | None = None
        if source == "project":
            project = self._resolve_submit_project(project_root)
            after_folder = cp.project_icon_folder(project) if project is not None else None
        elif isinstance(source, str) and source.startswith("package:"):
            preview = self._icon_previews().get(source[len("package:"):])
            after_folder = preview[1].folder / "ui" / cp.ICON_FOLDER if preview is not None else None
        skills = skill_icons.skill_names(game)
        result = []
        for name in [str(item) for item in names if isinstance(item, str)][:ICON_IMAGES_MAX]:
            if not name or "/" in name or "\\" in name or name in (".", "..") or not name.lower().endswith(".dds"):
                continue
            after = after_folder / name if after_folder is not None else None
            result.append({
                "name": name,
                "skill": skill_icons.skill_name(skills, name),
                "before": skill_icons.icon_data_url(skill_icons.official_icon(game, name, root)),
                "after": skill_icons.icon_data_url(after) if after is not None and after.is_file() else None,
            })
        return result

    # ---- login -------------------------------------------------------------------------
    @_requires_catalog
    def catalog_login(self) -> dict:
        """Abre o login do Discord no navegador do sistema; o resultado chega no evento "catalog_login"."""
        if getattr(self, "_catalog_login_thread", None) is not None and self._catalog_login_thread.is_alive():
            return {"status": "pending"}
        self._catalog_login_cancel = threading.Event()
        client = self._catalog()

        def work() -> None:
            try:
                result = client.login(
                    desktop.open_url, cancelled=self._catalog_login_cancel.is_set,
                    started=lambda start: self._emit("catalog_login", {"status": "opened", "login_url": start.get("login_url")}),
                )
            except _KNOWN as exc:
                result = {"status": "error", **_error(exc)}
            if result.get("status") == "ok":
                self._catalog_user = _user(result.get("user"))
                result = {"status": "ok", "user": self._catalog_user}
            self._emit("catalog_login", result)

        self._catalog_login_thread = threading.Thread(target=work, name="gf-ui-catalog-login", daemon=True)
        self._catalog_login_thread.start()
        return {"status": "pending"}

    def catalog_login_cancel(self) -> None:
        event = getattr(self, "_catalog_login_cancel", None)
        if event is not None:
            event.set()

    @_requires_catalog
    def catalog_me(self) -> dict:
        try:
            self._catalog_user = _user(self._catalog().me())
        except _KNOWN as exc:
            return _error(exc)
        return {"user": self._catalog_user}

    @_requires_catalog
    def catalog_logout(self) -> None:
        self._catalog().logout()
        self._catalog_user = None
        self._published_cache = None
        PublishedCache(self._projects_root()).clear()

    @_requires_catalog
    def catalog_like(self, package_id: str, liked: bool) -> dict:
        try:
            return self._catalog().like(package_id, bool(liked))
        except _KNOWN as exc:
            return _error(exc)

    @_requires_catalog
    def catalog_report(self, package_id: str, category: str, text: str) -> dict:
        try:
            self._catalog().report(package_id, category, str(text or ""))
        except _KNOWN as exc:
            return _error(exc)
        return {"ok": True}

    @_requires_catalog
    def catalog_my_packages(self) -> dict:
        try:
            return self._catalog().my_packages()
        except _KNOWN as exc:
            return _error(exc)

    @_requires_catalog
    def catalog_published(self, refresh: bool = False) -> dict:
        """Painel "Suas UIs publicadas": cada pacote meu, com miniatura, estado do último envio e os
        projetos deste PC ligados a ele. Sem `refresh` responde na hora com o que está guardado no PC, sem
        rede; `stale` diz que passou de PUBLISHED_TTL e vale chamar de novo com `refresh`."""
        client = self._catalog()
        if not client.logged_in():
            return {"logged_in": False, "items": [], "stale": False}
        cache, who = PublishedCache(self._projects_root()), owner(client.tokens.get())
        known = getattr(self, "_published_cache", None) or cache.load(who)
        if refresh:
            try:
                known = (time.time(), self._published_from_server(client, cache))
            except _KNOWN as exc:
                return _error(exc)
            cache.save(who, *known)
        self._published_cache = known
        at, items = known or (0.0, [])
        projects = self._projects_by_package(items)
        return {
            "logged_in": True,
            "stale": not 0 <= time.time() - at < PUBLISHED_TTL,
            "items": [{**item, "thumb": cache.thumb(item["cover_url"]), "projects": projects.get(item["id"], [])} for item in items],
        }

    def _published_expired(self) -> None:
        """Acabei de enviar algo: o painel mostra a lista guardada e já busca a nova."""
        known = getattr(self, "_published_cache", None)
        self._published_cache = (0.0, known[1]) if known else None

    def _published_from_server(self, client: cc.CatalogClient, cache: PublishedCache) -> list[dict]:
        packages: dict[str, dict] = {}
        rows = [row for row in client.my_packages().get("items") or [] if isinstance(row, dict)]
        rows.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)  # o envio mais novo primeiro
        for row in rows:
            if not isinstance(row.get("id"), str) or row.get("status") in ("uploading", "superseded") or row.get("layout"):
                continue
            item = packages.setdefault(row["id"], {
                "id": row["id"], "name": str(row.get("name") or row["id"]), "version": None, "type": row.get("type"),
                "removed": row.get("package_status") not in (None, "active"), "cover_url": None, "downloads": 0, "likes": 0,
                "submission": {"version": row.get("version"), "status": row.get("status"), "reason": row.get("reason")},
            })
            if row.get("status") == "approved" and item["version"] is None:
                item["version"] = row.get("version")
        items = [item for item in packages.values() if not item["removed"]][:PUBLISHED_MAX]

        def fill(item: dict) -> None:
            if item["version"] is None:
                return  # ainda na fila: não há página pública
            try:
                detail = client.package(item["id"])
            except _KNOWN:
                return
            cover, stats = detail.get("cover_url"), detail.get("stats") or {}
            item.update(
                name=str(detail.get("name") or item["name"]), version=detail.get("version") or item["version"],
                type=detail.get("type") or item["type"], language=detail.get("language"),
                cover_url=cover if client.is_catalog_file(cover) else None,
                downloads=stats.get("downloads") or 0, likes=stats.get("likes") or 0,
            )
            if item["cover_url"] and not cache.has_thumb(item["cover_url"]):
                try:
                    cache.add_thumb(item["cover_url"], client.catalog_file(item["cover_url"]))
                except _KNOWN:
                    pass  # fica sem miniatura até a próxima atualização

        with concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="gf-ui-published") as pool:
            list(pool.map(fill, items))
        return items

    def _projects_by_package(self, items: list[dict]) -> dict[str, list[dict]]:
        """Projetos ligados a cada pacote: pelo envio, pela instalação ou, sem vínculo nenhum, pelo nome."""
        def plain(name: object) -> str:
            return re.sub(r"[\W_]+", "", str(name or "")).lower()

        names = {plain(item["name"]): item["id"] for item in items if item.get("type") in (None, "ui", "partial")}
        found: dict[str, list[dict]] = {}
        for root in list_projects(self._projects_root()):
            settings = storage.peek_settings(root) or {}
            title = str(settings.get("name") or root.name)
            links = [settings.get(PUBLISHED_KEY), settings.get(ci.CATALOG_KEY)]
            link = next((value for value in links if isinstance(value, dict) and isinstance(value.get("package_id"), str)), None)
            package_id = (link.get("family") or link["package_id"]) if link else names.get(plain(title))
            if package_id:
                found.setdefault(package_id, []).append({
                    "root": str(root), "title": title, "version": link.get("version") if link else None,
                })
        return found

    @_requires_catalog
    def catalog_variant_parents(self, package_type: str) -> dict:
        """Pacotes aprovados meus do mesmo tipo, para mandar uma variante de idioma (`variant_of`).
        Usa `type`/`language`/`family` de `/v1/me/packages` para evitar chamadas extras."""
        try:
            mine = self._catalog().my_packages()
        except _KNOWN as exc:
            return _error(exc)
        ids: list[str] = []
        for item in mine.get("items") or []:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            if item.get("package_status") not in (None, "active") or item.get("status") == "removed":
                continue
            if item.get("layout"):
                continue  # a outra disposição de uma UI minha, não um pacote à parte
            item_type = item.get("type")
            if isinstance(item_type, str) and item_type != package_type:
                continue
            if item["id"] not in ids:
                ids.append(item["id"])
        result = []
        families: set[str] = set()
        for package_id in ids[:VARIANT_PARENTS_MAX]:
            try:
                detail = self._catalog().package(package_id)
            except _KNOWN:
                continue  # ainda na fila (sem versão aprovada) ou removido
            if detail.get("type") != package_type:
                continue
            family = detail.get("family") if isinstance(detail.get("family"), str) else detail.get("id")
            if family in families:
                continue  # uma linha por família (o principal, se for meu)
            families.add(family)
            variants = [v for v in detail.get("variants") or [] if isinstance(v, dict)]
            result.append({
                "id": family,
                "name": detail.get("name"),
                "language": detail.get("language"),
                "languages": sorted({v.get("language") for v in variants if isinstance(v.get("language"), str)} | (
                    {detail["language"]} if isinstance(detail.get("language"), str) else set())),
            })
        return {"items": result}

    # ---- enviar ------------------------------------------------------------------------
    def _resolve_submit_project(self, project_root: str | None) -> Project | None:
        """Resolve o projeto escolhido no envio (o aberto por padrão, ou outro dentro de projects_root)."""
        if not project_root:
            return self._project
        try:
            target = Path(project_root).resolve()
            projects_base = self._projects_root().resolve()
        except OSError:
            return None
        if self._project is not None and self._is_current(target):
            return self._project
        if target.parent != projects_base or not storage.is_project(target):
            return None
        try:
            mtime = (target / storage.PROJECT_DB).stat().st_mtime_ns
        except OSError:
            mtime = 0
        key = (str(target), mtime)
        cached = getattr(self, "_submit_project_cache", None)
        if cached is not None and cached[0] == key:
            return cached[1]
        try:
            loaded = Project.load(target)
        except (OSError, ValueError):
            return None
        self._submit_project_cache = (key, loaded)
        return loaded

    def catalog_submit_projects(self) -> list[dict]:
        """Lista todos os projetos válidos na pasta de projetos (o aberto primeiro)."""
        items = []
        for path in list_projects(self._projects_root()):
            current = bool(self._project is not None and self._is_current(path))
            items.append({"root": str(path), "name": path.name, "current": current})
        items.sort(key=lambda item: (not item["current"], item["name"].lower()))
        return items

    def catalog_submit_info(self, project_root: str | None = None) -> dict:
        """O que o formulário de envio precisa saber do projeto escolhido (ou do aberto)."""
        project = self._resolve_submit_project(project_root)
        if project is None:
            return {"error": "project_not_found" if project_root else "no_project"}
        try:
            shipped, _ = project.shipped_files()
        except OSError as exc:
            return {"error": "project_read", "detail": str(exc)}
        xml = [path.as_posix() for path in shipped if len(path.parts) == 1 and path.suffix.lower() == ".xml"]
        dds = [path.as_posix() for path in shipped if len(path.parts) == 1 and path.suffix.lower() == ".dds"]
        skipped = [
            path.as_posix() for path in shipped
            if path.as_posix() not in xml and path.as_posix() not in dds and path.parts[0].lower() != cp.ICON_FOLDER
        ]
        try:
            icons = [name for name, _path in cp.project_icons(project)]
        except OSError:
            icons = []
        skills = skill_icons.skill_names(project.game_dir) if icons else {}
        texts = cp.project_texts(project, None)
        origin = ci.origin(project.root) or {}
        game = project.game_dir
        sample = _text_sample(texts)
        suggestions = _cover_suggestions(project)
        account = self._submit_account(project)
        return {
            "name": project.name,
            "xml": xml,
            "dds": dds,
            "skipped": skipped,
            "extras": list(game_extras.files(project)),
            "components": components.available(project) if xml or dds else [],
            "texts": sum(len(records) for records in texts["files"].values()) if texts else 0,
            "icons": icons,
            "icon_skills": {name: skill for name in icons if (skill := skill_icons.skill_name(skills, name))},
            "text_sample": sample,
            "text_files": cp.text_counts(texts),
            "text_samples": cp.text_samples(texts),
            "cover_files": _cover_files(suggestions, xml),
            "cover_suggestions": suggestions,
            "cover_default": _cover_default(xml, suggestions, game),
            "game_language": text_data.current_language(game) if game is not None else None,
            "origin": {"package_id": origin.get("package_id"), "version": origin.get("version"), "name": origin.get("name")} if origin else None,
            "published": account["published"],
            "cover_size": COVER_SIZE,
            "bottom": {
                "available": alt_layout.available(project),
                "model": account["model"],
                "layout": plates.current(project),
                "paired": self._paired(project, account),
            },
        }

    def _from_account(self, published: dict | None, origin: dict, model: str | None) -> dict:
        """O vínculo com a publicação, confirmado pela conta: um projeto baixado de volta não o tem guardado.

        Quem diz que a UI é da pessoa é o servidor (`/v1/me/packages`); nada disso vai no pacote. `other`: o pacote
        da outra versão de HP e MP, para buscar a placa dela quando o projeto não a tem.
        """
        found = {"published": published, "model": model, "other": None}
        package_id = (published or {}).get("package_id") or origin.get("family") or origin.get("package_id")
        if not package_id or not self._catalog_enabled():
            return found
        try:
            client = self._catalog()
            if not client.logged_in():
                return found
            rows = [
                row for row in client.my_packages().get("items") or []
                if isinstance(row, dict) and "removed" not in (row.get("package_status"), row.get("status"))
            ]
            linked = next((row for row in rows if row.get("id") == package_id), None)
            if linked is not None and linked.get("layout") == alt_layout.LAYOUT:
                package_id = linked.get("family")  # projeto antigo, que só conhecia o pacote de baixo
            # O envio mais novo primeiro; um recusado não gasta o número da versão.
            row = next((item for item in rows if item.get("id") == package_id and item.get("status") != "rejected"), None)
            if row is None:
                return found
            found["published"] = {"package_id": package_id, "name": row.get("name"), "version": row.get("version"), "type": row.get("type")}
            detail = client.package(package_id)
            layouts = {str(item.get("layout")): item for item in detail.get("layouts") or [] if isinstance(item, dict)}
            found["other"] = {name: str(item["id"]) for name, item in layouts.items() if isinstance(item.get("id"), str)} or None
            if model is None and published is None and found["other"] and alt_layout.LAYOUT in found["other"]:
                files = client.package(found["other"][alt_layout.LAYOUT]).get("files") or {}
                names = (_BOTTOM_MODEL.fullmatch(str(name).lower()) for name in files.get("dds") or [])
                found["model"] = next((name[1] for name in names if name), None)
        except _KNOWN:
            pass  # sem internet, ou ainda sem versão aprovada: vale o que o projeto guarda
        return found

    def _submit_account(self, project: Project) -> dict:
        return self._from_account(
            _published_meta(project.root), ci.origin(project.root) or {},
            storage.ProjectStore(project.root).settings().get(alt_layout.MODEL_KEY),
        )

    @staticmethod
    def _paired(project: Project, account: dict) -> bool:
        """As duas versões de HP e MP já existem: guardadas no projeto ou, se só há a de baixo, no catálogo."""
        layout = plates.current(project)
        if plates.stored(project, plates.other(layout)) is not None:
            return True
        return layout == plates.BOTTOM and plates.TOP in (account["other"] or {})

    @contextlib.contextmanager
    def _plate_source(self, project: Project, layout: str, package_id: str | None):
        """A pasta com a outra placa e o pacote dela: a guardada no projeto ou a do pacote irmão."""
        origin = ci.origin(project.root)
        saved = plates.stored_package(project, layout)
        if plates.stored(project, layout) is not None and (
            origin is None or not saved or saved.get("version") == origin.get("version") or not package_id
        ):
            yield plates.stored(project, layout), saved
            return
        if not package_id:
            raise ci.InstallError("no_other_layout")
        folder = Path(tempfile.mkdtemp(prefix="gf-ui-catalog-"))
        try:
            # É a mesma UI que a pessoa já baixou: não conta outro download.
            contents, package = self._download_validated(package_id, folder, preview=True)
            if (contents.manifest.get("layout") or plates.TOP) != layout:
                raise ci.InstallError("no_other_layout")
            yield contents.folder, {"package_id": package["id"], "version": contents.manifest["version"], "sha256": package["sha256"]}
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def catalog_switch_layout(self, root: str, layout: str, package_id: str | None = None) -> dict:
        """Troca HP e MP de lugar no mesmo projeto e o abre. `package_id`: o pacote da outra versão."""
        if layout not in plates.LAYOUTS:
            return {"error": "no_other_layout"}
        project = self._project if self._project is not None and self._is_current(Path(root)) else Project.load(Path(root))
        backup = None
        try:
            if plates.current(project) != layout:
                origin = ci.origin(project.root)
                with self._plate_source(project, layout, package_id) as (folder, package):
                    if origin is not None and package.get("version") and package["version"] != origin.get("version"):
                        # O resto da UI ainda é da versão antiga: o aviso de atualização continua.
                        package = {**package, "version": origin.get("version")}
                    _files, backup = plates.switch(project, layout, folder, package)
        except _KNOWN as exc:
            return _error(exc)
        self._open_path = None
        self._load_project(project.root)
        self._open_path = self._last_file()
        return {"ok": True, "name": project.name, "backup": str(backup) if backup else None, "state": self.shell_state()}

    def catalog_component_cover(self, kind: str, project_root: str | None = None) -> dict:
        """A capa de um componente: a peça de perto (PNG 1280×768)."""
        project = self._resolve_submit_project(project_root)
        if project is None or kind not in components.available(project):
            return {"error": "no_project"}
        return {"image": "data:image/png;base64," + base64.b64encode(components.cover(project, kind)).decode("ascii")}

    def catalog_bottom_models(self, project_root: str | None = None) -> dict:
        """Modelos da versão com HP e MP embaixo, com miniatura nas cores do projeto."""
        from .. import theme_scene

        project = self._resolve_submit_project(project_root)
        if project is None or not alt_layout.available(project):
            return {"error": "no_project"}
        return {"models": theme_scene.hud_models(alt_layout.recipe(project), (alt_layout.LAYOUT,))[alt_layout.LAYOUT]}

    def catalog_bottom_photo(self, model: str, project_root: str | None = None) -> dict:
        """A fotinha da versão com HP e MP embaixo, como vai aparecer no catálogo."""
        project = self._resolve_submit_project(project_root)
        if project is None or not alt_layout.available(project):
            return {"error": "no_project"}
        with alt_layout.project_with_plate_below(project, model) as below:
            image = cs.cover_from_png(alt_layout.photo(below))
        return {"image": f"data:{image.content_type};base64," + base64.b64encode(image.data).decode("ascii")}

    def _bottom_package(self, client: cc.CatalogClient, main_id: str) -> str | None:
        """O pacote "HP e MP embaixo" que já existe para esta UI, aprovado ou na fila."""
        for row in client.my_packages().get("items") or []:
            if (
                isinstance(row, dict) and row.get("layout") == alt_layout.LAYOUT and row.get("family") == main_id
                and row.get("package_status") != "removed" and row.get("status") != "removed"
            ):
                return row.get("id")
        return None

    def _prepare_bottom(self, project: Project, meta: dict, model: str) -> tuple[cs.Prepared, list[cs.EncodedImage]]:
        """O pacote completo com a placa embaixo e as duas fotinhas da escolha (embaixo, em cima)."""
        above = cs.cover_from_png(alt_layout.photo(project))
        with alt_layout.project_with_plate_below(project, model) as below:
            return self._prepare_below(below, meta), [cs.cover_from_png(alt_layout.photo(below)), above]

    def _prepare_below(self, below: Project, meta: dict) -> cs.Prepared:
        name = meta["name"][:cp.NAME_MAX - len(ci.BOTTOM_SUFFIX)].rstrip() + ci.BOTTOM_SUFFIX
        return cs.prepare(below, {**meta, "name": name, "layout": alt_layout.LAYOUT}, self._progress("catalog"))

    def _prepare_pair(self, project: Project, meta: dict) -> tuple[cs.Prepared, cs.Prepared, list[cs.EncodedImage]]:
        """As duas versões de um projeto que tem as duas placas, seja qual for a que vale agora."""
        layout = plates.current(project)
        wanted = plates.other(layout)
        packages = self._submit_account(project)["other"] or {}
        with (
            self._plate_source(project, wanted, packages.get(wanted)) as (folder, _package),
            plates.with_layout(project, wanted, folder) as copy,
        ):
            above, below = (project, copy) if layout == plates.TOP else (copy, project)
            photos = [cs.cover_from_png(alt_layout.photo(item)) for item in (below, above)]
            prepared = cs.prepare(above, meta, self._progress("catalog"))
            try:
                return prepared, self._prepare_below(below, meta), photos
            except BaseException:
                shutil.rmtree(prepared.folder, ignore_errors=True)
                raise

    def catalog_cover_scenes(self, files: list[str], project_root: str | None = None) -> list[dict]:
        """Cenas das janelas escolhidas em 1280×768, cada uma onde o jogo a põe (as mesmas regras
        do Preview do jogo: ancoradas, centralizadas, X/Y do XML). Ordem de desenho: as fixas na
        tela primeiro, as centralizadas por cima."""
        from ..canvas_document import PreviewContext, describe_scene
        from ..text_preview import layer_text
        from ..xml_document import DocumentError

        project = self._resolve_submit_project(project_root)
        if project is None:
            return []
        names = [str(item) for item in files if isinstance(item, str) and item and "/" not in item and "\\" not in item]
        names = sorted(names[:COVER_SCENE_LIMIT], key=lambda name: game_layout.placement(name, project.game_dir) == "centered")
        scenes = []
        assets = getattr(self, "_canvas_assets", None)
        is_open = self._project is not None and self._is_current(project.root)
        for name in names:
            path = project.ui_dir / name
            try:
                project.resolve(name)  # recusa caminho fora da pasta UI
                document = project.load_document(path)
                context = PreviewContext.load(path, tuple(COVER_SIZE), saved_positions=False)
            except (OSError, ValueError, DocumentError):
                continue
            scene = describe_scene(document, context)
            for item, element in zip(scene["elements"], document.elements, strict=True):
                item["layer_text"] = layer_text(element, {})
            if assets is not None:
                asset = self.asset_base(str(path)) if is_open else assets.base(path.parent, watch=False, project=project)
            else:
                asset = ""
            scenes.append({"name": name, "base": asset, "scene": scene})
        return scenes

    def catalog_cover_studio(self, project_root: str | None = None) -> dict:
        """Monta a cena editável da capa automática (1700×1020) do projeto escolhido ou aberto."""
        project = self._resolve_submit_project(project_root)
        if project is None:
            return {"error": "project_not_found" if project_root else "no_project"}
        try:
            return cover_studio.build(project, project.name)
        except (OSError, ValueError, RuntimeError) as exc:
            return {"error": "cover_studio_failed", "detail": str(exc)}

    def catalog_pick_screenshot(self) -> dict | None:
        """Escolhe uma captura; ela é reduzida e regravada já aqui. Volta só uma miniatura."""
        chosen = self._ask_path("open", Path.home() / "Pictures", ("Imagens (*.png;*.jpg;*.jpeg;*.webp;*.bmp)",))
        if chosen is None:
            return None
        shots = self._catalog_screens()
        if len(shots) >= cs.MAX_SCREENSHOTS:
            return {"error": "submit_too_many_screenshots"}
        try:
            image = cs.screenshot_from_file(chosen)
            thumb = cs.thumbnail_data_url(image)
        except _KNOWN as exc:
            return _error(exc)
        token = secrets.token_hex(8)
        shots[token] = image
        return {"token": token, "thumb": thumb, "size": len(image.data), "name": chosen.name}

    def catalog_screenshot_image(self, token: str) -> str | None:
        """A captura escolhida inteira (já reduzida e regravada), para ver maior no formulário."""
        image = self._catalog_screens().get(str(token))
        if image is None:
            return None
        return f"data:{image.content_type};base64," + base64.b64encode(image.data).decode("ascii")

    def catalog_remove_screenshot(self, token: str) -> None:
        self._catalog_screens().pop(str(token), None)

    def catalog_pick_cover(self) -> dict | None:
        """Escolhe uma imagem personalizada para a capa principal; reduz e regrava sem EXIF."""
        chosen = self._ask_path("open", Path.home() / "Pictures", ("Imagens (*.png;*.jpg;*.jpeg;*.webp;*.bmp)",))
        if chosen is None:
            return None
        try:
            image = cs.screenshot_from_file(chosen)
        except _KNOWN as exc:
            return _error(exc)
        token = secrets.token_hex(8)
        covers = self._catalog_covers()
        covers.clear()
        covers[token] = image
        preview = f"data:{image.content_type};base64," + base64.b64encode(image.data).decode("ascii")
        return {"token": token, "preview": preview, "size": len(image.data), "name": chosen.name}

    def catalog_remove_cover(self, token: str) -> None:
        self._catalog_covers().pop(str(token), None)

    @_requires_catalog
    def catalog_submit(self, form: dict, cover_png: str, screenshots: list[str], project_root: str | None = None) -> dict:
        """Gera o pacote, sobe tudo pelos links temporários e confirma o envio (fila)."""
        project = self._resolve_submit_project(project_root)
        if project is None:
            return {"error": "project_not_found" if project_root else "no_project"}
        custom_prefix = "custom:"
        prefix = "data:image/png;base64,"
        cover_token: str | None = None
        cover_image: cs.EncodedImage | None = None
        png: bytes | None = None
        if isinstance(cover_png, str) and cover_png.startswith(custom_prefix):
            cover_token = cover_png[len(custom_prefix):]
            cover_image = self._catalog_covers().get(cover_token)
            if cover_image is None:
                return {"error": "submit_bad_cover"}
        else:
            if not isinstance(cover_png, str) or not cover_png.startswith(prefix) or len(cover_png) > 12 * 1024 * 1024:
                return {"error": "submit_bad_cover"}
            try:
                png = base64.b64decode(cover_png[len(prefix):], validate=True)
            except ValueError:
                return {"error": "submit_bad_cover"}
        meta = {
            "name": str(form.get("name") or "").strip(),
            "type": form.get("type"),
            "version": str(form.get("version") or "1.0.0").strip(),
            "summary": str(form.get("summary") or ""),
            "description": str(form.get("description") or ""),
            "language": form.get("language") or None,
            "based_on": form.get("based_on") or None,
            "allows_derivatives": bool(form.get("allows_derivatives", True)),
            "samples": form.get("samples") if isinstance(form.get("samples"), list) else [],
        }
        if meta["type"] == "partial" and isinstance(form.get("files"), list):
            meta["files"] = [str(name) for name in form["files"]]
        if meta["type"] == "component":
            meta["component"] = form.get("component")
        shots = self._catalog_screens()
        images = [shots[token] for token in screenshots if token in shots]
        model = form.get("bottom_model") if meta["type"] == "ui" else None
        model = model if isinstance(model, str) and alt_layout.available(project) else None
        pair = meta["type"] == "ui" and bool(form.get("pair"))
        if pair:
            model = None  # as placas são as do projeto
        prepared = bottom = None
        try:
            cover = cover_image if cover_image is not None else cs.cover_from_png(png)
            self._emit("catalog_step", {"step": "package"})
            if pair:
                prepared, bottom, photos = self._prepare_pair(project, meta)
            else:
                prepared = cs.prepare(project, meta, self._progress("catalog"))
            if model:  # as duas ficam prontas antes de subir a primeira
                bottom, photos = self._prepare_bottom(project, meta, model)
            result = cs.submit(
                self._catalog(), prepared, cover, images,
                package_id=form.get("package_id") or None, terms_accepted=bool(form.get("terms")),
                variant_of=None if form.get("package_id") else _variant_id(form.get("variant_of")),
                step=lambda step, done, total: self._emit("catalog_step", {"step": f"upload_{step}", "done": done, "total": total}),
            )
            if bottom is not None:
                result["bottom_error"] = self._submit_bottom(result["package_id"], bottom, photos)
        except _KNOWN as exc:
            return _error(exc)
        finally:
            for item in (prepared, bottom):
                if item is not None:
                    shutil.rmtree(item.folder, ignore_errors=True)
        store = storage.ProjectStore(project.root)
        if meta["type"] == "ui" and not pair and store.settings().get(alt_layout.MODEL_KEY) != model:
            store.save_settings_values({**store.settings(), alt_layout.MODEL_KEY: model})
        shots.clear()
        self._published_expired()
        if cover_token is not None:
            self._catalog_covers().pop(cover_token, None)
        # Uma peça não é a UI do projeto: o vínculo do último envio da UI continua.
        if isinstance(result.get("package_id"), str) and result["package_id"] and meta["type"] != "component":
            _save_published_meta(project.root, {
                "package_id": result["package_id"],
                "name": meta["name"],
                "version": meta["version"],
                "type": meta["type"],
            })
        return {"ok": True, **result}

    def _submit_bottom(self, main_id: str, prepared: cs.Prepared, photos: list[cs.EncodedImage]) -> dict | None:
        """Sobe a versão de baixo junto da principal, que já foi: uma falha aqui volta como aviso."""
        try:
            client = self._catalog()
            existing = self._bottom_package(client, main_id)
            cs.submit(
                client, prepared, photos[0], photos[1:], package_id=existing, terms_accepted=True,
                variant_of=None if existing else main_id,
                step=lambda step, done, total: self._emit("catalog_step", {"step": f"upload_{step}", "done": done, "total": total}),
            )
        except _KNOWN as exc:
            return _error(exc)
        return None

    # ---- moderação ---------------------------------------------------------------------
    def _mod_lock(self) -> threading.Lock:
        lock = getattr(self, "_mod_state_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._mod_state_lock = lock
        return lock

    def _mod_reviews_map(self) -> dict[str, dict]:
        reviews = getattr(self, "_mod_reviews", None)
        if reviews is None:
            reviews = {}
            self._mod_reviews = reviews
        return reviews

    def _mod_prepare_state(self) -> dict[str, dict]:
        state = getattr(self, "_mod_prepare_statuses", None)
        if state is None:
            state = {}
            self._mod_prepare_statuses = state
        return state

    def _mod_futures_map(self) -> dict[str, concurrent.futures.Future]:
        futures = getattr(self, "_mod_futures", None)
        if futures is None:
            futures = {}
            self._mod_futures = futures
        return futures

    def _mod_pool(self) -> concurrent.futures.ThreadPoolExecutor:
        pool = getattr(self, "_mod_executor", None)
        if pool is None:
            pool = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="stz-mod-prep")
            self._mod_executor = pool
        return pool

    def _mod_prepare_snapshot(self) -> dict[str, dict]:
        with self._mod_lock():
            return {vid: dict(info) for vid, info in self._mod_prepare_state().items()}

    def _set_mod_status(
        self,
        vid: str,
        status: str,
        *,
        done: int = 0,
        total: int = 0,
        error: str | None = None,
        emit: bool = True,
    ) -> dict:
        entry = {"version_id": vid, "status": status, "done": done, "total": total, "error": error}
        with self._mod_lock():
            self._mod_prepare_state()[vid] = entry
        if emit:
            self._emit("mod_prepare_progress", dict(entry))
        return entry

    def _clear_mod_review(self, version_id: str | None = None) -> None:
        sessions_to_clean: list[cm.ReviewSession] = []
        with self._mod_lock():
            reviews = self._mod_reviews_map()
            statuses = self._mod_prepare_state()
            futures = self._mod_futures_map()
            if version_id is not None:
                vid = str(version_id)
                entry = reviews.pop(vid, None)
                if entry is not None:
                    sessions_to_clean.append(entry["session"])
                statuses.pop(vid, None)
                futures.pop(vid, None)
                if getattr(self, "_mod_active_review", None) == vid:
                    self._mod_active_review = None
            else:
                self._mod_gen = getattr(self, "_mod_gen", 0) + 1
                for future in futures.values():
                    future.cancel()
                futures.clear()
                for entry in reviews.values():
                    sessions_to_clean.append(entry["session"])
                reviews.clear()
                statuses.clear()
                self._mod_active_review = None
        for session in sessions_to_clean:
            session.cleanup()

    def _build_mod_payload(self, client: cc.CatalogClient, detail: dict, session: cm.ReviewSession) -> dict:
        links = detail.get("links") if isinstance(detail.get("links"), dict) else {}
        dds_list = [item.to_dict() for item in session.sorted_dds()]
        cover = links.get("cover") if client.is_catalog_file(links.get("cover")) else None
        shots = [
            url for url in (links.get("screenshots") or [])
            if client.is_catalog_file(url)
        ]
        skills = skill_icons.skill_names(self._game_dir())
        icon_skills = {
            name: label
            for name in session.icon_files
            if (label := skill_icons.skill_name(skills, name))
        }
        return {
            "id": detail.get("id"),
            "package_id": detail.get("package_id"),
            "version": detail.get("version"),
            "status": detail.get("status"),
            "name": detail.get("name"),
            "summary": detail.get("summary") or "",
            "description": detail.get("description") or "",
            "type": detail.get("type"),
            "language": detail.get("language"),
            "package_status": detail.get("package_status"),
            "current_version_id": detail.get("current_version_id"),
            "author": detail.get("author") or {},
            "flags": detail.get("flags") or [],
            "sha256": detail.get("sha256"),
            "size": detail.get("size") or 0,
            "links": {"cover": cover, "screenshots": shots},
            "review": {
                "dds": dds_list,
                "xml": session.xml_files,
                "icons": session.icon_files,
                "icon_skills": icon_skills,
                "texts": session.text_rows,
                "counts": {
                    "dds_total": len(dds_list),
                    "dds_new": sum(1 for item in dds_list if item["is_new"]),
                    "dds_unused": sum(1 for item in dds_list if item["has_unused_changes"]),
                    "xml": len(session.xml_files),
                    "icons": len(session.icon_files),
                    "texts": len(session.text_rows),
                },
            },
        }

    def _prepare_mod_entry(
        self,
        version_id: str,
        *,
        gen: int,
        emit_queue: bool,
        modal_progress=None,
    ) -> dict:
        vid = str(version_id)
        with self._mod_lock():
            if getattr(self, "_mod_gen", 0) != gen:
                return {"error": "cancelled"}
        self._set_mod_status(vid, "preparing", done=0, total=0, error=None, emit=emit_queue)
        client = self._catalog()
        try:
            detail = client.mod_submission(vid)
        except _KNOWN as exc:
            err = _error(exc)
            self._set_mod_status(vid, "error", error=err.get("error"), emit=emit_queue)
            return err
        links = detail.get("links") if isinstance(detail.get("links"), dict) else {}
        package_url = links.get("package")
        if not isinstance(package_url, str) or not package_url:
            err = {"error": "bad_response"}
            self._set_mod_status(vid, "error", error="bad_response", emit=emit_queue)
            return err

        last_emit = [0.0]

        def on_progress(done: int, total: int) -> None:
            if modal_progress is not None:
                modal_progress(done, total)
            if emit_queue:
                now = time.monotonic()
                should_emit = done == 0 or done >= total or (now - last_emit[0]) >= 0.12
                if should_emit:
                    last_emit[0] = now
                self._set_mod_status(vid, "preparing", done=done, total=total, error=None, emit=should_emit)

        tmp_dir = Path(tempfile.mkdtemp(prefix="stz-mod-zip-"))
        zip_path = tmp_dir / "package.zip"
        try:
            client.mod_download(package_url, zip_path)
            session = cm.prepare_review(
                str(detail.get("id") or vid),
                zip_path,
                expected_sha256=detail.get("sha256") if isinstance(detail.get("sha256"), str) else None,
                game_dir=self._game_dir(),
                projects_root=self._projects_root(),
                progress=on_progress,
            )
        except _KNOWN as exc:
            err = _error(exc)
            self._set_mod_status(vid, "error", error=err.get("error"), emit=emit_queue)
            return err
        except Exception as exc:
            self._set_mod_status(vid, "error", error=str(exc), emit=emit_queue)
            raise
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        payload = self._build_mod_payload(client, detail, session)
        total_dds = payload["review"]["counts"]["dds_total"]
        with self._mod_lock():
            if getattr(self, "_mod_gen", 0) != gen:
                session.cleanup()
                return {"error": "cancelled"}
            reviews = self._mod_reviews_map()
            evicted = reviews.pop(vid, None)
            reviews[vid] = {"session": session, "payload": payload}
            # Preserve insertion order; evict oldest non-active entry only if cache exceeds limit.
            active_vid = getattr(self, "_mod_active_review", None)
            while len(reviews) > MAX_CACHED_MOD_REVIEWS:
                victim = next((key for key in reviews if key != active_vid and key != vid), None)
                if victim is None:
                    break
                old = reviews.pop(victim, None)
                self._mod_prepare_state().pop(victim, None)
                self._mod_futures_map().pop(victim, None)
                if old is not None:
                    old["session"].cleanup()
        if evicted is not None:
            evicted["session"].cleanup()
        self._set_mod_status(vid, "ready", done=total_dds, total=total_dds, error=None, emit=emit_queue)
        return payload

    @_requires_catalog
    def catalog_mod_queue(self) -> dict:
        try:
            return self._catalog().mod_queue()
        except _KNOWN as exc:
            return _error(exc)

    @_requires_catalog
    def catalog_mod_reports(self) -> dict:
        try:
            return self._catalog().mod_reports()
        except _KNOWN as exc:
            return _error(exc)

    @_requires_catalog
    def catalog_mod_prepare_queue(self, version_ids: list[str]) -> dict:
        """Prepara várias revisões da fila em paralelo em segundo plano."""
        ids: list[str] = []
        seen: set[str] = set()
        for raw in version_ids or []:
            if isinstance(raw, str):
                vid = raw.strip()
                if vid and vid not in seen:
                    seen.add(vid)
                    ids.append(vid)
                    if len(ids) >= MAX_CACHED_MOD_REVIEWS:
                        break
        to_emit: list[dict] = []
        with self._mod_lock():
            gen = getattr(self, "_mod_gen", 0)
            reviews = self._mod_reviews_map()
            futures = self._mod_futures_map()
            statuses = self._mod_prepare_state()
            pool = self._mod_pool()
            for vid in ids:
                if vid in reviews:
                    continue
                existing = futures.get(vid)
                if existing is not None and not existing.done():
                    continue
                entry = {"version_id": vid, "status": "queued", "done": 0, "total": 0, "error": None}
                statuses[vid] = entry
                to_emit.append(dict(entry))
                futures[vid] = pool.submit(self._prepare_mod_entry, vid, gen=gen, emit_queue=True)
        for entry in to_emit:
            self._emit("mod_prepare_progress", entry)
        return {"ok": True, "statuses": self._mod_prepare_snapshot()}

    def catalog_mod_prepare_status(self) -> dict:
        return {"statuses": self._mod_prepare_snapshot()}

    @_requires_catalog
    def catalog_mod_open(self, version_id: str) -> dict:
        """Abre a revisão (instantâneo se já preparada em cache; senão aguarda ou prepara agora)."""
        vid = str(version_id)
        future: concurrent.futures.Future | None = None
        with self._mod_lock():
            entry = self._mod_reviews_map().get(vid)
            if entry is not None:
                self._mod_active_review = vid
                return entry["payload"]
            cand = self._mod_futures_map().get(vid)
            if cand is not None and not cand.done():
                future = cand
            gen = getattr(self, "_mod_gen", 0)
        if future is not None:
            result = future.result()
            with self._mod_lock():
                entry = self._mod_reviews_map().get(vid)
                if entry is not None:
                    self._mod_active_review = vid
                    return entry["payload"]
            return result if isinstance(result, dict) else {"error": "bad_response"}
        result = self._prepare_mod_entry(
            vid,
            gen=gen,
            emit_queue=True,
            modal_progress=self._progress("catalog"),
        )
        if "error" not in result:
            with self._mod_lock():
                self._mod_active_review = vid
        return result

    def catalog_mod_close(self, version_id: str | None = None) -> dict:
        self._clear_mod_review(str(version_id) if version_id else None)
        return {"ok": True}

    def _get_mod_session(self, version_id: str | None = None) -> cm.ReviewSession | None:
        with self._mod_lock():
            vid = str(version_id) if version_id else getattr(self, "_mod_active_review", None)
            if not vid:
                return None
            entry = self._mod_reviews_map().get(vid)
            return entry["session"] if entry is not None else None

    def catalog_mod_dds(self, name: str, version_id: str | None = None) -> dict:
        session = self._get_mod_session(version_id)
        if session is None:
            return {"error": "no_review"}
        try:
            return cm.render_dds_review(session, str(name))
        except ValueError as exc:
            return {"error": "not_found", "detail": str(exc)}

    def catalog_mod_icon_images(self, names: list[str], version_id: str | None = None) -> list[dict]:
        session = self._get_mod_session(version_id)
        if session is None:
            return []
        game = self._game_dir()
        root = self._projects_root()
        after_folder = session.folder / "ui" / cp.ICON_FOLDER
        skills = skill_icons.skill_names(game)
        result = []
        for name in [str(item) for item in names if isinstance(item, str)][:ICON_IMAGES_MAX]:
            if not name or "/" in name or "\\" in name or name in (".", "..") or not name.lower().endswith(".dds"):
                continue
            after = after_folder / name
            result.append({
                "name": name,
                "skill": skill_icons.skill_name(skills, name),
                "before": skill_icons.icon_data_url(skill_icons.official_icon(game, name, root)),
                "after": skill_icons.icon_data_url(after) if after.is_file() else None,
            })
        return result

    @_requires_catalog
    def catalog_mod_approve(self, version_id: str, badges: list[str]) -> dict:
        try:
            result = self._catalog().mod_approve(str(version_id), [str(b) for b in (badges or [])])
        except _KNOWN as exc:
            return _error(exc)
        self._clear_mod_review(str(version_id))
        return {"ok": True, **result}

    @_requires_catalog
    def catalog_mod_reject(self, version_id: str, reason: str) -> dict:
        clean = str(reason or "").strip()
        if len(clean) < 3:
            return {"error": "reason_too_short"}
        try:
            result = self._catalog().mod_reject(str(version_id), clean)
        except _KNOWN as exc:
            return _error(exc)
        self._clear_mod_review(str(version_id))
        return {"ok": True, **result}

    @_requires_catalog
    def catalog_mod_package_status(self, package_id: str, action: str) -> dict:
        try:
            result = self._catalog().mod_package_status(str(package_id), str(action))
        except ValueError as exc:
            return {"error": "bad_action", "detail": str(exc)}
        except _KNOWN as exc:
            return _error(exc)
        return {"ok": True, **result}

    @_requires_catalog
    def catalog_mod_rarity(self, package_id: str, rarity: str | None) -> dict:
        try:
            result = self._catalog().mod_rarity(str(package_id), str(rarity) if rarity else None)
        except ValueError as exc:
            return {"error": "bad_action", "detail": str(exc)}
        except _KNOWN as exc:
            return _error(exc)
        return {"ok": True, **result}

    @_requires_catalog
    def catalog_mod_ban(self, user_id: str) -> dict:
        try:
            result = self._catalog().mod_ban(str(user_id))
        except _KNOWN as exc:
            return _error(exc)
        return {"ok": True, **result}


def _user(data: Any) -> dict | None:
    if not isinstance(data, dict):
        return None
    return {key: data.get(key) for key in ("id", "name", "avatar_url", "role")}


def _published_meta(project_root: Path) -> dict | None:
    if not storage.is_project(project_root):
        return None
    value = storage.ProjectStore(project_root).settings().get(PUBLISHED_KEY)
    if not isinstance(value, dict) or not isinstance(value.get("package_id"), str):
        return None
    return value


def _save_published_meta(project_root: Path, data: dict) -> None:
    if not storage.is_project(project_root):
        return
    store = storage.ProjectStore(project_root)
    values = store.settings()
    values[PUBLISHED_KEY] = data
    store.save_settings_values(values)


def _variant_id(value: object) -> str | None:
    """ID de pacote para `variant_of` (a mesma regra do servidor, que confere de novo)."""
    if isinstance(value, str) and VARIANT_ID.fullmatch(value.strip()):
        return value.strip()
    return None


def _variant_for(detail: dict | None, language: str | None) -> dict | None:
    """A variante da família no idioma pedido ({"id", "language"}), se houver."""
    if not detail or not language:
        return None
    for variant in detail.get("variants") or []:
        if isinstance(variant, dict) and variant.get("language") == language and isinstance(variant.get("id"), str):
            return {"id": variant["id"], "language": language}
    return None


ICONS_ROOT = "icons:"  # "root" de um pacote de ícones na lista de instalados (não é projeto)


def _icons_row(row: dict) -> dict:
    return {
        "root": f"{ICONS_ROOT}{row.get('package_id')}",
        "project": None,
        "package_id": row.get("package_id"),
        "name": row.get("name"),
        "version": row.get("version"),
        "type": "icons",
        "language": None,
        "installed_at": row.get("installed_at"),
        "sent": True,
        "count": len(row.get("files") or []),
    }


TEXTS_ROOT = "texts:"  # "root" de um kit de textos na lista de instalados (não é projeto)


def _texts_row(row: dict, status: dict) -> dict:
    return {
        "root": f"{TEXTS_ROOT}{row.get('package_id')}",
        "project": None,
        "package_id": row.get("package_id"),
        "name": row.get("name"),
        "version": row.get("version"),
        "type": "texts",
        "language": row.get("language"),
        "installed_at": row.get("installed_at"),
        "sent": True,
        "count": row.get("count") or 0,
        "pending": int(status.get("pending") or 0),
    }


def _version_key(version: object) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", str(version or "")))


def _installed_row(row: dict) -> dict:
    return {
        "root": row["root"],
        "project": row.get("project"),
        "package_id": row["package_id"],
        "name": row.get("name"),
        "version": row.get("version"),
        "type": row.get("type"),
        "language": row.get("language"),
        "installed_at": row.get("installed_at"),
        "sent": bool(row.get("sent")),
    }


def _cover_suggestions(project: Project) -> list[str]:
    """Sugestões fixas da capa que existem no projeto (a janela de personagem conforme o servidor)."""
    game = project.game_dir
    character = VIOLET_CHARACTER if game is not None and (game / "Violet.dll").is_file() else "Equipment.xml"
    names = [name if name != "Equipment.xml" else character for name in COVER_SUGGESTIONS]
    result = []
    for name in names:
        try:
            if project.resolve(name).is_file():
                result.append(name)
        except (OSError, ValueError):
            continue
    return result


def _cover_files(suggestions: list[str], xml: list[str]) -> list[str]:
    """Lista de XMLs da capa: as sugestões no topo, depois as janelas que o pacote muda."""
    seen = {name.lower() for name in suggestions}
    return [*suggestions, *[name for name in xml if name.lower() not in seen and not game_layout.is_unused(name)]]


def _cover_default(xml: list[str], suggestions: list[str], game: Path | None) -> list[str]:
    """Janelas marcadas de início: as que o pacote muda, até COVER_DEFAULT_LIMIT, as boas de
    mostrar primeiro (sugestões, depois as que o jogo põe num lugar conhecido). Só uma
    centralizada (elas cairiam umas em cima das outras); nada de barras soltas."""
    suggested = {name.lower(): index for index, name in enumerate(suggestions)}

    def rank(name: str) -> tuple[int, int]:
        if name.lower() in suggested:
            return (0, suggested[name.lower()])
        return (1 if game_layout.placement(name, game) in ("anchor", "placed", "xml", "centered") else 2, 0)

    chosen: list[str] = []
    centered = False
    for name in sorted(xml, key=rank):
        if name.lower() in COVER_AVOID or game_layout.is_unused(name):
            continue
        if game_layout.placement(name, game) == "centered":
            if centered:
                continue
            centered = True
        chosen.append(name)
        if len(chosen) >= COVER_DEFAULT_LIMIT:
            break
    if not chosen:  # só texturas mudaram: as janelas do HUD mostram as texturas novas
        chosen = [name for name in suggestions if name.lower() in ("basicchar.xml", "target.xml")]
    return chosen


def _text_sample(texts: dict | None) -> dict | None:
    """Um texto editado para a capa de um kit (o primeiro do T_Item, se houver)."""
    if not texts:
        return None
    files = texts["files"]
    name = "T_Item.ini" if "T_Item.ini" in files else next(iter(files))
    record_id, record = next(iter(files[name].items()))
    return {"file": name, "id": record_id, "fields": record["fields"][:4]}
