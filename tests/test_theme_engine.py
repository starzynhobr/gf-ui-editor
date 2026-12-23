from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from gf_ui_editor import pattern, project as project_module, theme_engine, theme_family
from gf_ui_editor.web_api.theme_studio import ThemeStudioApi


def _write_synthetic_violet_dds(path: Path, width: int = 128, height: int = 128) -> None:
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    # Fundo violeta opaco (hue ~270°, sat alta) com contorno preto.
    rgba[4:60, 4:124] = (0x53, 0x24, 0x86, 255)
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
    assert (w_crop, h_crop) == (min(1080, w_full), min(860, h_full))
    assert (w_full, h_full) == (1400, 700)
    _b3, _a3, w_narrow, h_narrow = theme_engine.render_preview_png(large, recipe, crop=True, narrow=True)
    assert (w_narrow, h_narrow) == (540, 700)


def test_sample_palette_and_missing_atlases_and_create_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Simula uma UI externa escura (estilo Harlem Dark).
    ext_root = tmp_path / "HarlemExt"
    ext_ui = ext_root / "ui"
    ext_ui.mkdir(parents=True)
    dark_rgba = np.full((64, 64, 4), (0x22, 0x24, 0x30, 255), dtype=np.uint8)
    dark_rgba[0:6, :] = (0x4B, 0x4D, 0x5A, 255)
    theme_engine.write_dds_bgra(ext_ui / "uiobj02.dds", theme_engine.make_bgra32_dds_header(64, 64), dark_rgba, compress_large=False)

    sampled = theme_engine.sample_palette_from_ui(ext_ui)
    assert sampled is not None
    assert sampled["mode"] == "dark"
    assert sampled["surface"] == "#222430"
    assert sampled["sampled_from"] == "uiobj02.dds"

    # Base Violet tem uiobj02.dds + uiobj-gallery.dds; externa só tem uiobj02.dds.
    base_dir = tmp_path / "violet_base"
    base_dir.mkdir()
    _write_synthetic_violet_dds(base_dir / "uiobj02.dds")
    _write_synthetic_violet_dds(base_dir / "uiobj-gallery.dds")
    base_files = {p.name.lower(): p for p in base_dir.glob("*.dds")}

    ext_proj = project_module.Project(root=ext_root, name="HarlemExt", game_dir=None)
    missing = theme_engine.find_missing_or_official_atlases(ext_proj, base_files)
    assert missing == ["uiobj-gallery.dds"]

    # Modo cirúrgico NÃO grava theme-recipe.json e NÃO mexe no uiobj02.dds externo.
    orig_ext_02 = (ext_ui / "uiobj02.dds").read_bytes()
    recipe = theme_engine.PRESETS[1]["recipe"]
    surgical = theme_engine.apply_theme_to_project(
        ext_proj, recipe, only_files=missing, source_map=base_files, skip_xml_fonts=True, create_version_backup=False
    )
    assert surgical.dds_processed == 1
    assert (ext_ui / "uiobj-gallery.dds").is_file()
    assert (ext_ui / "uiobj02.dds").read_bytes() == orig_ext_02
    assert theme_engine.load_project_recipe(ext_proj) is None

    # Criar novo projeto a partir da base (como na Home).
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", projects_root)
    simple = {"name": "New Red", "base": "modern", "mode": "dark", "surface": "#1E1F24", "accent": "#991321", "trim": "", "finish": "neumorphic", "hp_mode": "default", "hp_color": "#D92E47", "mp_color": "#1B68DB", "xml_font_sync": False}
    created, res = theme_engine.create_project_from_theme("New Red", None, recipe, simple, base_files, projects_root=projects_root)
    assert res.dds_processed == 2
    saved = theme_engine.load_project_recipe(created)
    assert saved is not None and saved["simple"]["name"] == "New Red"
    assert (created.ui_dir / "uiobj02.dds").is_file()
    assert (created.ui_dir / "uiobj-gallery.dds").is_file()


def test_theme_studio_api_home_preview_without_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class _HomeApi(ThemeStudioApi):
        def __init__(self) -> None:
            self._project = None

        def _game_dir(self):
            return None

        def _emit(self, _event: str, _payload=None) -> None:
            pass

    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    vdir = theme_engine.modern_base_dir()
    vdir.mkdir(parents=True)
    _write_synthetic_violet_dds(vdir / "uiobj02.dds")

    api = _HomeApi()
    state = api.theme_studio_state("modern")
    assert state["has_project"] is False
    assert state["bases"]["modern"]["ready"] is True
    assert state["atlases"][0]["file"] == "uiobj02.dds"
    preview = api.theme_studio_preview(theme_engine.PRESETS[0]["recipe"], "uiobj02.dds")
    assert preview["ready"] is True


def test_detect_dds_kind_rejects_beige_with_minor_violet_slots(tmp_path: Path) -> None:
    # Simula o uiobj012.dds (~9% violeta escuro + ~33% bege quente) — não pode virar 'modern'.
    mixed = tmp_path / "uiobj012.dds"
    rgba = np.zeros((100, 100, 4), dtype=np.uint8)
    rgba[:, :] = (212, 192, 152, 255)  # bege quente (~90%)
    rgba[0:30, 0:30] = (92, 42, 160, 255)  # 9% violeta
    theme_engine.write_dds_bgra(mixed, theme_engine.make_bgra32_dds_header(100, 100), rgba, compress_large=False)
    assert theme_engine.detect_dds_kind(mixed) == "official"


