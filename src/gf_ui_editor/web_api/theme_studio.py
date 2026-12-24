"""Ponte do Estúdio de Temas: presets, bases limpas, novo projeto, modo cirúrgico e preview."""

from __future__ import annotations

import base64
from pathlib import Path
from threading import Lock, Thread
import time

from .. import game_updates, project as project_module, reference_download, theme_engine, theme_family, theme_painter, theme_recipe


def _base_summary(info: dict) -> dict:
    return {
        "ready": bool(info["ready"]),
        "source": info["source"],
        "count": int(info["count"]),
        "needs": info["needs"],
        "has_xmls": bool(info.get("has_xmls", True)),
    }


class ThemeStudioApi:
    """Métodos chamados pelo painel Estúdio de Temas (`web/src/themes/`)."""

    def _theme_lock_obj(self) -> Lock:
        lock = getattr(self, "_theme_lock", None)
        if lock is None:
            lock = Lock()
            self._theme_lock = lock
        return lock

    def _theme_game_dir(self) -> Path | None:
        getter = getattr(self, "_game_dir", None)
        if callable(getter):
            return getter()
        project = self._project
        return project.game_dir if project is not None else None

    def _theme_uv_cache_map(self, ui_dir: Path | None) -> dict:
        if ui_dir is None or not ui_dir.is_dir():
            return {}
        key = str(ui_dir.resolve())
        cache = getattr(self, "_theme_uv_cache", None)
        if cache is None or cache[0] != key:
            uv_map = theme_engine.build_xml_uv_map(ui_dir)
            self._theme_uv_cache = (key, uv_map)
            return uv_map
        return cache[1]

    def _theme_styler(self, recipe: dict, files: dict[str, Path], xml_dir: Path | None) -> theme_family.FamilyStyler | None:
        """Pintor da família da UI Violet; None quando a base ou a receita não usam ele."""
        current = recipe.get("base_type") == "neutral_preserve"
        if recipe.get("base_type") == "official_ornate" or not (current or recipe.get("fill") or recipe.get("pattern")):
            return None
        if not (theme_engine.modern_base_ready() and theme_engine._dir_has_xmls(theme_engine.modern_base_dir())):
            return None
        styler = theme_family.FamilyStyler(recipe, lambda name: theme_family._read(files.get(name)), xml_dir)
        key = str(xml_dir), tuple(sorted((name, path.stat().st_mtime_ns) for name, path in files.items()))
        known = getattr(self, "_theme_family", None)
        if known is not None and known[0] == key:  # só a receita mudou: o que se aprendeu da UI continua valendo
            styler.adopt(known[1])
        self._theme_family = key, styler
        return styler

    def _theme_base_key(self, recipe_or_base: dict | str | None) -> str:
        if isinstance(recipe_or_base, str):
            return recipe_or_base if recipe_or_base in ("official", "current") else "modern"
        if isinstance(recipe_or_base, dict):
            bt = recipe_or_base.get("base_type")
            if bt == "official_ornate":
                return "official"
            if bt == "neutral_preserve":
                return "current"
        return "modern"

    def _theme_bases(self, project) -> tuple[dict, dict, dict]:
        game_dir = self._theme_game_dir()
        modern = theme_engine.resolve_base_sources_for_env(game_dir, "modern", project=project)
        official = theme_engine.resolve_base_sources_for_env(game_dir, "official", project=project)
        current = theme_engine.resolve_base_sources_for_env(game_dir, "current", project=project)
        return modern, official, current

    def _fetch_theme_bases(self) -> None:
        """Baixa em segundo plano a base que falta; a tela confere sozinha até ela chegar."""
        now = time.monotonic()
        if now - getattr(self, "_theme_fetch_at", -60.0) < 60.0:
            return
        self._theme_fetch_at = now
        game_dir = self._theme_game_dir()

        def work() -> None:
            reference_download.seed(game_dir)
            try:
                reference_download.ensure(game_dir)
            except reference_download.DownloadError:
                pass  # sem internet: vale a cópia pelo launcher

        Thread(target=work, name="gf-ui-theme-bases", daemon=True).start()

    def theme_studio_state(self, base: str = "modern") -> dict:
        project = self._project
        modern, official, current = self._theme_bases(project)
        key = self._theme_base_key(base)
        if not (modern["ready"] and official["ready"]):
            self._fetch_theme_bases()
        active = official if key == "official" else (current if key == "current" else modern)
        atlases = theme_engine.list_preview_atlases(active["files"]) if active["ready"] else []

        modules, controls = theme_painter.capabilities_for_base(key)
        studio_all = theme_recipe.is_studio_all()

        if project is None:
            return {
                "has_project": False,
                "project_name": None,
                "is_studio_project": False,
                "saved_recipe": None,
                "missing_atlases": [],
                "sampled_palette": None,
                "presets": theme_engine.PRESETS,
                "atlases": atlases,
                "modules": modules,
                "module_controls": controls,
                "studio_all": studio_all,
                "busy": bool(getattr(self, "_theme_busy", False)),
                "has_backup": False,
                "bases": {
                    "modern": _base_summary(modern),
                    "official": _base_summary(official),
                    "current": _base_summary(current),
                },
            }

        saved = theme_engine.load_project_recipe(project)
        is_studio = saved is not None
        missing = (
            theme_engine.find_missing_or_official_atlases(project, active["files"])
            if (active["ready"] and not is_studio and key != "current")
            else []
        )
        sampled = None if is_studio else theme_engine.sample_palette_from_ui(project.ui_dir)
        return {
            "has_project": True,
            "project_name": project.custom_name,
            "is_studio_project": is_studio,
            "saved_recipe": saved,
            "missing_atlases": missing,
            "sampled_palette": sampled,
            "presets": theme_engine.PRESETS,
            "atlases": atlases,
            "modules": modules,
            "module_controls": controls,
            "studio_all": studio_all,
            "busy": bool(getattr(self, "_theme_busy", False)),
            "has_backup": theme_engine.has_theme_backup(project),
            "bases": {
                "modern": _base_summary(modern),
                "official": _base_summary(official),
                "current": _base_summary(current),
            },
        }

    def theme_studio_probe_base(self, base: str = "modern") -> dict:
        game_dir = self._theme_game_dir()
        key = self._theme_base_key(base)
        if key == "modern":
            theme_engine.probe_modern_base_from_game(game_dir)
        elif game_dir is not None:
            game_updates.snapshot_official_ui(game_dir)
        return self.theme_studio_state(key)

    def theme_studio_import_base_folder(self) -> dict:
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

    def theme_studio_sample_current(self) -> dict:
        project = self._project
        if project is None:
            raise ValueError("Abra um projeto para puxar as cores dele.")
        sampled = theme_engine.sample_palette_from_ui(project.ui_dir)
        if sampled is None:
            raise ValueError("Não foi possível identificar uma paleta neste projeto.")
        simple = {
            "name": f"{project.custom_name} (adaptado)",
            "base": "modern",
            "mode": sampled["mode"],
            "surface": sampled["surface"],
            "accent": sampled["accent"],
            "trim": sampled["trim"],
            "finish": "neumorphic",
            "hp_mode": "default",
            "hp_color": "#D92E47",
            "mp_color": "#1B68DB",
            "xml_font_sync": sampled["mode"] == "light",
        }
        return {
            "sampled": sampled,
            "simple": simple,
            "recipe": theme_engine.derive_theme_from_simple(simple),
        }

    def theme_studio_preview(
        self,
        recipe: dict,
        atlas: str | None = None,
        crop: bool = True,
        narrow: bool = False,
        recipe_v2: dict | None = None,
    ) -> dict:
        gen = getattr(self, "_theme_preview_gen", 0) + 1
        self._theme_preview_gen = gen
        validated = theme_engine.validate_recipe_json(recipe)
        base_key = self._theme_base_key(validated)
        game_dir = self._theme_game_dir()
        project = self._project
        resolved = theme_engine.resolve_base_sources_for_env(game_dir, base_key, project=project)
        if not resolved["ready"]:
            return {"ready": False, "needs": resolved["needs"], "base_source": None}
        files: dict[str, Path] = resolved["files"]
        atlases = theme_engine.list_preview_atlases(files)
        if not atlases:
            return {"ready": False, "needs": resolved["needs"], "base_source": None}
        wanted = atlas.strip().lower() if isinstance(atlas, str) and atlas.strip() else atlases[0]["file"]
        chosen_key = next((item["file"] for item in atlases if item["file"] == wanted), atlases[0]["file"])
        source = files[chosen_key]
        started = time.perf_counter()
        if gen != getattr(self, "_theme_preview_gen", gen):
            return {"ready": False, "stale": True}

        rendered = None
        if theme_painter.should_use_painter(base_key, recipe_v2):
            rendered = theme_painter.render_preview_png(
                source,
                recipe_v2,
                atlas_key=chosen_key,
                protected_recipe=validated,
                max_dim=0,
                crop=bool(crop),
                narrow=bool(narrow),
            )
        if rendered is not None:
            before_png, after_png, width, height = rendered
        else:
            uv_dir = project.ui_dir if project is not None else ((game_dir / "UI") if game_dir is not None else None)
            uv_map = self._theme_uv_cache_map(uv_dir)
            before_png, after_png, width, height = theme_engine.render_preview_png(
                source, validated, xml_uv_map=uv_map, atlas_key=chosen_key, max_dim=0, crop=bool(crop), narrow=bool(narrow),
                styler=self._theme_styler(
                    validated, files, project.ui_dir if base_key == "current" and project is not None else theme_engine.modern_base_dir()
                ),
            )
        if gen != getattr(self, "_theme_preview_gen", gen):
            return {"ready": False, "stale": True}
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

    def theme_studio_preview_windows(self, recipe_v2: dict, windows: list[str] | None = None) -> dict:
        gen = getattr(self, "_theme_windows_gen", 0) + 1
        self._theme_windows_gen = gen
        started = time.perf_counter()
        if gen != getattr(self, "_theme_windows_gen", gen):
            return {"ready": False, "stale": True, "windows": []}
        items = theme_painter.render_windows_preview(recipe_v2 or {}, windows)
        if gen != getattr(self, "_theme_windows_gen", gen):
            return {"ready": False, "stale": True, "windows": []}
        return {
            "ready": True,
            "windows": items,
            "ms": int((time.perf_counter() - started) * 1000),
        }

    def theme_studio_scene(self, recipe_v2: dict, focus: str | None = None) -> dict:
        """Cena com as janelas reais pintadas; um pedido mais novo descarta este."""
        from .. import theme_scene

        gen = getattr(self, "_theme_scene_gen", 0) + 1
        self._theme_scene_gen = gen
        scene = theme_scene.build(recipe_v2 or {}, self._theme_game_dir(), focus)
        return {"stale": True} if gen != self._theme_scene_gen else scene

    def theme_studio_hud_models(self, recipe_v2: dict) -> dict:
        """Miniaturas dos modelos de placa e de alvo, nas cores da receita."""
        from .. import theme_scene

        return {"models": theme_scene.hud_models(recipe_v2 or {})}

    def theme_studio_create_project(
        self, name: str, recipe: dict, simple: dict | None = None, options: dict | None = None,
    ) -> dict:
        validated = theme_engine.validate_recipe_json(recipe)
        base_key = self._theme_base_key(validated)
        game_dir = self._theme_game_dir()
        opts = options or {}
        recipe_v2 = theme_recipe.validate(opts["recipe_v2"]) if isinstance(opts.get("recipe_v2"), dict) else None
        template = None
        if base_key == "current":
            template = self._project
        elif opts.get("inherit_layout", False) and self._project is not None:
            saved = theme_engine.load_project_recipe(self._project)
            if saved is not None and self._theme_base_key(saved.get("recipe")) == base_key:
                template = self._project
        resolved = theme_engine.resolve_base_sources_for_env(game_dir, base_key, project=template)
        if not resolved["ready"]:
            raise ValueError("A base selecionada ainda não está disponível.")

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

                created, result = theme_engine.create_project_from_theme(
                    name, game_dir, validated, simple, resolved["files"],
                    recipe_v2=recipe_v2, base_key=base_key, template_project=template, progress=_progress,
                )
                self._emit("theme_done", {
                    "ok": True,
                    "action": "create",
                    "created_root": str(created.root),
                    "created_name": created.name,
                    "dds_processed": result.dds_processed,
                    "xml_updated": result.xml_updated,
                    "elapsed_ms": result.elapsed_ms,
                })
            except Exception as exc:
                self._emit("theme_done", {"ok": False, "error": str(exc)})
            finally:
                self._theme_busy = False
                lock.release()

        Thread(target=_worker, daemon=True, name="theme-studio-create").start()
        return {"started": True}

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
        mode = str(opts.get("mode") or "full")
        simple = opts.get("simple") if isinstance(opts.get("simple"), dict) else None
        recipe_v2 = theme_recipe.validate(opts["recipe_v2"]) if isinstance(opts.get("recipe_v2"), dict) else None
        if mode == "missing_only":
            only_files = theme_engine.find_missing_or_official_atlases(project, resolved["files"])
            if not only_files:
                return {"started": False, "reason": "none_missing"}
            source_map = resolved["files"]
            skip_xml_fonts = True
        else:
            only_files = opts.get("only_files") if isinstance(opts.get("only_files"), list) else None
            source_map = resolved["files"] if resolved["source"] in ("cached_violet", "official_cache") else None
            skip_xml_fonts = bool(opts.get("skip_xml_fonts", False))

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
                    simple=simple,
                    recipe_v2=recipe_v2,
                    only_files=only_files,
                    source_map=source_map,
                    skip_xml_fonts=skip_xml_fonts,
                    progress=_progress,
                )
                self._theme_uv_cache = None
                self._emit("theme_done", {
                    "ok": True,
                    "action": mode,
                    "dds_processed": result.dds_processed,
                    "xml_updated": result.xml_updated,
                    "xml_replacements": result.xml_replacements,
                    "backup": result.backup,
                    "elapsed_ms": result.elapsed_ms,
                    "has_backup": True,
                    "is_studio_project": mode != "missing_only",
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
