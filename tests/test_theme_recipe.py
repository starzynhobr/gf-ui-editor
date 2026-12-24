from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from gf_ui_editor import project as project_module, theme_engine, theme_family, theme_recipe
from gf_ui_editor.web_api.theme_studio import ThemeStudioApi


def _synthetic_violet(width: int = 128, height: int = 128) -> np.ndarray:
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[4:60, 4:124] = (0x53, 0x24, 0x86, 255)
    rgba[4, 4:124] = (0, 0, 0, 255)
    rgba[59, 4:124] = (0, 0, 0, 255)
    rgba[4:60, 4] = (0, 0, 0, 255)
    rgba[4:60, 123] = (0, 0, 0, 255)
    for y in range(70, 96):
        t = (y - 70) / 25.0
        rgba[y, 10:110] = (int(160 - 90 * t), int(90 - 60 * t), int(235 - 120 * t), 255)
    rgba[70, 10:110] = (0, 0, 0, 255)
    rgba[95, 10:110] = (0, 0, 0, 255)
    return rgba


def test_default_recipe_matches_contract_shape() -> None:
    rec = theme_recipe.default_recipe()
    assert rec["schema"] == 2
    assert set(theme_recipe.ALL_MODULES).issubset(rec.keys())
    assert rec == theme_recipe.validate(rec)


@pytest.mark.parametrize("raw", [None, "", "not-json", 42, [], {"schema": 999}])
def test_validate_never_raises_on_garbage(raw: object) -> None:
    out = theme_recipe.validate(raw)
    assert out == theme_recipe.default_recipe()


def test_validate_reverts_invalid_values_and_out_of_range_to_defaults() -> None:
    raw = {
        "schema": 2,
        "name": "   ",
        "window": {
            "fill": "radial",
            "color": "#12345z",
            "color2": "#ABC",
            "panel": 123,
            "border": "#112233",
            "borderWidth": 9,
        },
        "title": {"style": "fancy", "top": "nope", "line": "yes", "align": "right"},
        "corners": {"shape": "oval", "size": 3, "where": "left", "ornament": "gold", "ornamentColor": "#ff0"},
        "pattern": {"kind": "marble", "strength": 150, "size": True, "onTitle": 1},
        "buttons": {"shape": "circle", "fill": "shiny", "color": "#445566"},
        "topButtons": {"shape": "triangle", "redClose": "no"},
        "slots": {"shape": "hex", "color": None},
        "character": {"image": "   ", "opacity": 5, "veil": float("nan"), "layout": "grid"},
        "hud": {"photo": "oval", "plate": "curved", "hp": "#e0305f", "mp": "bad", "charges": "bolt"},
        "icons": {"mode": "dual", "medal": "coin"},
        "text": {"color": "#fff", "titleColor": 999, "sign": 123},
        "windows": {
            "Inventory.xml": {
                "title": {"top": "#aa1122", "align": "invalid"},
                "hud": {"hp": "#ff0000"},  # não permitido em windows
                "corners": {"size": 99, "shape": "notch"},
            },
            "bad/path": {"window": {"color": "#111111"}},
            "Empty": {"window": {"fill": "bogus"}},
        },
    }
    out = theme_recipe.validate(raw)
    d = theme_recipe.default_recipe()

    assert out["name"] == d["name"]
    assert out["window"]["fill"] == d["window"]["fill"]
    assert out["window"]["color"] == d["window"]["color"]
    assert out["window"]["color2"] == "#aabbcc"
    assert out["window"]["panel"] == d["window"]["panel"]
    assert out["window"]["border"] == "#112233"
    assert out["window"]["borderWidth"] == d["window"]["borderWidth"]
    assert out["title"]["style"] == d["title"]["style"]
    assert out["title"]["line"] is d["title"]["line"]
    assert out["corners"]["size"] == d["corners"]["size"]
    assert out["corners"]["ornamentColor"] == "#ffff00"
    assert out["pattern"]["kind"] == d["pattern"]["kind"]
    assert out["pattern"]["strength"] == d["pattern"]["strength"]
    assert out["pattern"]["size"] == d["pattern"]["size"]
    assert out["pattern"]["onTitle"] is False
    assert out["buttons"]["color"] == "#445566"
    assert out["character"]["image"] is None
    assert out["character"]["opacity"] == d["character"]["opacity"]
    assert out["character"]["veil"] == d["character"]["veil"]
    assert out["hud"]["hp"] == "#e0305f"
    assert out["hud"]["mp"] == d["hud"]["mp"]
    assert out["text"]["color"] == "#ffffff"
    assert out["text"]["sign"] == d["text"]["sign"]

    assert out["windows"] == {
        "Inventory": {
            "title": {"top": "#aa1122"},
            "corners": {"shape": "notch"},
        }
    }