def test_neutral_preserve_recolors_dark_ui_and_protects_icons(tmp_path: Path) -> None:
    rgba = np.full((64, 64, 4), (0x22, 0x24, 0x30, 255), dtype=np.uint8)
    rgba[0:8, :] = (0x4B, 0x4D, 0x5A, 255)  # borda/barra mais clara
    rgba[20:44, 20:44] = (230, 80, 40, 255)  # ícone colorido saturado
    rgba[60:64, 0:4] = (10, 10, 10, 0)  # transparente

    recipe = theme_engine.derive_theme_from_simple({
        "name": "Emerald Harlem",
        "base": "current",
        "mode": "dark",
        "surface": "#181D22",
        "accent": "#12B85E",
        "trim": "#234034",
    })
    assert recipe["base_type"] == "neutral_preserve"
    after, stats = theme_engine.apply_theme_neutral_preserve(rgba, recipe)
    assert stats["neutral_themed_px"] > 1000
    assert np.array_equal(after[:, :, 3], rgba[:, :, 3])
    # Fundo escuro mudou de tom.
    assert not np.array_equal(after[50, 50, :3], rgba[50, 50, :3])
    # Centro do ícone colorido permanece intacto.
    assert np.array_equal(after[32, 32, :3], rgba[32, 32, :3])


def test_create_project_from_current_base_preserves_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src_root = tmp_path / "HarlemDark"
    src_ui = src_root / "ui"
    src_ui.mkdir(parents=True)
    dark_rgba = np.full((64, 80, 4), (0x22, 0x24, 0x30, 255), dtype=np.uint8)
    dark_rgba[0:8, :] = (0x4B, 0x4D, 0x5A, 255)
    theme_engine.write_dds_bgra(src_ui / "uiobj02.dds", theme_engine.make_bgra32_dds_header(80, 64), dark_rgba, compress_large=False)
    (src_ui / "CustomWnd.xml").write_bytes(b"<Root_Node />")

    src_proj = project_module.Project(root=src_root, name="HarlemDark", game_dir=None)
    resolved = theme_engine.resolve_base_sources_for_env(None, "current", project=src_proj)
    assert resolved["ready"] is True and resolved["source"] == "project_current"

    simple = {"name": "Harlem Gold", "base": "current", "mode": "dark", "surface": "#181B24", "accent": "#C9A660", "trim": "#6E5838"}
    recipe = theme_engine.derive_theme_from_simple(simple)
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", projects_root)

    created, res = theme_engine.create_project_from_theme(
        "Harlem Gold", None, recipe, simple, resolved["files"], template_project=src_proj, projects_root=projects_root,
    )
    assert res.dds_processed == 1
    assert (created.ui_dir / "CustomWnd.xml").is_file()
    _hdr, out_rgba = theme_engine.read_dds_any(created.ui_dir / "uiobj02.dds")
    assert out_rgba.shape[:2] == (64, 80)


def test_protected_masks_preserve_pixels_in_all_three_engines(tmp_path: Path) -> None:
    mask_rect = [8, 8, 24, 24]
    masks = {"uiobj02.dds": [mask_rect]}

    # 1. Modern (ui_violet)
    v_path = tmp_path / "uiobj02.dds"
    _write_synthetic_violet_dds(v_path)
    _, v_rgba = theme_engine.read_dds_bgra(v_path)
    r_mod = theme_engine.derive_theme_from_simple({"base": "modern", "mode": "dark", "surface": "#181D22", "accent": "#10A352", "protected_masks": masks})
    _, a_png, _, _ = theme_engine.render_preview_png(v_path, r_mod, atlas_key="uiobj02.dds", max_dim=0, crop=False)
    assert a_png.startswith(b"\x89PNG\r\n\x1a\n")
    prot_v = theme_engine._manual_mask(v_rgba.shape[:2], r_mod, "uiobj02.dds")
    after_v, _ = theme_engine.apply_theme(v_rgba, r_mod, extra_protected=prot_v)
    assert np.array_equal(after_v[8:32, 8:32], v_rgba[8:32, 8:32])
    assert not np.array_equal(after_v[40:55, 40:80, :3], v_rgba[40:55, 40:80, :3])

    # 2. Official (ornate)
    b_path = tmp_path / "beige.dds"
    _write_synthetic_beige_dds(b_path)
    _, b_rgba = theme_engine.read_dds_bgra(b_path)
    r_off = theme_engine.derive_theme_from_simple({"base": "official", "mode": "dark", "surface": "#1A1D28", "accent": "#A68652", "protected_masks": masks})
    prot_b = theme_engine._manual_mask(b_rgba.shape[:2], r_off, "uiobj02.dds")
    after_b, _ = theme_engine.apply_theme_official_ornate(b_rgba, r_off, extra_protected=prot_b)
    assert np.array_equal(after_b[8:32, 8:32], b_rgba[8:32, 8:32])

    # 3. Current (neutral_preserve) + brightness shift
    dark_rgba = np.full((64, 64, 4), (0x22, 0x24, 0x30, 255), dtype=np.uint8)
    r_cur = theme_engine.derive_theme_from_simple({"base": "current", "mode": "dark", "surface": "#181D22", "accent": "#12B85E", "brightness": 0.0, "protected_masks": masks})
    r_cur_bright = theme_engine.derive_theme_from_simple({"base": "current", "mode": "dark", "surface": "#181D22", "accent": "#12B85E", "brightness": 0.15, "protected_masks": masks})
    prot_c = theme_engine._manual_mask(dark_rgba.shape[:2], r_cur, "uiobj02.dds")
    after_c, _ = theme_engine.apply_theme_neutral_preserve(dark_rgba, r_cur, extra_protected=prot_c)
    after_cb, _ = theme_engine.apply_theme_neutral_preserve(dark_rgba, r_cur_bright, extra_protected=prot_c)
    assert np.array_equal(after_c[8:32, 8:32], dark_rgba[8:32, 8:32])
    assert float(after_cb[50, 50, :3].mean()) > float(after_c[50, 50, :3].mean())


