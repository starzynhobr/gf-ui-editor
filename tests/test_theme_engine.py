from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from gf_ui_editor import project as project_module, theme_engine
from gf_ui_editor.web_api.theme_studio import ThemeStudioApi


def _write_synthetic_violet_dds(path: Path, width: int = 128, height: int = 128) -> None:
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    # Fundo violeta opaco (hue ~270°, sat alta) com contorno preto.
    rgba[4:60, 4:124] = (92, 42, 160, 255)
    rgba[4, 4:124] = (0, 0, 0, 255)
    rgba[59, 4:124] = (0, 0, 0, 255)
    rgba[4:60, 4] = (0, 0, 0, 255)
    rgba[4:60, 123] = (0, 0, 0, 255)
    # Botão com gradiente vertical violeta.
    for y in range(70, 96):
        t = (y - 70) / 25.0
        rgba[y, 10:110] = (int(160 - 90 * t), int(90 - 60 * t), int(235 - 120 * t), 255)
    rgba[70, 10:110] = (0, 0, 0, 255)
    rgba[95, 10:110] = (0, 0, 0, 255)
    # Canto transparente que nunca pode ser alterado.
    rgba[0:4, 0:4] = (200, 100, 255, 0)
    header = theme_engine.make_bgra32_dds_header(width, height)
    theme_engine.write_dds_bgra(path, header, rgba, compress_large=False)


def _write_synthetic_beige_dds(path: Path, width: int = 96, height: int = 96) -> None:
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[4:92, 4:92] = (210, 192, 162, 255)  # pergaminho bege quente
    rgba[10:20, 10:86] = (150, 124, 92, 255)  # sombra quente
    rgba[0:4, 0:4] = (10, 20, 30, 0)
    header = theme_engine.make_bgra32_dds_header(width, height)
    theme_engine.write_dds_bgra(path, header, rgba, compress_large=False)


@pytest.mark.parametrize("mode", ["dark", "light"])
@pytest.mark.parametrize("finish", ["flat", "neumorphic", "tactile_3d"])
@pytest.mark.parametrize("hp_mode", ["default", "harmonize", "custom"])
def test_derive_theme_from_simple_modern(mode: str, finish: str, hp_mode: str) -> None:
    recipe = theme_engine.derive_theme_from_simple({
        "name": "Test Theme",
        "base": "modern",
        "mode": mode,
        "surface": "#F5F7FA" if mode == "light" else "#181B22",
        "accent": "#2E7DD1",
        "finish": finish,
        "hp_mode": hp_mode,
        "hp_color": "#D13344",
        "mp_color": "#2277CC",
    })
    assert recipe["base_type"] == "ui_violet"
    assert recipe["mode"] == mode
    assert len(recipe["palette"]["gradient_stops"]) == 4
    assert len(recipe["palette"]["hp_gradient_stops"]) == 3
    assert len(recipe["palette"]["mp_gradient_stops"]) == 3
    assert recipe["effects"]["neumorphic_bevel"] == (finish != "flat")
    assert recipe["effects"]["tactile_3d"] == (finish == "tactile_3d")


def test_derive_theme_from_simple_official_dark_and_light() -> None:
    dark = theme_engine.derive_theme_from_simple({"base": "official", "mode": "dark", "surface": "#161820", "accent": "#B48E52"})
    light = theme_engine.derive_theme_from_simple({"base": "official", "mode": "light", "surface": "#F6F3EC", "accent": "#8C6239"})
    assert dark["base_type"] == "official_ornate"
    assert light["base_type"] == "official_ornate"
    assert len(dark["palette"]["oklab_tone_curve"]) >= 6
    assert len(light["palette"]["oklab_tone_curve"]) >= 6


def test_apply_modern_and_official_preserve_alpha(tmp_path: Path) -> None:
    violet_dds = tmp_path / "uiobj02.dds"
    _write_synthetic_violet_dds(violet_dds)
    _hdr, before = theme_engine.read_dds_bgra(violet_dds)
    modern = theme_engine.PRESETS[1]["recipe"]  # Red Velvet
    after, stats = theme_engine.apply_theme(before, modern)
    assert stats["violet_total"] > 0
    assert np.array_equal(after[:, :, 3], before[:, :, 3])
    assert not np.array_equal(after[10:50, 10:50, :3], before[10:50, 10:50, :3])

    beige_dds = tmp_path / "uiobj01.dds"
    _write_synthetic_beige_dds(beige_dds)
    _hdr2, before_b = theme_engine.read_dds_bgra(beige_dds)
    official = next(p["recipe"] for p in theme_engine.PRESETS if p["id"] == "classic_obsidian")
    after_b, stats_b = theme_engine.apply_theme_official_ornate(before_b, official)
    assert stats_b["ornate_themed_px"] > 0
    assert np.array_equal(after_b[:, :, 3], before_b[:, :, 3])


def test_render_preview_png_returns_valid_pngs(tmp_path: Path) -> None:
    dds = tmp_path / "uiobj02.dds"
    _write_synthetic_violet_dds(dds)
    recipe = theme_engine.PRESETS[0]["recipe"]
    before_png, after_png, w, h = theme_engine.render_preview_png(dds, recipe, max_dim=128)
    assert (w, h) == (128, 128)
    assert before_png.startswith(b"\x89PNG\r\n\x1a\n")
    assert after_png.startswith(b"\x89PNG\r\n\x1a\n")
    assert before_png != after_png