def test_to_simple_translates_supported_fields_and_preserves_base_options() -> None:
    v2 = theme_recipe.validate({
        "schema": 2,
        "name": "Capitania",
        "window": {"fill": "gradient", "color": "#4a2f1c", "color2": "#33200f", "border": "#c99a45"},
        "pattern": {"kind": "lines", "strength": 45, "size": 20},
        "buttons": {"color": "#7b5426"},
        "hud": {"hp": "#c9352b", "mp": "#2b8fa8"},
    })
    prev_simple = {
        "base": "modern",
        "mode": "dark",
        "finish": "tactile_3d",
        "xml_font_sync": False,
        "fill": {"stops": ["#111111", "#222222", "#333333"], "direction": "horizontal"},
        "protected_masks": {"uiobj02.dds": [[0, 0, 10, 10]]},
    }
    simple = theme_recipe.to_simple(v2, prev_simple)

    assert simple["name"] == "Capitania"
    assert simple["base"] == "modern"
    assert simple["finish"] == "tactile_3d"
    assert simple["xml_font_sync"] is False
    assert simple["surface"] == "#4A2F1C"
    assert simple["accent"] == "#7B5426"
    assert simple["outline"] == "#C99A45"
    assert simple["fill"] == {"stops": ["#4A2F1C", "#222222", "#33200F"], "direction": "horizontal"}
    assert simple["pattern"] == {"kind": "diagonal", "strength": 45, "size": 2}
    assert simple["hp_mode"] == "custom"
    assert simple["hp_color"] == "#C9352B"
    assert simple["mp_color"] == "#2B8FA8"
    assert simple["protected_masks"] == {"uiobj02.dds": [[0, 0, 10, 10]]}


def test_to_simple_ignores_unsupported_patterns_and_flat_clears_fill() -> None:
    v2 = theme_recipe.validate({
        "window": {"fill": "flat", "color": "#181d22"},
        "pattern": {"kind": "planks", "strength": 50, "size": 14},
    })
    simple = theme_recipe.to_simple(v2)
    assert simple["fill"] is None
    assert simple["pattern"] is None


def test_legacy_project_recipe_opens_and_v2_round_trips(tmp_path: Path) -> None:
    proj_root = tmp_path / "LegacyProj"
    (proj_root / "ui").mkdir(parents=True)
    proj = project_module.Project(root=proj_root, name="LegacyProj", game_dir=None)

    legacy_simple = theme_engine.PRESETS[0]["simple"]
    legacy_recipe = theme_engine.PRESETS[0]["recipe"]
    (proj_root / theme_engine.THEME_RECIPE_FILE).write_text(
        json.dumps({"schema": 1, "simple": legacy_simple, "recipe": legacy_recipe}),
        encoding="utf-8",
    )

    loaded_legacy = theme_engine.load_project_recipe(proj)
    assert loaded_legacy is not None
    assert loaded_legacy["simple"]["name"] == "Frost White"
    assert "v2" not in loaded_legacy
    converted = theme_recipe.from_simple(loaded_legacy["simple"], loaded_legacy["recipe"])
    assert converted["schema"] == 2
    assert converted["window"]["color"] == "#f5f9fc"

    v2 = theme_recipe.validate({
        "schema": 2,
        "name": "Capitania",
        "corners": {"shape": "notch", "size": 13, "ornament": "rivet"},
        "windows": {"Inventory": {"title": {"top": "#7a2420"}}},
    })
    theme_engine.save_project_recipe(proj, legacy_simple, legacy_recipe, recipe_v2=v2)
    loaded_v2 = theme_engine.load_project_recipe(proj)
    assert loaded_v2 is not None
    assert loaded_v2["simple"]["name"] == "Frost White"
    assert loaded_v2["v2"] == v2


def test_studio_state_modules_respects_env_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    from gf_ui_editor import painter

    class _StubApi(ThemeStudioApi):
        def __init__(self) -> None:
            self._project = None

        def _game_dir(self):
            return None

        def _emit(self, _event: str, _payload=None) -> None:
            pass

    api = _StubApi()
    monkeypatch.delenv("GF_UI_STUDIO_ALL", raising=False)
    state_modern = api.theme_studio_state("modern")
    assert state_modern["modules"] == list(painter.capabilities())
    assert state_modern["studio_all"] is False
    assert "windows" not in state_modern["modules"]

    state_official = api.theme_studio_state("official")
    assert state_official["modules"] == list(theme_recipe.ENGINE_MODULES)
    assert "corners" not in state_official["modules"]

    monkeypatch.setenv("GF_UI_STUDIO_ALL", "1")
    state_all = api.theme_studio_state("modern")
    assert state_all["modules"] == list(theme_recipe.ALL_MODULES)
    assert state_all["studio_all"] is True
    assert state_all["module_controls"] == {}