def test_detect_dds_kind_accepts_violet_atlas_with_beige_background(tmp_path: Path) -> None:
    # Simula uiobj09.dds (~40% violeta + ~53% bege) — precisa ser classificado como 'modern'.
    atlas = tmp_path / "uiobj09.dds"
    rgba = np.zeros((100, 100, 4), dtype=np.uint8)
    rgba[:, :] = (212, 192, 152, 255)  # bege quente (~60%)
    rgba[0:40, :] = (112, 48, 176, 255)  # 40% violeta
    theme_engine.write_dds_bgra(atlas, theme_engine.make_bgra32_dds_header(100, 100), rgba, compress_large=False)
    assert theme_engine.detect_dds_kind(atlas) == "modern"


def test_capture_modern_base_copies_xmls_and_supporting_dds(tmp_path: Path) -> None:
    src = tmp_path / "violet_game_ui"
    src.mkdir()
    _write_synthetic_violet_dds(src / "uiobj02.dds")
    _write_synthetic_beige_dds(src / "uiobj012.dds")
    (src / "BasicChar.xml").write_bytes(b"<Root_Node />")

    dest = tmp_path / "cache_violet"
    modern_count = theme_engine.capture_modern_base_from_dir(src, dest)
    assert modern_count == 1
    assert (dest / "BasicChar.xml").is_file()
    assert (dest / "uiobj012.dds").is_file()
    assert (dest / "uiobj02.dds").is_file()
    # _filter_modern_files expõe somente os DDS modernos recoloráveis.
    assert list(theme_engine._filter_modern_files(dest).keys()) == ["uiobj02.dds"]


def test_create_modern_project_never_mixes_open_current_project_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", projects_root)

    # Cria projeto Harlem (neutral_preserve) aberto.
    harlem_root = projects_root / "Harlem-Emerald"
    harlem_ui = harlem_root / "ui"
    harlem_ui.mkdir(parents=True)
    dark_rgba = np.full((64, 64, 4), (0x22, 0x24, 0x30, 255), dtype=np.uint8)
    theme_engine.write_dds_bgra(harlem_ui / "uiobj02.dds", theme_engine.make_bgra32_dds_header(64, 64), dark_rgba, compress_large=False)
    (harlem_ui / "HarlemOnly.xml").write_bytes(b"<Harlem />")
    (harlem_ui / "uiobj042.dds").write_bytes(b"HARLEM")
    harlem_proj = project_module.Project(root=harlem_root, name="Harlem-Emerald", game_dir=None)
    cur_simple = {"name": "Emerald Dark", "base": "current", "mode": "dark", "surface": "#181D22", "accent": "#10A352", "trim": ""}
    theme_engine.save_project_recipe(harlem_proj, cur_simple, theme_engine.derive_theme_from_simple(cur_simple))

    # Prepara cache UI Violet completo (DDS + XML próprio).
    vdir = theme_engine.modern_base_dir()
    vdir.mkdir(parents=True)
    _write_synthetic_violet_dds(vdir / "uiobj02.dds")
    (vdir / "VioletOnly.xml").write_bytes(b"<Violet />")

    events: list[tuple[str, dict]] = []

    class _Api(ThemeStudioApi):
        def __init__(self) -> None:
            self._project = harlem_proj

        def _game_dir(self):
            return None

        def _emit(self, event: str, payload=None) -> None:
            events.append((event, payload or {}))

    api = _Api()
    mod_simple = {"name": "Cobalt Dark", "base": "modern", "mode": "dark", "surface": "#181B22", "accent": "#0022A8", "trim": "#009DFF"}
    mod_recipe = theme_engine.derive_theme_from_simple(mod_simple)
    resp = api.theme_studio_create_project("STZ Cobalt Dark", mod_recipe, mod_simple, {"inherit_layout": True})
    assert resp["started"] is True

    import time
    for _ in range(100):
        if any(name == "theme_done" for name, _ in events):
            break
        time.sleep(0.05)

    done = next(payload for name, payload in events if name == "theme_done")
    assert done["ok"] is True
    created_ui = Path(done["created_root"]) / "ui"
    assert (created_ui / "VioletOnly.xml").is_file()
    assert not (created_ui / "HarlemOnly.xml").exists()
    assert not (created_ui / "uiobj042.dds").exists()


def test_create_modern_project_fails_cleanly_when_cache_lacks_xmls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", projects_root)
    vdir = theme_engine.modern_base_dir()
    vdir.mkdir(parents=True)
    _write_synthetic_violet_dds(vdir / "uiobj02.dds")  # sem XMLs no cache

    game_dir = tmp_path / "game"
    game_ui = game_dir / "UI"
    game_ui.mkdir(parents=True)
    _write_synthetic_beige_dds(game_ui / "uiobj02.dds")  # jogo não está com UI Violet
    (game_ui / "Other.xml").write_bytes(b"<Other />")

    simple = {"name": "Cobalt", "base": "modern", "mode": "dark", "surface": "#181B22", "accent": "#0022A8", "trim": ""}
    recipe = theme_engine.derive_theme_from_simple(simple)
    with pytest.raises(ValueError, match="XML"):
        theme_engine.create_project_from_theme(
            "Broken Cobalt", game_dir, recipe, simple, {"uiobj02.dds": vdir / "uiobj02.dds"}, projects_root=projects_root,
        )
    assert not (projects_root / "Broken-Cobalt").exists()


