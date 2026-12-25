"""Ponte: ferramentas do projeto da interface nova (dono: casca, bloco 3).

Versões, Puxar da pasta do jogo, Limpar, UI oficial de referência (guardar, comparar,
controles novos), resolver erro do jogo, exportar textos e as cópias que o F5 guarda dos
arquivos editados fora. Só chama os serviços sem Qt (versions, game_sync, cleanup,
game_updates, text_data, game_texts); a clássica usa os mesmos.

Projeto: cada método recebe a raiz (`root`) e usa o projeto aberto quando é o mesmo
(ProjectsApi._project), como o `_project_for` da clássica.

Eventos (Python -> front):
- "official_scan" {"root", "diffs": {arquivo: {"relative", "new_ids", "other_ids"}}}: a
  comparação com a UI oficial terminou (banner de controles novos, aviso do F5).
- "official_status": o download das UIs de referência começou ou terminou.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
import threading
from typing import Any

from PIL import Image

from .. import cleanup, family_base, game_extras, game_sync, game_texts, game_updates, home, pending, reference_download, remote_manifest, text_data, theme_engine, ui_health, versions
from ..project import Project, ProjectNameTaken, selected_ui
from ..xml_document import UIDocument

def _image_size(path: Path) -> str:
    decoded = theme_engine.read_dds_any(path) if path.suffix.lower() == ".dds" else None
    if decoded is not None:
        height, width = decoded[1].shape[:2]
        return f"{width}x{height}"
    with Image.open(path) as image:
        image.load()
        return f"{image.width}x{image.height}"


LAUNCHER_DEFAULT_UI = "UI Padrão"  # nome da UI oficial no launcher (no Launcher.ini é "padrao")


def _version(version: versions.Version) -> dict:
    return {
        "path": str(version.path),
        "title": versions.version_title(version),
        "label": version.label,
        "created": version.created.isoformat(timespec="seconds"),
        "files": version.files,
        "size": home.human_size(version.size),
        "resolutions": version.resolutions,
    }


def _candidate(item: game_sync.PullCandidate) -> dict:
    return {"relative": item.relative, "source": str(item.source), "new": item.new, "origin": item.origin, "origin_ui": item.origin_ui}


def _diff(diff: game_updates.FileDiff) -> dict:
    return {"relative": diff.relative, "new_ids": list(diff.new_ids), "other_ids": list(diff.other_ids)}


class MaintenanceApi:
    """Métodos públicos viram window.pywebview.api.<nome>. Só tipos JSON."""

    def _emit(self, event: str, payload: Any = None) -> None:  # o WebApi sobrescreve
        pass

    def _project_for(self, root: str) -> Project:
        current = getattr(self, "_project", None)
        if current is not None and home.is_same_root(current.root, Path(root)):
            return current
        return Project.load(Path(root))

    def _after_project_change(self, project: Project) -> None:
        """Arquivos do projeto mudaram (puxar, limpar, restaurar): listas e tamanho relidos."""
        project.files(refresh=True)
        project.invalidate_changes()
        if hasattr(self, "_mr_cache"):
            self._mr_cache = None
        sizes = getattr(self, "_sizes", None)
        if sizes is not None:
            sizes.forget(project.root)

    # ---- arquivos soltos na janela ------------------------------------------------------------
    def drop_plan(self, root: str, paths: list[str]) -> list[dict]:
        """O que cada arquivo solto faria no projeto. Nada é gravado aqui."""
        project = self._project_for(root)
        found: dict[str, dict] = {}
        for path in map(Path, paths):
            target = project.import_target(path)
            current = project.read_path(target)
            item = {"path": str(path), "name": path.name, "state": "new", "size": None, "current_size": None}
            try:
                if current.is_file():
                    item["state"] = "same" if current.read_bytes() == path.read_bytes() else "replace"
                if path.suffix.lower() == ".xml":
                    UIDocument.load(path)
                else:
                    item["size"] = _image_size(path)
                    item["current_size"] = _image_size(current) if current.is_file() else None
            except Exception:  # noqa: BLE001 - arquivo que o editor não lê também quebraria o jogo
                item["state"] = "unreadable"
            found[path.name.lower()] = item
        return sorted(found.values(), key=lambda item: item["name"].lower())

    def drop_apply(self, root: str, paths: list[str]) -> dict:
        """Coloca os arquivos no projeto, com a versão atual salva antes."""
        project = self._project_for(root)
        plan = {item["path"] for item in self.drop_plan(root, paths) if item["state"] in ("new", "replace")}
        sources = [Path(path) for path in paths if str(Path(path)) in plan]
        if not sources:
            return {"files": [], "open_affected": False}
        versions.save_version(project, "antes de colocar arquivos")
        open_path = getattr(self, "_open_path", None)
        targets = [project.import_file(source)[0] for source in sources]
        self._after_project_change(project)
        return {
            "files": [target.name for target in targets],
            "open_affected": open_path is not None and any(target.resolve() == Path(open_path).resolve() for target in targets),
        }

    # ---- versões ---------------------------------------------------------------------------
    def versions_list(self, root: str) -> list[dict]:
        return [_version(version) for version in versions.list_versions(self._project_for(root))]

    def version_save(self, root: str, label: str = "") -> dict:
        project = self._project_for(root)
        path = versions.save_version(project, label)
        self._after_project_change(project)
        return {"path": str(path), "size": home.human_size(path.stat().st_size)}

    def version_restore(self, root: str, version: str) -> dict:
        """Restaura (a versão atual é salva antes, "antes de restaurar")."""
        project = self._project_for(root)
        result = versions.restore_version(project, Path(version))
        self._after_project_change(project)
        return {"written": result.written, "reverted": result.reverted, "removed": result.removed, "unresolved": result.unresolved[:15]}

    def version_branch(self, root: str, version: str, name: str) -> dict:
        """Novo projeto a partir da versão. {"error": "taken"} se o nome já existe."""
        try:
            versions.project_from_version(self._project_for(root), Path(version), name)
        except ProjectNameTaken:
            return {"error": "taken", "name": name.strip()}
        return {"name": name.strip()}

    def version_delete(self, version: str) -> None:
        versions.delete_version(Path(version))

    def versions_folder(self, root: str) -> str:
        folder = versions.versions_dir(self._project_for(root))
        folder.mkdir(parents=True, exist_ok=True)
        return str(folder)

    # ---- puxar da pasta do jogo -------------------------------------------------------------
    def pull_sources(self, root: str) -> list[dict]:
        project = self._project_for(root)
        if project.game_dir is None:
            return []
        return [{"label": label, "path": str(path)} for label, path in game_sync.pull_sources(project.game_dir)]

    def pull_compare(self, root: str, source: str) -> list[dict]:
        """Arquivos da pasta que diferem do projeto, com a origem de cada um (progresso por evento)."""
        project = self._project_for(root)
        progress = getattr(self, "_progress", None)
        return [_candidate(item) for item in game_sync.compare(project, Path(source), progress("pull") if progress else None)]

    def pull_apply(self, root: str, items: list[list[str]]) -> dict:
        """Traz (relativo, origem) para o projeto. `open_affected`: o XML aberto foi trocado."""
        project = self._project_for(root)
        pairs = [(str(relative), Path(source)) for relative, source in items]
        open_path = getattr(self, "_open_path", None) if project is getattr(self, "_project", None) else None
        affected = home.pull_affects_open_file(project.ui_dir, pairs, open_path)
        count = game_sync.pull(project, pairs)
        self._after_project_change(project)
        return {"count": count, "open_affected": affected}

    def game_backups(self) -> list[dict]:
        """Cópias que o último F5 guardou de arquivos da pasta UI editados fora (para o Puxar)."""
        project = getattr(self, "_project", None)
        if project is None:
            return []
        return [
            _candidate(game_sync.PullCandidate(relative, backup, not project.resolve(relative).exists(), game_sync.EDITED_OUTSIDE))
            for relative, backup in getattr(self, "_game_backups", [])
            if backup.is_file()
        ]

    # ---- limpar -------------------------------------------------------------------------
    def cleanup_scan(self, root: str) -> dict:
        """O que dá para limpar, com tamanhos (o plano fica guardado para aplicar)."""
        project = self._project_for(root)
        progress = getattr(self, "_progress", None)
        plan = cleanup.scan(project, progress=progress("cleanup") if progress else None)
        if not hasattr(self, "_cleanup_plans"):
            self._cleanup_plans: dict[str, cleanup.CleanupPlan] = {}
        self._cleanup_plans[str(project.root)] = plan
        size = cleanup.size_of
        ui_size = cleanup.folder_size(project.ui_dir)
        history_size = cleanup.folder_size(project.history_dir)
        versions_size = cleanup.folder_size(versions.versions_dir(project))
        return {
            "name": project.name,
            "days": cleanup.OLD_DAYS,
            "total": home.human_size(ui_size + history_size + versions_size),
            "total_bytes": ui_size + history_size + versions_size,
            "ui": home.human_size(ui_size),
            "history": home.human_size(history_size),
            "versions": home.human_size(versions_size),
            "history_old": {"count": len(plan.history_old), "size": size(plan.history_old)},
            "history_all": {"count": len(plan.history_all), "size": size(plan.history_all)},
            "icons": {"count": len(plan.icons), "size": size(plan.icons), "left": plan.icons_left},
            "maps": {"count": len(plan.maps), "size": size(plan.maps), "left": plan.maps_left},
            "custom": {
                "count": len(plan.custom), "size": size(plan.custom),
                "folder": plan.custom_dir.name if plan.custom_dir is not None else "",
            },
        }

    def human_size(self, size: int) -> str:
        return home.human_size(int(size))

    def cleanup_apply(self, root: str, history: str | None, icons: bool, maps: bool, custom: bool) -> dict:
        project = self._project_for(root)
        plan = getattr(self, "_cleanup_plans", {}).pop(str(project.root), None)
        if plan is None:
            plan = cleanup.scan(project)
        result = cleanup.apply(
            project, plan, history=history if history in ("old", "all") else None,
            icons=bool(icons), maps=bool(maps), custom=bool(custom),
        )
        self._after_project_change(project)
        return {"removed": result.removed, "freed": home.human_size(result.freed)}

    # ---- UI oficial de referência -------------------------------------------------------
    def _official_game_dir(self) -> Path | None:
        game_dir = getattr(self, "_game_dir", None)
        return game_dir() if callable(game_dir) else None

    def official_status(self) -> dict:
        """Chip e diálogo: há lista do launcher, quantos oficiais estão guardados, UI no launcher."""
        game_dir = self._official_game_dir()
        if game_dir is None:
            return {
                "game_dir": None, "has_list": False, "ready": False, "cached": 0, "total": 0, "launcher_ui": "",
                "downloading": False,
            }
        cached, total = game_updates.cached_count(game_dir)
        current = selected_ui(game_dir / "Launcher.ini")
        name = LAUNCHER_DEFAULT_UI if current.lower() in ("", "padrao") else current.split(":", 1)[-1]
        return {
            "game_dir": str(game_dir),
            "has_list": (game_dir / "GameDataFileList.txt").is_file(),
            "ready": game_updates.reference_ready(game_dir),
            "cached": cached,
            "total": total,
            "launcher_ui": name,
            "downloading": reference_download.busy(),
        }

    def official_download(self) -> dict:
        """Baixa as UIs de referência do site do jogo; devolve o status novo e se deu certo."""
        game_dir = self._official_game_dir()
        failed = False
        if game_dir is not None:
            try:
                reference_download.ensure(game_dir, wait=True)
            except reference_download.DownloadError:
                failed = True
        status = self.official_status()
        return {**status, "failed": failed and not status["ready"]}

    def official_snapshot(self) -> dict:
        """Guarda os XMLs oficiais que estão na pasta UI agora; devolve o status novo."""
        game_dir = self._official_game_dir()
        if game_dir is not None:
            game_updates.snapshot_official_ui(game_dir)
            family_base.capture(game_dir)
        return self.official_status()

    def official_scan(self) -> None:
        """Compara o projeto aberto com a UI oficial em segundo plano (evento "official_scan")."""
        project = getattr(self, "_project", None)
        if project is None or project.game_dir is None:
            return
        game_dir, root, base_bytes = project.game_dir, project.root, project.base_bytes
        prefs = getattr(self, "_prefs", None)
        online = prefs is None or prefs.auto_update_check  # mesmo acordo das outras consultas ao abrir

        def work() -> None:
            reference_download.seed(game_dir)
            # Sem referência não há o que comparar: baixar leva segundos, varrer a pasta do jogo demora mais.
            first = online and reference_download.needed(game_dir)
            if not first:
                compare()
            if not online:
                snapshot_textures()
                return
            if first:
                threading.Timer(0.3, lambda: self._emit("official_status", {})).start()
            try:
                changed = reference_download.ensure(game_dir)
            except reference_download.DownloadError:
                changed = False  # sem internet: vale a cópia pelo launcher
            self._emit("official_status", {})
            if changed or first:
                compare()
            snapshot_textures()

        def snapshot_textures() -> None:
            try:
                game_updates.snapshot_official_ui(game_dir)
            except Exception:  # noqa: BLE001 - tenta de novo na próxima abertura
                pass

        def compare() -> None:
            try:
                game_updates.snapshot_official_ui(game_dir, textures=False)
                family_base.capture(game_dir)
                diffs, _unavailable = game_updates.scan(
                    game_dir, project.resolve, base_bytes, family_base.family_folder(project)
                )
            except Exception:  # noqa: BLE001 - a comparação é só um aviso
                return
            current = getattr(self, "_project", None)
            if current is None or current.root != root:
                return
            self._official_diffs, self._official_root = diffs, root
            self._emit("official_scan", {"root": str(root), "diffs": {key: _diff(diff) for key, diff in diffs.items()}})

        threading.Thread(target=work, name="gf-ui-official-scan", daemon=True).start()

    def _refresh_official_file(self, path: Path) -> None:
        """Reavalia um XML salvo contra a UI oficial e atualiza o aviso/badge na hora."""
        project = getattr(self, "_project", None)
        if project is None or project.game_dir is None or not project.contains(path):
            return
        relative = project.relative_key(path)
        key = relative.lower()
        try:
            diff = game_updates.file_diff(
                project.game_dir, project.resolve, relative, project.base_bytes, family_base.family_folder(project)
            )
        except Exception:  # noqa: BLE001 - não atrapalha o salvamento
            return
        if getattr(self, "_official_root", None) == project.root:
            diffs = dict(getattr(self, "_official_diffs", {}))
        else:
            diffs = {}
        if diff is None:
            diffs.pop(key, None)
        else:
            diffs[key] = diff
        self._official_diffs, self._official_root = diffs, project.root
        self._emit("official_scan", {"root": str(project.root), "diffs": {k: _diff(v) for k, v in diffs.items()}})

    def official_fix_all(self, files: list[str] | None = None) -> dict:
        """Adiciona de uma vez os controles novos da atualização (nunca toca nos other_ids removidos)."""
        project = getattr(self, "_project", None)
        if project is None or project.game_dir is None:
            raise ValueError("Projeto sem pasta do jogo.")
        family = family_base.family_folder(project)
        if getattr(self, "_official_root", None) == project.root:
            diffs = dict(getattr(self, "_official_diffs", {}))
        else:
            diffs, _ = game_updates.scan(project.game_dir, project.resolve, project.base_bytes, family)
            self._official_diffs, self._official_root = diffs, project.root

        wanted = {item.replace("\\", "/").lower() for item in files} if files else None
        targets = sorted(
            (
                diff for diff in diffs.values()
                if diff.new_ids and (wanted is None or diff.relative.replace("\\", "/").lower() in wanted)
            ),
            key=lambda item: item.relative.lower(),
        )
        if not targets:
            return {
                "fixed_files": 0,
                "inserted_controls": 0,
                "files": [],
                "skipped": [],
                "backup": None,
                "open_affected": False,
            }

        backup = versions.save_version(project, "antes de atualizar controles")
        fixed, total_inserted, skipped = family_base.insert_new_controls(project, family, targets)
        open_path = getattr(self, "_open_path", None)
        open_norm = str(Path(open_path).resolve()).lower() if open_path is not None else None
        open_affected = any(str((project.ui_dir / relative).resolve()).lower() == open_norm for relative in fixed)

        new_diffs, _ = game_updates.scan(project.game_dir, project.resolve, project.base_bytes, family)
        self._official_diffs, self._official_root = new_diffs, project.root
        self._emit("official_scan", {"root": str(project.root), "diffs": {k: _diff(v) for k, v in new_diffs.items()}})
        return {
            "fixed_files": len(fixed),
            "inserted_controls": total_inserted,
            "files": fixed,
            "skipped": skipped,
            "backup": str(backup),
            "open_affected": open_affected,
        }

    def _official_key(self, path: Path) -> str:
        project = getattr(self, "_project", None)
        if project is not None and project.contains(path):
            return project.relative_key(path).lower()
        return path.name.lower()

    def _family_text(self, path: Path, key: str) -> str | None:
        """O mesmo XML na base da família da UI (Violet/Black), se o projeto é dela."""
        project = getattr(self, "_project", None)
        if project is None or not project.contains(path):
            return None
        return game_updates.reference_text(family_base.family_folder(project), key)

    def _placement_text(self, path: Path, key: str, official: str) -> str | None:
        """De onde tirar os controles novos deste XML: a Violet/Black, ou None para o oficial."""
        project = getattr(self, "_project", None)
        if project is None or not project.contains(path):
            return None
        own = project.read_path(path).read_bytes().decode(game_updates.UIDocument.encoding, "replace")
        return family_base.placement_text(family_base.family_folder(project), key, own, official)

    def official_controls(self, path: str) -> dict:
        """Controles do oficial que o XML não tem: novos da atualização e outros, com tipo/textura/posição.

        {"unavailable": True} sem cópia oficial; {"complete": True} se já tem todos.
        """
        target = Path(path)
        game_dir = self._official_game_dir()
        key = self._official_key(target)
        official = game_updates.official_text_for(game_dir, key) if game_dir is not None else None
        if official is None:
            return {"unavailable": True, "file": target.name}
        project = getattr(self, "_project", None)
        source = project.read_path(target) if project is not None else target
        current = source.read_bytes().decode(game_updates.UIDocument.encoding, "replace")
        family = self._family_text(target, key)
        absent, rest = game_updates.missing_with_family(current, official, family)
        missing = absent + rest
        if not missing:
            return {"complete": True, "file": target.name}
        diff = getattr(self, "_official_diffs", {}).get(key)
        new_ids = [window_id for window_id in missing if diff is not None and window_id in diff.new_ids]
        infos = game_updates.control_info(official, missing)
        if family is not None:
            infos.update(game_updates.control_info(family, absent))
        return {
            "file": target.name,
            "new_ids": new_ids,
            "other_ids": [window_id for window_id in missing if window_id not in new_ids],
            "infos": {
                window_id: {"kind": info.kind, "texture": info.texture, "position": list(info.position)}
                for window_id, info in infos.items()
            },
        }

    # ---- verificar a UI ------------------------------------------------------------------
    def ui_check(self) -> dict:
        """Família da UI e defeitos que só aparecem no jogo (ver ui_health)."""
        project = getattr(self, "_project", None)
        if project is None or project.game_dir is None:
            raise ValueError("Projeto sem pasta do jogo.")
        if not self._reference_ready(project):
            # Consertar sem a referência deixa passar controle que derruba o jogo e não cria as janelas novas.
            self._health = (None, None)
            return {"no_reference": True, "detail": reference_download.problem()}
        progress = getattr(self, "_progress", None)
        report = ui_health.check(project, progress("check") if progress else None)
        self._health = (project.root, report)
        pending.record_check(project, report.issues)
        return {
            "family": report.family,
            "match": round(report.match * 100),
            "base_available": report.base_available,
            "missing": self._missing_controls(project),
            "issues": [
                {
                    "kind": issue.kind, "file": issue.file, "ids": issue.ids, "texture": issue.texture,
                    "inherited": issue.inherited, "fixable": issue.fixable,
                    "path": str(project.ui_dir / issue.file),
                }
                for issue in report.issues
            ],
        }

    @staticmethod
    def _reference_ready(project: Project) -> bool:
        family_base.capture(project.game_dir)
        reference_download.seed(project.game_dir)
        if reference_download.needed(project.game_dir):
            try:
                reference_download.ensure(project.game_dir, wait=True)
            except reference_download.DownloadError:
                pass
        return not reference_download.needed(project.game_dir)

    # ---- atualizar a UI --------------------------------------------------------------------
    def ui_news(self) -> dict:
        """O que o jogo tem e a UI ainda não: controles exigidos e janelas inteiras."""
        project = getattr(self, "_project", None)
        if project is None or project.game_dir is None:
            raise ValueError("Projeto sem pasta do jogo.")
        if not self._reference_ready(project):
            return {"no_reference": True, "detail": reference_download.problem()}
        self._official_root = None  # a referência pode ter acabado de mudar
        windows = ui_health.missing_windows_of(project)
        pending.record_missing(project, len(windows))
        return {
            "controls": self._missing_controls(project),
            "windows": [{"file": issue.file, "paintable": issue.paintable} for issue in windows],
        }

    def ui_update(self, controls: list[str], windows: list[str]) -> dict:
        """Acrescenta só os controles e as janelas escolhidos; nada do que a UI já tem muda."""
        project = getattr(self, "_project", None)
        if project is None or project.game_dir is None:
            raise ValueError("Projeto sem pasta do jogo.")
        added = {"files": [], "inserted_controls": 0, "backup": None, "open_affected": False}
        if controls:
            added = self.official_fix_all(controls)
        if windows:
            backup = added["backup"] or str(versions.save_version(project, "antes de atualizar a UI"))
            progress = getattr(self, "_progress", None)
            files = ui_health.add_windows(project, windows, progress("fix") if progress else None)
            added = {**added, "backup": backup, "files": [*added["files"], *files]}
            pending.record_missing(project, len(ui_health.missing_windows_of(project)))
        self._health = (None, None)
        return {
            "files": added["files"], "controls": added["inserted_controls"], "backup": added["backup"],
            "open_affected": added["open_affected"],
        }

    # ---- refazer uma janela ----------------------------------------------------------------
    def _window_name(self, path: str) -> tuple[Project, str]:
        project = getattr(self, "_project", None)
        if project is None or project.game_dir is None:
            raise ValueError("Projeto sem pasta do jogo.")
        relative = Path(path).resolve().relative_to(project.ui_dir.resolve())
        if len(relative.parts) != 1 or relative.suffix.lower() != ".xml":
            raise ValueError("Só dá para refazer janelas (.xml) da pasta principal.")
        return project, relative.name

    def window_rebuild_options(self, path: str) -> dict:
        project, name = self._window_name(path)
        if not self._reference_ready(project):
            return {"no_reference": True, "detail": reference_download.problem()}
        return ui_health.rebuild_options(project, name)

    def window_rebuild(self, path: str, mode: str) -> dict:
        """Refaz só esta janela ("paint" ou "copy"), com uma versão guardada antes."""
        project, name = self._window_name(path)
        backup = versions.save_version(project, f"antes de refazer {name}")
        files = ui_health.rebuild_window(project, name, mode)
        open_path = getattr(self, "_open_path", None)
        self._health = (None, None)
        return {
            "files": files, "backup": str(backup),
            "open_affected": open_path is not None and Path(open_path).resolve() == (project.ui_dir / name).resolve(),
        }

    def _missing_controls(self, project: Project) -> list[dict]:
        """Controles que o jogo exige e a UI não tem (podem derrubar o jogo), por arquivo."""
        if getattr(self, "_official_root", None) != project.root:
            try:
                diffs, _unavailable = game_updates.scan(
                    project.game_dir, project.resolve, project.base_bytes, family_base.family_folder(project)
                )
            except (OSError, ValueError):
                return []
            self._official_diffs, self._official_root = diffs, project.root
        found = sorted((diff for diff in self._official_diffs.values() if diff.new_ids), key=lambda diff: diff.relative.lower())
        return [{"file": diff.relative, "ids": list(diff.new_ids)} for diff in found]

    def ui_check_fix(self, indexes: list[int]) -> dict:
        """Corrige os achados escolhidos da última verificação, com uma versão guardada antes."""
        project = getattr(self, "_project", None)
        root, report = getattr(self, "_health", (None, None))
        if project is None or report is None or root != project.root:
            raise ValueError("Verifique a UI de novo.")
        chosen = [report.issues[index] for index in indexes if report.issues[index].fixable]
        if not chosen:
            return {"files": [], "backup": None, "open_affected": False}
        backup = versions.save_version(project, "antes de corrigir a UI")
        progress = getattr(self, "_progress", None)
        files = ui_health.fix(project, chosen, progress("fix") if progress else None)
        open_path = getattr(self, "_open_path", None)
        changed = {str((project.ui_dir / name).resolve()).lower() for name in files}
        self._health = (None, None)
        return {
            "files": files,
            "backup": str(backup),
            "open_affected": open_path is not None and str(Path(open_path).resolve()).lower() in changed,
        }

    def ui_check_record(self) -> None:
        """Verifica de novo depois de corrigir: o que sobrou vai para os Pendentes."""
        project = getattr(self, "_project", None)
        if project is None or project.game_dir is None:
            return
        progress = getattr(self, "_progress", None)
        pending.record_check(project, ui_health.check(project, progress("check") if progress else None, judge=False).issues)

    def pending_files(self) -> dict:
        """Arquivos que ainda pedem um olhar (topo da lista de XMLs)."""
        project = getattr(self, "_project", None)
        return pending.pending(project) if project is not None else {"files": [], "missing": 0}

    def pending_reviewed(self, file: str) -> dict:
        project = getattr(self, "_project", None)
        if project is not None:
            pending.mark_reviewed(project, file)
        return self.pending_files()

    # ---- resolver erro do jogo ---------------------------------------------------------
    def locate_game_error(self, text: str) -> dict:
        """Do texto do erro até o XML: {"error": "invalid"} ou cpp, ID e arquivos candidatos."""
        project = getattr(self, "_project", None)
        located = game_updates.locate_error(self._official_game_dir, project.resolve if project is not None else None, text)
        if located is None:
            return {"error": "invalid"}
        cpp, window_id, candidates = located
        if project is not None:
            folder: Path | None = project.ui_dir
        else:
            open_path = getattr(self, "_open_path", None)
            folder = open_path.parent if open_path is not None else None
        return {
            "cpp": cpp,
            "id": window_id,
            "candidates": candidates,
            "folder": str(folder) if folder is not None else None,
            "paths": {name: str(folder / name) for name in candidates} if folder is not None else {},
            "exists": {name: (project.resolve(name) if project is not None else folder / name).is_file() for name in candidates} if folder is not None else {},
        }

    # ---- textos -------------------------------------------------------------------------
    def game_text_id(self, path: str, window_id: str) -> int | None:
        """TextID do T_TextIndex que o jogo escreve neste controle (duplo clique)."""
        return game_texts.text_ids_for(Path(path).name).get(str(window_id))

    def texts_export_info(self) -> dict:
        project = getattr(self, "_project", None)
        manifest = getattr(self, "_manifest", None)
        if project is None or project.game_dir is None:
            return {"available": False, "has_edits": False, "disabled": False}
        edits = text_data.load_edits(project.root, text_data.current_language(project.game_dir))
        return {
            "available": True,
            "has_edits": any(edits.values()),
            "disabled": bool(manifest is not None and manifest.is_disabled(remote_manifest.EXPORT_TEXTS)),
        }

    def texts_pick_export(self) -> str | None:
        project = getattr(self, "_project", None)
        if project is None:
            return None
        target = self._ask_path("save", Path.home() / "Documents", ("Arquivos ZIP (*.zip)",), f"{project.custom_name}-textos.zip")
        if target is None:
            return None
        return str(target if target.suffix.lower() == ".zip" else target.with_name(target.name + ".zip"))

    def texts_export(self, target: str) -> dict:
        """Zip com os .ini editados de data/Translate. names vazio = nada encontrado no jogo."""
        project = getattr(self, "_project", None)
        if project is None or project.game_dir is None:
            raise ValueError("Sem projeto ou sem pasta do jogo.")
        edits = text_data.load_edits(project.root, text_data.current_language(project.game_dir))
        names, warnings = text_data.export_texts_zip(project.game_dir, edits, Path(target))
        return {"path": target, "names": names, "warnings": warnings[:20]}

    # ---- extras do jogo (números de dano) ------------------------------------------------------
    def _extras(self, project: Project) -> list[dict]:
        rows = []
        for extra in game_extras.listing(project):
            preview = ""
            if extra.path is not None:
                with Image.open(extra.path) as image:
                    buffer = io.BytesIO()
                    image.convert("RGBA").save(buffer, "PNG")
                    preview = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
                    size = image.size
            rows.append({
                "key": extra.key, "edited": extra.edited, "in_game": extra.in_game, "preview": preview,
                "width": size[0] if preview else 0, "height": size[1] if preview else 0,
            })
        return rows

    def extras_list(self) -> list[dict]:
        return self._extras(self._require_project())

    def extras_choose(self, key: str) -> dict:
        """Escolhe o .dds ou .png de um extra. {"size"} = o jogo exige outro tamanho."""
        project = self._require_project()
        source = self._ask_path("open", None, ("Imagens (*.dds;*.png)",))
        if source is None:
            return {"cancelled": True}
        try:
            game_extras.add(project, key, source)
        except ValueError as error:
            if str(error).startswith("size:"):
                return {"size": str(error)[5:]}
            raise
        return {"items": self._extras(project)}

    def extras_save_copy(self, key: str) -> str | None:
        """Salva a imagem atual em .png para editar em outro programa."""
        extra = next(item for item in game_extras.listing(self._require_project()) if item.key == key)
        target = self._ask_path("save", Path.home() / "Documents", ("Imagem (*.png)",), f"{Path(key).stem}.png")
        if target is None or extra.path is None:
            return None
        target = target if target.suffix.lower() == ".png" else target.with_name(target.name + ".png")
        with Image.open(extra.path) as image:
            image.convert("RGBA").save(target)
        return str(target)

    def extras_remove(self, key: str) -> list[dict]:
        project = self._require_project()
        game_extras.remove(project, key)
        return self._extras(project)

    def _ask_path(self, *args, **kwargs):  # ProjectsApi implementa
        return None


__all__ = ["MaintenanceApi"]