def test_apply_to_project_and_restore_originals(tmp_path: Path) -> None:
    proj_root = tmp_path / "TestProj"
    ui_dir = proj_root / "ui"
    ui_dir.mkdir(parents=True)
    dds = ui_dir / "uiobj02.dds"
    _write_synthetic_violet_dds(dds)
    original_bytes = dds.read_bytes()

    proj = project_module.Project(root=proj_root, name="TestProj", game_dir=None)
    recipe = theme_engine.PRESETS[2]["recipe"]  # Emerald Dark
    result = theme_engine.apply_theme_to_project(proj, recipe)
    assert result.dds_processed == 1
    assert result.backup is not None and Path(result.backup).is_file()
    assert theme_engine.has_theme_backup(proj)
    assert dds.read_bytes() != original_bytes

    restored = theme_engine.restore_originals(proj)
    assert restored >= 1
    assert dds.read_bytes() == original_bytes


def test_theme_studio_api_state_derive_and_preview(tmp_path: Path) -> None:
    class _StubApi(ThemeStudioApi):
        def __init__(self, project) -> None:
            self._project = project

        def _emit(self, _event: str, _payload=None) -> None:
            pass

    proj_root = tmp_path / "ApiProj"
    ui_dir = proj_root / "ui"
    ui_dir.mkdir(parents=True)
    _write_synthetic_violet_dds(ui_dir / "uiobj02.dds")
    proj = project_module.Project(root=proj_root, name="ApiProj", game_dir=None)

    api = _StubApi(proj)
    state = api.theme_studio_state()
    assert state["has_project"] is True
    assert len(state["presets"]) >= 7
    assert state["atlases"][0]["file"] == "uiobj02.dds"

    derived = api.theme_studio_derive({"base": "modern", "mode": "light", "surface": "#F8FAFC", "accent": "#0EA5E9"})
    preview = api.theme_studio_preview(derived["recipe"], "uiobj02.dds")
    assert preview["ready"] is True
    assert preview["before"].startswith("data:image/png;base64,")
    assert preview["after"].startswith("data:image/png;base64,")
    assert preview["width"] == 128 and preview["height"] == 128


def test_connected_components_4_u_shape() -> None:
    mask = np.zeros((5, 5), dtype=bool)
    # Forma em U conectada na base + ilha isolada diagonal.
    mask[0:4, 0] = True
    mask[3, 0:4] = True
    mask[0:4, 3] = True
    mask[4, 4] = True  # diagonal: 4-conectado = componente separado
    n, labels, stats = theme_engine.connected_components_4(mask)
    assert n == 2
    areas = sorted(s[4] for s in stats[1:])
    assert areas == [1, 10]
    assert labels[0, 0] == labels[0, 3]
    assert labels[4, 4] != labels[3, 3]


def test_detect_dds_kind_and_resolve_base_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    violet = tmp_path / "violet" / "uiobj02.dds"
    beige = tmp_path / "beige" / "uiobj02.dds"
    pink_proj = tmp_path / "PinkProj" / "ui" / "uiobj02.dds"
    violet.parent.mkdir(parents=True)
    beige.parent.mkdir(parents=True)
    pink_proj.parent.mkdir(parents=True)
    _write_synthetic_violet_dds(violet)
    _write_synthetic_beige_dds(beige)

    # Blush/pink claro (como STZ-Sakura) deve ser classificado como 'other'.
    rgba = np.full((64, 64, 4), (252, 240, 245, 255), dtype=np.uint8)
    rgba[0:6, :] = (210, 60, 120, 255)
    theme_engine.write_dds_bgra(pink_proj, theme_engine.make_bgra32_dds_header(64, 64), rgba, compress_large=False)

    assert theme_engine.detect_dds_kind(violet) == "modern"
    assert theme_engine.detect_dds_kind(beige) == "official"
    assert theme_engine.detect_dds_kind(pink_proj) == "other"

    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects_root")
    proj = project_module.Project(root=tmp_path / "PinkProj", name="PinkProj", game_dir=None)

    # Sem cache de UI Violet -> avisa que precisa da base.
    missing = theme_engine.resolve_base_sources(proj, "modern")
    assert missing["ready"] is False and missing["needs"] == "violet_launcher"

    # Após importar a pasta da UI Violet -> resolve automaticamente pelo cache!
    captured = theme_engine.capture_modern_base_from_dir(violet.parent)
    assert captured == 1
    found = theme_engine.resolve_base_sources(proj, "modern")
    assert found["ready"] is True and found["source"] == "cached_violet"


def test_render_preview_crop_mode(tmp_path: Path) -> None:
    large = tmp_path / "uiobj02.dds"
    _write_synthetic_violet_dds(large, width=1400, height=700)
    recipe = theme_engine.PRESETS[0]["recipe"]
    _b, _a, w_crop, h_crop = theme_engine.render_preview_png(large, recipe, crop=True)
    _b2, _a2, w_full, h_full = theme_engine.render_preview_png(large, recipe, crop=False)
    assert (w_crop, h_crop) == (1080, 540)
    assert (w_full, h_full) == (1400, 700)