def test_build_xml_uv_map_skips_backup_xmls_and_uses_progress_soffset(tmp_path: Path) -> None:
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "ElfUI_bac.xml").write_text(
        '<Root_Node><BaseWndProperty WindowID="1">'
        '<BackGroundMap BGmap="main.dds"><NorUV NorUVLeft="500" NorUVTop="80" NorUVWidth="70" NorUVHeight="9" /></BackGroundMap>'
        '<ProgressNode><OffSetUV UVCnt="1"><SOffset-0 x="0" y="0" /></OffSetUV></ProgressNode>'
        '</BaseWndProperty></Root_Node>',
        encoding="cp950",
    )
    (ui / "ElfUI.xml").write_text(
        '<Root_Node><BaseWndProperty WindowID="3002">'
        '<BackGroundMap BGmap="uiobj14.dds"><NorUV NorUVLeft="1436" NorUVTop="648" NorUVWidth="98" NorUVHeight="4" /></BackGroundMap>'
        '<ProgressNode><OffSetUV UVCnt="1"><SOffset-0 x="0" y="10" /></OffSetUV></ProgressNode>'
        '</BaseWndProperty></Root_Node>',
        encoding="cp950",
    )
    uv_map = theme_engine.build_xml_uv_map(ui)
    assert "main.dds" not in uv_map
    sem = uv_map["uiobj14.dds"]
    assert (1436, 648, 98, 4) not in sem.progress_rects
    assert (1436, 658, 98, 4) in sem.progress_rects


def test_apply_theme_protects_blue_progress_tip_and_recolors_button(tmp_path: Path) -> None:
    rgba = np.zeros((100, 140, 4), dtype=np.uint8)
    # Botão com gradiente vertical violeta.
    for y in range(10, 28):
        t = (y - 10) / 17.0
        rgba[y, 10:74] = (int(150 - 80 * t), int(80 - 50 * t), int(230 - 110 * t), 255)
    rgba[10, 10:74] = (0, 0, 0, 255)
    rgba[27, 10:74] = (0, 0, 0, 255)
    # Barra azul-ciano horizontal com ponta esquerda em hue ~231°.
    for x in range(10, 110):
        t = (x - 10) / 99.0
        rgba[50:55, x] = (int(55 + 80 * t), int(84 + 140 * t), 255, 255)
    rgba[50:55, 10:20] = (55, 84, 255, 255)

    sem = theme_engine.DdsUvSemantics(progress_rects={(10, 50, 100, 5), (10, 10, 32, 18)})
    recipe = theme_engine.derive_theme_from_simple({
        "base": "modern", "mode": "dark", "surface": "#181B22", "accent": "#002AFF", "trim": "#008AE0",
    })
    after, _ = theme_engine.apply_theme(rgba, recipe, sem)
    assert np.array_equal(after[50:55, 10:110], rgba[50:55, 10:110])
    # Botão inteiro (incluindo metade esquerda) foi recolorido — guarda de violeta puro protege contra XML antigo.
    assert not np.array_equal(after[18, 20, :3], rgba[18, 20, :3])
    assert not np.array_equal(after[18, 60, :3], rgba[18, 60, :3])


def test_light_ink_fixes_black_text_and_preserves_bright_red_and_orange(tmp_path: Path) -> None:
    ui = tmp_path / "ui"
    bak = tmp_path / "bak"
    ui.mkdir()
    (ui / "Guild.xml").write_text(
        '<Root_Node>'
        '<BaseWndProperty WindowID="1"><BaseCtrlProperty FontColor="0" FontStyle="0" /></BaseWndProperty>'
        '<BaseWndProperty WindowID="2"><BaseCtrlProperty FontColor="255" FontStyle="0" /></BaseWndProperty>'
        '<BaseWndProperty WindowID="3"><BaseCtrlProperty FontColor="27391" FontStyle="0" /></BaseWndProperty>'
        '<BaseWndProperty WindowID="4"><BaseCtrlProperty FontColor="16777215" FontStyle="0" /></BaseWndProperty>'
        '</Root_Node>',
        encoding="cp950",
    )
    recipe = theme_engine.derive_theme_from_simple({
        "base": "modern", "mode": "dark", "surface": "#181B22", "accent": "#002AFF", "xml_font_sync": True,
    })
    assert recipe["xml_font_sync"]["enabled"] is True
    assert recipe["xml_font_sync"]["strategy"] == "light_ink"
    files_changed, reps = theme_engine.sync_xml_font_colors(ui, bak, recipe)
    assert files_changed == 1 and reps == 1
    out = (ui / "Guild.xml").read_bytes().decode("cp950")
    assert 'FontColor="0"' not in out
    assert 'FontColor="255"' in out
    assert 'FontColor="27391"' in out
    assert 'FontColor="16777215"' in out


def test_dxt5_transparent_bleed_prevents_gray_corner_artifacts(tmp_path: Path) -> None:
    rgba = np.full((1024, 1024, 4), (255, 255, 255, 0), dtype=np.uint8)
    # Bloco 4x4 misto no canto superior esquerdo: transparente branco + borda preta + barra azul.
    rgba[0:2, 0:2] = (255, 255, 255, 0)
    rgba[0, 2:4] = (0, 0, 0, 255)
    rgba[1, 1] = (0, 0, 0, 255)
    rgba[2, 0] = (0, 0, 0, 255)
    rgba[1:4, 2:4] = (41, 113, 255, 255)
    rgba[2:4, 1:4] = (41, 113, 255, 255)
    rgba[3, 0] = (41, 113, 255, 255)

    out = tmp_path / "corner.dds"
    theme_engine.write_dds_bgra(out, theme_engine.make_bgra32_dds_header(1024, 1024), rgba, compress_large=True)
    decoded = theme_engine.read_dds_any(out)
    assert decoded is not None
    _hdr, back = decoded
    assert int(back[0, 0, 3]) == 0
    r, g, b, a = [int(v) for v in back[3, 3]]
    assert a == 255
    assert b > 200 and (b - r) > 120


