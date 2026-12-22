"""Ponte do Estúdio de Temas: presets, bases limpas, derivação OKLab, preview em memória e aplicação."""

from __future__ import annotations

import base64
from pathlib import Path
from threading import Lock, Thread
import time

from .. import game_updates, project as project_module, theme_engine


def _base_summary(info: dict) -> dict:
    return {
        "ready": bool(info["ready"]),
        "source": info["source"],
        "count": int(info["count"]),
        "needs": info["needs"],
    }


class ThemeStudioApi:
    """Métodos chamados pelo painel Estúdio de Temas (`web/src/themes/`)."""

    def _theme_lock_obj(self) -> Lock:
        lock = getattr(self, "_theme_lock", None)
        if lock is None:
            lock = Lock()
            self._theme_lock = lock
        return lock

    def _theme_uv_cache_map(self, ui_dir: Path) -> dict:
        key = str(ui_dir.resolve())
        cache = getattr(self, "_theme_uv_cache", None)
        if cache is None or cache[0] != key:
            uv_map = theme_engine.build_xml_uv_map(ui_dir)
            self._theme_uv_cache = (key, uv_map)
            return uv_map
        return cache[1]

    def _theme_base_key(self, recipe_or_base: dict | str | None) -> str:
        if isinstance(recipe_or_base, str):
            return "official" if recipe_or_base == "official" else "modern"
        if isinstance(recipe_or_base, dict) and recipe_or_base.get("base_type") == "official_ornate":
            return "official"
        return "modern"

    def _theme_bases(self, project) -> tuple[dict, dict]:
        modern = theme_engine.resolve_base_sources(project, "modern")
        official = theme_engine.resolve_base_sources(project, "official")
        return modern, official

    def theme_studio_state(self, base: str = "modern") -> dict:
        project = self._project
        if project is None:
            return {
                "has_project": False,
                "project_name": None,
                "presets": theme_engine.PRESETS,
                "atlases": [],
                "busy": bool(getattr(self, "_theme_busy", False)),
                "has_backup": False,
                "bases": {
                    "modern": {"ready": False, "source": None, "count": 0, "needs": "violet_launcher"},
                    "official": {"ready": False, "source": None, "count": 0, "needs": "official_launcher"},
                },
            }
        modern, official = self._theme_bases(project)
        active = official if self._theme_base_key(base) == "official" else modern
        atlases = theme_engine.list_preview_atlases(active["files"]) if active["ready"] else []
        return {
            "has_project": True,
            "project_name": project.custom_name,
            "presets": theme_engine.PRESETS,
            "atlases": atlases,
            "busy": bool(getattr(self, "_theme_busy", False)),
            "has_backup": theme_engine.has_theme_backup(project),
            "bases": {
                "modern": _base_summary(modern),
                "official": _base_summary(official),
            },
        }

    def theme_studio_probe_base(self, base: str = "modern") -> dict:
        project = self._project
        if project is None:
            return self.theme_studio_state(base)
        key = self._theme_base_key(base)
        if key == "modern":
            theme_engine.probe_modern_base_from_game(project.game_dir)
        elif project.game_dir is not None:
            game_updates.snapshot_official_ui(project.game_dir)
        return self.theme_studio_state(key)

    def theme_studio_import_base_folder(self) -> dict:
        project = self._project
        if project is None:
            raise ValueError("Abra um projeto primeiro.")
        chosen = self._ask_path("folder", directory=project_module.PROJECTS_ROOT)
        if chosen is None:
            return {"ok": False, "cancelled": True}
        captured = theme_engine.capture_modern_base_from_dir(chosen)
        state = self.theme_studio_state("modern")
        if captured == 0:
            return {
                "ok": False,
                "cancelled": False,
                "captured": 0,
                "error": "Essa pasta não contém texturas originais da UI Violet (tons roxos).",
                "state": state,
            }
        return {"ok": True, "cancelled": False, "captured": captured, "state": state}

    def theme_studio_derive(self, simple: dict) -> dict:
        return {"recipe": theme_engine.derive_theme_from_simple(simple or {})}

    def theme_studio_preview(self, recipe: dict, atlas: str | None = None, crop: bool = True) -> dict:
        project = self._project
        if project is None:
            raise ValueError("Abra um projeto antes de visualizar temas.")
        validated = theme_engine.validate_recipe_json(recipe)
        base_key = self._theme_base_key(validated)
        resolved = theme_engine.resolve_base_sources(project, base_key)
        if not resolved["ready"]:
            return {
                "ready": False,
                "needs": resolved["needs"],
                "base_source": None,
            }
        files: dict[str, Path] = resolved["files"]
        atlases = theme_engine.list_preview_atlases(files)
        if not atlases:
            return {"ready": False, "needs": resolved["needs"], "base_source": None}
        wanted = atlas.strip().lower() if isinstance(atlas, str) and atlas.strip() else atlases[0]["file"]
        chosen_key = next((item["file"] for item in atlases if item["file"] == wanted), atlases[0]["file"])
        source = files[chosen_key]
        uv_map = self._theme_uv_cache_map(project.ui_dir)
        started = time.perf_counter()
        before_png, after_png, width, height = theme_engine.render_preview_png(
            source, validated, xml_uv_map=uv_map, atlas_key=chosen_key, max_dim=0, crop=bool(crop),
        )
        return {
            "ready": True,
            "atlas": chosen_key,
            "before": f"data:image/png;base64,{base64.b64encode(before_png).decode('ascii')}",
            "after": f"data:image/png;base64,{base64.b64encode(after_png).decode('ascii')}",
            "ms": int((time.perf_counter() - started) * 1000),
            "width": width,
            "height": height,
            "base_source": resolved["source"],
        }

    def theme_studio_apply(self, recipe: dict, options: dict | None = None) -> dict:
        project = self._project
        if project is None:
            raise ValueError("Abra um projeto antes de aplicar um tema.")
        validated = theme_engine.validate_recipe_json(recipe)
        base_key = self._theme_base_key(validated)
        resolved = theme_engine.resolve_base_sources(project, base_key)
        if not resolved["ready"]:
            raise ValueError("A base selecionada ainda não está disponível para este projeto.")

        opts = options or {}
        only_files = opts.get("only_files") if isinstance(opts.get("only_files"), list) else None
        skip_xml_fonts = bool(opts.get("skip_xml_fonts", False))
        source_map = resolved["files"] if resolved["source"] in ("cached_violet", "official_cache") else None

        lock = self._theme_lock_obj()
        if not lock.acquire(blocking=False):
            return {"started": False, "reason": "busy"}
        self._theme_busy = True

        def _worker() -> None:
            last_emit = 0.0
            try:
                def _progress(done: int, total: int, filename: str) -> None:
                    nonlocal last_emit
                    now = time.monotonic()
                    if done == 1 or done == total or (now - last_emit) >= 0.08:
                        last_emit = now
                        self._emit("theme_progress", {"done": done, "total": total, "file": filename})

                result = theme_engine.apply_theme_to_project(
                    project, validated,
                    only_files=only_files,
                    source_map=source_map,
                    skip_xml_fonts=skip_xml_fonts,
                    progress=_progress,
                )
                self._theme_uv_cache = None
                self._emit("theme_done", {
                    "ok": True,
                    "dds_processed": result.dds_processed,
                    "xml_updated": result.xml_updated,
                    "xml_replacements": result.xml_replacements,
                    "backup": result.backup,
                    "elapsed_ms": result.elapsed_ms,
                    "has_backup": True,
                })
            except Exception as exc:
                self._emit("theme_done", {"ok": False, "error": str(exc)})
            finally:
                self._theme_busy = False
                lock.release()

        Thread(target=_worker, daemon=True, name="theme-studio-apply").start()
        return {"started": True}

    def theme_studio_restore_originals(self) -> dict:
        project = self._project
        if project is None:
            raise ValueError("Abra um projeto primeiro.")
        if getattr(self, "_theme_busy", False):
            raise ValueError("Aguarde a aplicação atual terminar.")
        restored = theme_engine.restore_originals(project)
        self._theme_uv_cache = None
        return {"restored": restored, "has_backup": theme_engine.has_theme_backup(project)}