def test_engine_modules_proof_actually_change_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Prova cada módulo liberado em `ENGINE_MODULES` contra o motor real."""
    base_art = _synthetic_violet()

    # 1. window (surface + outline + gradient fill)
    r_a = theme_engine.derive_theme_from_simple(
        theme_recipe.to_simple({"window": {"fill": "flat", "color": "#181d22", "border": "#07080a"}})
    )
    r_b = theme_engine.derive_theme_from_simple(
        theme_recipe.to_simple({"window": {"fill": "flat", "color": "#4a2f1c", "border": "#ff3d9a"}})
    )
    out_a, _ = theme_engine.apply_theme(base_art, r_a)
    out_b, _ = theme_engine.apply_theme(base_art, r_b)
    assert not np.array_equal(out_a[20:40, 20:40, :3], out_b[20:40, 20:40, :3])
    assert not np.array_equal(out_a[4, 20:40, :3], out_b[4, 20:40, :3])

    # 2. buttons (color -> simple.accent muda pixels do botão gradiente)
    r_btn_a = theme_engine.derive_theme_from_simple(
        theme_recipe.to_simple({"buttons": {"color": "#10a352"}})
    )
    r_btn_b = theme_engine.derive_theme_from_simple(
        theme_recipe.to_simple({"buttons": {"color": "#c22a80"}})
    )
    out_btn_a, _ = theme_engine.apply_theme(base_art, r_btn_a)
    out_btn_b, _ = theme_engine.apply_theme(base_art, r_btn_b)
    assert not np.array_equal(out_btn_a[75:90, 20:80, :3], out_btn_b[75:90, 20:80, :3])

    # 3. pattern (muda pixels de fundo via FamilyStyler.fill)
    vdir = tmp_path / "violet"
    vdir.mkdir()
    big = np.zeros((200, 300, 4), dtype=np.uint8)
    big[..., 3] = 255
    big[24:198, 2:298, :3] = (82, 42, 130)
    theme_engine.write_dds_bgra(vdir / "uiobj02.dds", theme_engine.make_bgra32_dds_header(300, 200), big, compress_large=False)
    monkeypatch.setattr(theme_engine, "modern_base_dir", lambda: vdir)
    r_pat = theme_engine.derive_theme_from_simple(
        theme_recipe.to_simple({"window": {"fill": "flat", "color": "#1c1d21"}, "pattern": {"kind": "grid", "strength": 90, "size": 12}})
    )
    styler = theme_family.FamilyStyler(r_pat, lambda n: big if n == "uiobj02.dds" else None, None)
    styler.__dict__["_crops"] = {"uiobj02.dds": [((0, 0, 300, 200), (0, 0, 300, 200))]}
    flat, _ = theme_engine.apply_theme(big, r_pat)
    woven = styler.fill("uiobj02.dds", flat)
    assert not np.array_equal(woven[60:180, 20:260, :3], flat[60:180, 20:260, :3])

    # 4. text (xml_font_sync altera FontColor nos XMLs)
    ui = tmp_path / "ui"
    bak = tmp_path / "bak"
    ui.mkdir()
    (ui / "Panel.xml").write_text(
        '<Root_Node><BaseWndProperty WindowID="1"><BaseCtrlProperty FontColor="0" FontStyle="0" /></BaseWndProperty></Root_Node>',
        encoding="cp950",
    )
    r_txt_on = theme_engine.derive_theme_from_simple(theme_recipe.to_simple({}, {"xml_font_sync": True}))
    r_txt_off = theme_engine.derive_theme_from_simple(theme_recipe.to_simple({}, {"xml_font_sync": False}))
    assert theme_engine.sync_xml_font_colors(ui, bak, r_txt_off) == (0, 0)
    files_changed, reps = theme_engine.sync_xml_font_colors(ui, bak, r_txt_on)
    assert files_changed == 1 and reps == 1

    # 5. hud (hp/mp grava hp_gradient_stops / mp_gradient_stops na receita derivada)
    r_hud = theme_engine.derive_theme_from_simple(
        theme_recipe.to_simple({"hud": {"hp": "#e0305f", "mp": "#34c8ff"}})
    )
    assert r_hud["palette"]["hp_gradient_stops"][1][1] == "#E0305F"
    assert r_hud["palette"]["mp_gradient_stops"][1][1] == "#34C8FF"