def test_gradient_bridge_does_not_cross_black_outline() -> None:
    rgba = np.zeros((48, 80, 4), dtype=np.uint8)
    # Dois gradientes verticais violetas separados por contorno preto (x=30), 2px de superfície plana (x=31..32) e contorno preto (x=33).
    for y in range(4, 34):
        t = (y - 4) / 29.0
        col = (int(160 - 90 * t), int(90 - 60 * t), int(235 - 120 * t), 255)
        rgba[y, 4:30] = col
        rgba[y, 34:60] = col
    rgba[4:34, 30] = (0, 0, 0, 255)
    rgba[4:34, 31:33] = (87, 52, 138, 255)
    rgba[4:34, 33] = (0, 0, 0, 255)

    recipe = theme_engine.derive_theme_from_simple({
        "base": "modern", "mode": "light", "surface": "#F5F9FC", "accent": "#1487CE", "finish": "flat",
    })
    after, _ = theme_engine.apply_theme(rgba, recipe)
    main_rgb = theme_engine.hex_to_rgb(recipe["palette"]["main_surface"])
    # Os 2px planos entre contornos pretos devem ficar com a cor da superfície, não com gradiente azul.
    for x in (31, 32):
        diff = np.abs(after[18, x, :3].astype(np.float32) - main_rgb).max()
        assert diff <= 25.0, f"x={x} got {after[18, x, :3]} expected near {main_rgb}"


def test_disabled_button_clears_progress_overlap_and_recolors_red_fill() -> None:
    rgba = np.zeros((40, 80, 4), dtype=np.uint8)
    # Botão desabilitado 64x18 com borda roxa [25, 0, 76] e interior vermelho #FE0000.
    rgba[10:28, 8:72] = (25, 0, 76, 255)
    rgba[11:27, 9:71] = (254, 0, 0, 255)
    # Progress rect legado sobrepondo o canto esquerdo do botão.
    sem = theme_engine.DdsUvSemantics(
        disable_rects={(8, 10, 64, 18)},
        progress_rects={(0, 12, 40, 8)},
    )
    recipe = theme_engine.derive_theme_from_simple({
        "base": "modern", "mode": "dark", "surface": "#181B22", "accent": "#002AFF", "finish": "flat",
    })
    after, _ = theme_engine.apply_theme(rgba, recipe, sem)
    dis_rgb = theme_engine.hex_to_rgb(recipe["palette"]["disabled_button"])
    # Interior vermelho virou disabled_button.
    assert np.allclose(after[18, 30, :3], dis_rgb, atol=2)
    # Zero pixels roxos restantes no canto esquerdo (inclusive área do progress_rect legado).
    sub = after[10:28, 8:72]
    hd, sat, _ = theme_engine.rgb_to_hsv_np(sub[:, :, :3])
    purple_left = (sub[:, :, 3] >= 16) & (hd >= 230) & (hd <= 315) & (sat >= 0.25)
    assert int(purple_left.sum()) == 0


def test_light_theme_tints_white_checkbox_checkmark() -> None:
    rgba = np.zeros((32, 32, 4), dtype=np.uint8)
    rgba[8:20, 8:20] = (92, 42, 160, 255)  # fundo violeta do checkbox 12x12
    # Desenha um checkmark branco (>= 15% da área).
    for i in range(6):
        rgba[12 + i, 10 + i] = (255, 255, 255, 255)
        rgba[11 + i, 10 + i] = (255, 255, 255, 255)
        rgba[15 - i, 13 + i] = (255, 255, 255, 255)
        rgba[14 - i, 13 + i] = (255, 255, 255, 255)
    sem = theme_engine.DdsUvSemantics(down_rects={(8, 8, 12, 12)})

    light = next(p["recipe"] for p in theme_engine.PRESETS if p["id"] == "frost_white")
    dark = next(p["recipe"] for p in theme_engine.PRESETS if p["id"] == "emerald_dark")
    after_l, _ = theme_engine.apply_theme(rgba, light, sem)
    after_d, _ = theme_engine.apply_theme(rgba, dark, sem)

    cb_ink = theme_engine.hex_to_rgb(light["palette"]["scrollbar_thumb"])
    assert np.allclose(after_l[15, 13, :3], cb_ink, atol=2)
    assert np.array_equal(after_d[15, 13, :3], np.array([255, 255, 255], dtype=np.uint8))


def test_light_readability_overlay_darkens_buscador_only_on_light_mode() -> None:
    rgba_light = np.full((320, 620, 4), (245, 249, 252, 255), dtype=np.uint8)
    rgba_dark = rgba_light.copy()
    light = next(p["recipe"] for p in theme_engine.PRESETS if p["id"] == "frost_white")
    dark = next(p["recipe"] for p in theme_engine.PRESETS if p["id"] == "emerald_dark")

    theme_engine._apply_light_readability_overlays("main.dds", rgba_light, light)
    theme_engine._apply_light_readability_overlays("main.dds", rgba_dark, dark)

    assert int(rgba_light[306, 600, 3]) == 190
    assert float(rgba_light[306, 600, :3].mean()) < 80.0
    # Separador intacto.
    assert np.array_equal(rgba_light[305, 600], np.array([245, 249, 252, 255], dtype=np.uint8))
    # No modo escuro não altera nada.
    assert np.array_equal(rgba_dark[306, 600], np.array([245, 249, 252, 255], dtype=np.uint8))


# --- UIs da família da UI Violet -------------------------------------------------------------

VIOLET = {"fundo": (82, 42, 130), "barra": (48, 0, 110), "slot": (36, 0, 92), "linha": (0, 0, 0)}
AUTHOR = {"fundo": (20, 24, 22), "barra": (2, 2, 2), "slot": (60, 66, 64), "linha": (240, 240, 240)}


def _family_window(colors: dict[str, tuple[int, int, int]]) -> np.ndarray:
    art = np.zeros((200, 300, 4), np.uint8)
    art[..., 3] = 255
    art[..., :3] = colors["linha"]
    art[2:22, 2:298, :3] = colors["barra"]
    art[24:198, 2:298, :3] = colors["fundo"]
    art[60:100, 40:80, :3] = colors["slot"]
    art[120:130, 40:50, :3] = (200, 205, 210)  # moeda de prata, igual nas duas
    return art


def _family_styler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, colors: dict, simple: dict):
    from gf_ui_editor import theme_family

    base = tmp_path / "violet"
    base.mkdir()
    header = theme_engine.make_bgra32_dds_header(300, 200)
    theme_engine.write_dds_bgra(base / "uiobj02.dds", header, _family_window(VIOLET), compress_large=False)
    monkeypatch.setattr(theme_engine, "modern_base_dir", lambda: base)
    mine = _family_window(colors)
    recipe = theme_engine.derive_theme_from_simple({"finish": "flat", **simple})
    return theme_family.FamilyStyler(recipe, lambda name: mine if name == "uiobj02.dds" else None, None), mine, recipe


def test_family_recolor_changes_black_ui_and_keeps_coin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    simple = {"base": "current", "mode": "light", "surface": "#FDF6F8", "accent": "#DC3D76", "trim": "#F0CCD9"}
    styler, mine, _recipe = _family_styler(tmp_path, monkeypatch, AUTHOR, simple)
    monkeypatch.setattr(type(styler), "flat", True)
    after = styler.recolor("uiobj02.dds", mine)
    assert after is not None
    assert after[150, 200, :3].min() > 150  # o fundo preto ficou claro
    assert not np.array_equal(after[12, 150, :3], mine[12, 150, :3])
    assert np.array_equal(after[125, 45], mine[125, 45])
    assert np.array_equal(after[..., 3], mine[..., 3])


def test_family_paints_pieces_when_colors_say_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    simple = {"base": "current", "mode": "dark", "surface": "#181D22", "accent": "#10A352", "trim": ""}
    styler, mine, _recipe = _family_styler(tmp_path, monkeypatch, AUTHOR, simple)
    monkeypatch.setattr(type(styler), "flat", False)
    ramp = np.linspace(0, 200, 296).astype(np.uint8)
    mine[24:198, 2:298, 0] = np.maximum(mine[24:198, 2:298, 0], ramp)
    mine[120:130, 40:50, :3] = (200, 205, 210)
    after = styler.recolor("uiobj02.dds", mine)
    assert after is not None
    assert np.abs(after[150, 20, :3].astype(int) - after[150, 280, :3]).max() <= 2  # o degradê antigo saiu


def test_family_refuses_another_drawing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    simple = {"base": "current", "mode": "dark", "surface": "#181D22", "accent": "#10A352", "trim": ""}
    styler, mine, _recipe = _family_styler(tmp_path, monkeypatch, AUTHOR, simple)
    monkeypatch.setattr(type(styler), "flat", False)
    assert styler.recolor("uiobj02.dds", np.full_like(mine, 90)) is None


def test_fill_crosses_the_window_and_spares_the_slot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    simple = {
        "base": "modern", "mode": "dark", "surface": "#5A2A45", "accent": "#C94F6D", "trim": "",
        "fill": {"stops": ["#B8963E", "#1F2A45"], "direction": "horizontal"},
    }
    styler, _mine, recipe = _family_styler(tmp_path, monkeypatch, VIOLET, simple)
    styler.__dict__["_crops"] = {"uiobj02.dds": [((0, 0, 300, 200), (0, 0, 300, 200))]}
    flat, _stats = theme_engine.apply_theme(_family_window(VIOLET), recipe)
    after = styler.fill("uiobj02.dds", flat)
    left, right = after[150, 10, :3].astype(int), after[150, 290, :3].astype(int)
    assert left[0] > right[0] + 40
    assert np.array_equal(after[80, 60], flat[80, 60])
    assert np.array_equal(after[125, 45], flat[125, 45])


@pytest.mark.parametrize("raw", [None, {}, {"stops": ["#FFFFFF"]}, {"stops": ["#FFFFFF", "xyz"]}, {"stops": "abc"}])
def test_invalid_fill_is_a_solid_color(raw: object) -> None:
    assert "fill" not in theme_engine.derive_theme_from_simple({"base": "modern", "fill": raw})


@pytest.mark.parametrize("kind", ["carbon", "grid", "diagonal", "dots"])
def test_pattern_marks_the_window_and_spares_slot_and_title(kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    simple = {
        "base": "modern", "mode": "dark", "surface": "#1C1D21", "accent": "#D9601A", "trim": "",
        "pattern": {"kind": kind, "strength": 100, "size": 1},
    }
    styler, _mine, recipe = _family_styler(tmp_path, monkeypatch, VIOLET, simple)
    styler.__dict__["_crops"] = {"uiobj02.dds": [((0, 0, 300, 200), (0, 0, 300, 200))]}
    flat, _stats = theme_engine.apply_theme(_family_window(VIOLET), recipe)
    after = styler.fill("uiobj02.dds", flat)
    changed = (after != flat).any(2)
    assert changed[140:180, 200:280].any()
    assert np.array_equal(after[80, 60], flat[80, 60])
    assert not changed[:20].any()
    assert np.array_equal(after[..., 3], flat[..., 3])


def test_pattern_is_aligned_between_pieces_of_the_same_window() -> None:
    chosen = pattern.setting({"kind": "grid", "strength": 80, "size": 2})
    rows, columns = np.mgrid[:60, :120]
    whole = pattern.lightness(chosen, columns, rows)
    assert np.array_equal(whole[:, 70:], pattern.lightness(chosen, columns[:, :50] + 70, rows[:, :50]))


def test_lists_stay_without_pattern() -> None:
    art = np.full((200, 200, 4), (80, 40, 130, 255), np.uint8)
    art[40:180:13, 20:180, :3] = (50, 20, 90)
    lists = pattern.tables(art)
    assert lists[60, 100] and not lists[60, 5] and not lists[10, 100]
    assert not pattern.tables(np.full((200, 200, 4), 90, np.uint8)).any()


@pytest.mark.parametrize("raw", [None, "grid", {}, {"kind": "wood"}])
def test_invalid_pattern_is_ignored(raw: object) -> None:
    assert "pattern" not in theme_engine.derive_theme_from_simple({"base": "modern", "pattern": raw})


def test_pattern_values_are_kept_in_range() -> None:
    assert pattern.setting({"kind": "dots", "strength": 900, "size": 9}) == {"kind": "dots", "strength": 100, "size": 1}
    assert pattern.setting({"kind": "dots", "strength": "x"})["strength"] == 50


def test_window_strips_count_as_ground() -> None:
    assert theme_family._is_ground(536, 36) and theme_family._is_ground(40, 40)
    assert not theme_family._is_ground(64, 18) and not theme_family._is_ground(536, 16)


def test_abandoned_crop_does_not_split_a_real_window() -> None:
    art = np.zeros((200, 400, 4), np.uint8)
    art[:, :190] = art[:, 210:] = (80, 40, 130, 255)
    assert theme_family._cut_through(art, (0, 0, 190, 200)) == 0
    assert theme_family._cut_through(art, (100, 0, 250, 200)) == 2


def test_every_preset_recipe_is_valid() -> None:
    for preset in theme_engine.PRESETS:
        theme_engine.validate_recipe_json(preset["recipe"])
        assert len(preset["swatches"]) == 3


def test_only_the_real_violet_becomes_the_base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    header = theme_engine.make_bgra32_dds_header(300, 200)
    base, ui, fade_game = tmp_path / "base", tmp_path / "Fade" / "ui", tmp_path / "jogo"
    ui.mkdir(parents=True)
    (fade_game / "UI").mkdir(parents=True)
    violet = _family_window({**VIOLET, "fundo": (0x53, 0x24, 0x86)})
    fade = violet.copy()
    fade[24:198, 2:298, 0] = np.linspace(60, 160, 296).astype(np.uint8)  # degradê com bastante roxo
    for folder in (ui, fade_game / "UI"):
        theme_engine.write_dds_bgra(folder / "uiobj02.dds", header, fade, compress_large=False)
    monkeypatch.setattr(theme_engine, "modern_base_dir", lambda: base)
    monkeypatch.setattr(theme_engine, "_detect_dir_kind", lambda folder: "modern" if any(folder.glob("*.dds")) else "other")
    project = project_module.Project(root=tmp_path / "Fade", name="Fade", game_dir=None)

    game = tmp_path / "violet"
    (game / "UI").mkdir(parents=True)
    theme_engine.write_dds_bgra(game / "UI" / "uiobj02.dds", header, violet, compress_large=False)
    assert theme_engine.probe_modern_base_from_game(game) == 1
    clean = (base / "uiobj02.dds").read_bytes()
    assert theme_engine.probe_modern_base_from_game(fade_game) == 0  # não grava por cima da base boa
    assert (base / "uiobj02.dds").read_bytes() == clean
    assert theme_engine.resolve_base_sources_for_env(None, "modern", project=project)["source"] == "cached_violet"

    theme_engine.write_dds_bgra(base / "uiobj02.dds", header, fade, compress_large=False)  # base já estragada
    assert theme_engine.resolve_base_sources_for_env(None, "modern")["ready"] is False
    theme_engine.probe_modern_base_from_game(game)
    assert theme_engine.resolve_base_sources_for_env(None, "modern")["ready"] is True


def test_yellow_name_column_becomes_a_plain_row() -> None:
    art = np.zeros((80, 200, 4), np.uint8)
    art[...] = (83, 36, 134, 255)
    for row in range(5):
        art[5 + row * 13:16 + row * 13, 10:90, :3] = (156, 153, 10)
    plain = theme_engine.plain_name_columns(art)
    assert (plain[..., :3] == (83, 36, 134)).all()
    art[18:] = (83, 36, 134, 255)  # uma peça amarela sozinha é outra coisa
    assert theme_engine.plain_name_columns(art) is art


def test_flat_window_touching_a_photo_is_not_protected() -> None:
    rgb = np.random.default_rng(1).integers(0, 255, (120, 200, 3), np.uint8)
    rgb[:, :100] = (83, 36, 134)
    hue, sat, _val = theme_engine.rgb_to_hsv_np(rgb)
    ground = theme_engine._window_ground(rgb, np.ones((120, 200), bool), hue, sat, 225, 315)
    assert ground[:, :100].all() and ground[:, 100:].mean() < 0.01


def test_violet_art_is_protected_only_on_its_own_base() -> None:
    mask = theme_engine._manual_mask((500, 1300), {"protected_masks": {"uiobj09.dds": [[1250, 10, 20, 20]]}}, "uiobj09.dds")
    assert mask is not None and mask[100, 100] and mask[15, 1255] and not mask[10, 100]
    assert theme_engine._manual_mask((500, 1300), {"base_type": "neutral_preserve"}, "uiobj09.dds") is None
    assert theme_engine._manual_mask((500, 1300), {}, "uiobj02.dds") is None


def test_dark_theme_with_a_light_part_outlines_text_but_not_player_names(tmp_path: Path) -> None:
    simple = {"base": "modern", "mode": "dark", "surface": "#202020", "accent": "#3070D0", "finish": "flat", "xml_font_sync": True}
    assert theme_engine.derive_theme_from_simple(simple)["xml_font_sync"]["strategy"] == "light_ink"
    recipe = theme_engine.derive_theme_from_simple({**simple, "fill": {"stops": ["#0A0A0A", "#E0E0E0"], "direction": "vertical"}})
    ui = tmp_path / "ui"
    ui.mkdir()
    node = '<BaseWndProperty WindowID="{}" WindowTop="90"><BaseCtrlProperty FontColor="{}" FontStyle="0" /><TextNode /></BaseWndProperty>'
    path = ui / "Fellowship_friends.xml"
    path.write_bytes(f"<UI>{node.format(9, 16777215)}{node.format(5101, 32768)}</UI>".encode("cp950"))
    theme_engine.sync_xml_font_colors(ui, tmp_path / "copia", recipe)
    text = path.read_bytes().decode("cp950")
    assert 'WindowID="9" WindowTop="90"><BaseCtrlProperty FontColor="16777215" FontStyle="1"' in text
    assert 'WindowID="5101" WindowTop="90"><BaseCtrlProperty FontColor="32768" FontStyle="0"' in text


def test_stained_title_takes_the_whole_bar_of_the_other_windows() -> None:
    from gf_ui_editor import repaint

    def window(first: tuple, last: tuple) -> np.ndarray:
        art = np.zeros((60, 260, 4), np.uint8)
        art[..., 3] = 255
        art[20:40, 10:250, :3] = np.linspace(first, last, 20).round().astype(np.uint8)[:, None]
        return art

    known = window((79, 32, 132), (20, 0, 68)), window((90, 60, 110), (190, 175, 195))
    painter = repaint.Painter(lambda _name: known)
    other = window((60, 24, 98), (17, 0, 55))  # tons que a UI nunca mostrou
    stained = other.copy()
    stained[20:40, 10:250] = (255, 255, 255, 120)
    fixed = painter._even_bars(other, stained)
    assert np.abs(fixed[20:40, 100, :3].astype(int) - known[1][20:40, 100, :3]).max() <= 2
    assert (fixed[:20] == other[:20]).all()
    assert (fixed[..., 3] == 255).all()


def test_title_includes_its_almost_black_last_rows() -> None:
    from gf_ui_editor import repaint

    art = np.zeros((40, 260, 4), np.uint8)
    art[..., 3] = 255
    art[5:23, 10:250, :3] = np.linspace((79, 32, 132), (4, 0, 29), 18).round().astype(np.uint8)[:, None]
    art[23, 10:250, :3], art[24, 10:250, :3] = (2, 0, 20), (1, 0, 11)
    ((rows, _columns, inside),) = repaint._title_bars(art)
    assert (rows.start, rows.stop) == (5, 25) and inside[-2:].all()


def _control(rect, state, states=1, texture="login02.dds"):
    from types import SimpleNamespace

    return SimpleNamespace(rect=rect, states=[state] * states, visible=True, texture=texture, is_root=False)


def test_window_art_that_starts_outside_the_texture_is_still_painted(monkeypatch) -> None:
    from gf_ui_editor import missing_windows, theme_family

    monkeypatch.setattr(missing_windows, "window_box", lambda controls: (0, 0, 242, 444))
    crops = theme_family.window_crops([[_control((0, 0, 242, 444), (203, -9, 242, 444))]])
    assert crops["login02.dds"] == [((203, 0, 242, 435), (0, 9, 242, 444))]


def test_gradient_leaves_alone_a_button_that_the_window_crop_cuts(monkeypatch) -> None:
    from gf_ui_editor import theme_family

    recipe = theme_engine.derive_theme_from_simple({
        "base": "modern", "mode": "dark", "surface": "#16323A", "accent": "#2FBF9B",
        "fill": {"stops": ["#FF0000", "#0000FF"], "direction": "horizontal"},
    })
    art = np.zeros((120, 200, 4), np.uint8)
    art[..., :3], art[..., 3] = (82, 33, 132), 255
    styler = theme_family.FamilyStyler(recipe, lambda _name: art, None)
    styler._arts["a.dds"] = art
    styler.__dict__["_crops"] = {"a.dds": [((20, 20, 100, 90), (0, 40, 100, 200))]}
    styler.__dict__["_buttons"] = {"a.dds": [(90, 40, 60, 30)]}
    result = styler.fill("a.dds", art)
    assert (result[40:70, 90:120] == art[40:70, 90:120]).all()
    assert (result[80:100, 30:80, :3] != art[80:100, 30:80, :3]).any(2).all()


def test_title_reaches_its_faded_end() -> None:
    from gf_ui_editor import theme_family

    art = np.zeros((60, 100, 4), np.uint8)
    art[..., 3] = 255
    art[1:23, 1:99, :3] = (50, 0, 100)
    title = np.zeros((60, 100), bool)
    title[1:23, 20:99] = True
    whole = theme_family._whole_title(title, art)
    assert whole[1:23, 1:99].all() and whole.sum() == 22 * 98


def test_reapplying_a_theme_keeps_edits_made_to_the_xml(tmp_path: Path) -> None:
    def control(window_id: str, left: int, color: int) -> str:
        return (
            f'<BaseWndProperty WindowID="{window_id}" WindowLeft="{left}" WindowTop="40">'
            f'<BaseCtrlProperty Tips="" FontColor="{color}" FontStyle="0" /></BaseWndProperty>'
        )

    ui, backup = tmp_path / "ui", tmp_path / "bak"
    ui.mkdir()
    path = ui / "Inventory.xml"
    path.write_text(f"<Root_Node>{control('10', 5, 0)}</Root_Node>", encoding="cp950")
    dark, light = (theme_engine.derive_theme_from_simple({
        "base": "modern", "mode": mode, "surface": surface, "accent": "#2FBF9B", "xml_font_sync": True,
    }) for mode, surface in (("dark", "#16323A"), ("light", "#F4F4F8")))

    theme_engine.sync_xml_font_colors(ui, backup, dark)
    themed = path.read_text(encoding="cp950")
    assert 'FontColor="0"' not in themed
    edited = themed.replace('WindowLeft="5"', 'WindowLeft="77"').replace("</Root_Node>", control("9547", 9, 0) + "</Root_Node>")
    path.write_text(edited, encoding="cp950")
    theme_engine.sync_xml_font_colors(ui, backup, dark)
    again = path.read_text(encoding="cp950")
    assert 'WindowLeft="77"' in again and 'WindowID="9547"' in again and 'FontColor="0"' not in again

    theme_engine.sync_xml_font_colors(ui, backup, light)
    assert path.read_text(encoding="cp950").count('FontColor="0"') == 2
