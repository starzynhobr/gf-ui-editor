from __future__ import annotations

from fnmatch import fnmatch
import json
from pathlib import Path
import re
import tomllib
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import pytest

from gf_ui_editor import painter, project as project_module, reference_download, theme_engine, theme_painter, theme_recipe
from gf_ui_editor.web_api.theme_studio import ThemeStudioApi
from gf_ui_editor.xml_document import UIDocument


CAPITANIA_V2: dict = theme_recipe.validate({
    "schema": 2,
    "name": "Capitania",
    "window": {"fill": "gradient", "color": "#4a2f1c", "color2": "#33200f", "panel": "#0d2b33", "border": "#c99a45", "borderWidth": 2},
    "title": {"style": "band", "top": "#7a2420", "bottom": "#4f1513", "line": True, "lineColor": "#e6bd68", "align": "center"},
    "corners": {"shape": "notch", "size": 13, "where": "all", "ornament": "rivet", "ornamentColor": "#e6bd68"},
    "pattern": {"kind": "planks", "color": "#d49a5a", "strength": 45, "size": 13, "onTitle": False},
    "buttons": {"shape": "notch", "fill": "gradient", "color": "#7b5426"},
    "topButtons": {"shape": "round", "color": "#e6bd68", "redClose": True},
    "slots": {"color": "#0a2026", "border": "#8a6a35", "shape": "square"},
    "text": {"color": "#fff3da", "titleColor": "#ffe2a0", "sign": "Capitania"},
})


def _make_violet_dds(path: Path, width: int = 128, height: int = 128) -> None:
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[4:60, 4:124] = (0x53, 0x24, 0x86, 255)
    rgba[4, 4:124] = (0, 0, 0, 255)
    rgba[59, 4:124] = (0, 0, 0, 255)
    theme_engine.write_dds_bgra(path, theme_engine.make_bgra32_dds_header(width, height), rgba, compress_large=False)


def _make_beige_dds(path: Path, width: int = 96, height: int = 96) -> None:
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[4:92, 4:92] = (210, 192, 162, 255)
    theme_engine.write_dds_bgra(path, theme_engine.make_bgra32_dds_header(width, height), rgba, compress_large=False)


def test_packaging_includes_all_painter_data_and_excludes_testes() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    dados_dir = repo_root / "src" / "gf_ui_editor" / "painter" / "dados"
    data_files = sorted(p.relative_to(dados_dir.parent).as_posix() for p in dados_dir.rglob("*") if p.is_file())
    assert data_files, "Esperava arquivos em painter/dados/"

    # 1. pyproject.toml cobre todos os arquivos de dados e exclui painter.testes.
    pyproject = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    pkg_data = pyproject["tool"]["setuptools"]["package-data"]
    painter_globs = list(pkg_data.get("gf_ui_editor.painter", [])) + [
        g.removeprefix("painter/") for g in pkg_data.get("gf_ui_editor", []) if g.startswith("painter/")
    ]
    missing_pyproject = [rel for rel in data_files if not any(fnmatch(rel, pat) for pat in painter_globs)]
    assert not missing_pyproject, f"Faltando em pyproject.toml: {missing_pyproject}"

    excludes = pyproject["tool"]["setuptools"]["packages"]["find"].get("exclude", [])
    assert any("painter.testes" in pat for pat in excludes), "painter.testes precisa estar excluído no pyproject.toml"

    # 2. build.ps1 empacota painter/dados e não inclui painter/testes.
    build_ps1 = (repo_root / "build.ps1").read_text(encoding="utf-8")
    assert r"src\gf_ui_editor\painter\dados" in build_ps1
    assert r'--add-data "$painterData;gf_ui_editor\painter\dados"' in build_ps1
    assert "gf_ui_editor.painter.testes" in build_ps1
    assert r"painter\testes" not in build_ps1


def test_create_project_modern_v2_uses_painter_and_all_xml_textures_exist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", projects_root)
    monkeypatch.setattr(reference_download, "BUNDLED", Path(reference_download.__file__).with_name("assets"))

    # Semeia a base UI Violet a partir do zip embutido no próprio repositório (sem internet nem Documents).
    assert reference_download.seed(None) is True
    base_dir = theme_engine.modern_base_dir()
    base_files = theme_engine._filter_modern_files(base_dir)
    assert base_files

    simple = theme_recipe.to_simple(CAPITANIA_V2, {"base": "modern", "mode": "dark", "xml_font_sync": True})
    recipe_v1 = theme_engine.derive_theme_from_simple(simple)
    created, result = theme_engine.create_project_from_theme(
        "Capitania Teste",
        None,
        recipe_v1,
        simple,
        base_files,
        recipe_v2=CAPITANIA_V2,
        base_key="modern",
        projects_root=projects_root,
    )

    assert result.dds_processed >= 50
    assert (created.ui_dir / "uiobj02.dds").is_file()
    # Nenhum XML da UI Violet embutida referencia uiobj-botaolargo.dds -> não deve ser gravado.
    assert not (created.ui_dir / theme_painter.OPTIONAL_EVENT_TEXTURE).exists()

    saved = theme_engine.load_project_recipe(created)
    assert saved is not None and saved.get("v2", {}).get("name") == "Capitania"

    # Confere que todo XML válido da base continua abrindo em cp950 no UIDocument e encontra as texturas raiz que cita.
    existing_dds = {p.name.lower() for p in created.ui_dir.glob("*.dds")}
    base_all_dds = {p.name.lower() for p in base_dir.glob("*.dds")}
    missing_refs: list[tuple[str, str]] = []
    valid_loaded = 0
    for xp in sorted(created.ui_dir.glob("*.xml")):
        if xp.stem.lower().endswith(("_bac", "_bak", "_old", "_backup")):
            continue
        raw = xp.read_bytes()
        text = raw.decode("cp950")
        orig_xml = base_dir / xp.name
        try:
            UIDocument.load(orig_xml)
            base_valid = True
        except Exception:
            base_valid = False
        if base_valid:
            doc = UIDocument.load(xp)
            assert doc.elements is not None
            valid_loaded += 1
        for m in re.finditer(r'BGmap\s*=\s*"([^"]+)"', text, re.I):
            ref = m.group(1).strip().replace("\\", "/")
            if "/" in ref or not ref.lower().endswith(".dds"):
                continue
            low = ref.lower()
            if low in base_all_dds and low not in existing_dds:
                missing_refs.append((xp.name, low))
    assert valid_loaded >= 200
    assert not missing_refs, f"XMLs citando texturas ausentes: {missing_refs[:10]}"


def test_optional_botaolargo_is_written_only_when_referenced_by_xml(tmp_path: Path) -> None:
    proj_root = tmp_path / "WithBtn"
    ui_dir = proj_root / "ui"
    ui_dir.mkdir(parents=True)
    _make_violet_dds(ui_dir / "uiobj02.dds")
    (ui_dir / "Events.xml").write_text(
        '<Root_Node><BaseWndProperty WindowID="1">'
        '<BackGroundMap BGmap="uiobj-botaolargo.dds" />'
        '</BaseWndProperty></Root_Node>',
        encoding="cp950",
    )
    proj = project_module.Project(root=proj_root, name="WithBtn", game_dir=None)
    simple = theme_recipe.to_simple(CAPITANIA_V2, {"base": "modern"})
    recipe_v1 = theme_engine.derive_theme_from_simple(simple)

    theme_engine.apply_theme_to_project(
        proj, recipe_v1, simple=simple, recipe_v2=CAPITANIA_V2, create_version_backup=False,
    )
    assert (ui_dir / theme_painter.OPTIONAL_EVENT_TEXTURE).is_file()


def test_official_base_uses_legacy_engine_even_with_v2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proj_root = tmp_path / "OffProj"
    ui_dir = proj_root / "ui"
    ui_dir.mkdir(parents=True)
    _make_beige_dds(ui_dir / "uiobj01.dds")
    proj = project_module.Project(root=proj_root, name="OffProj", game_dir=None)

    called_painter = False
    orig_render = painter.render

    def _boom(*args, **kwargs):
        nonlocal called_painter
        called_painter = True
        return orig_render(*args, **kwargs)

    monkeypatch.setattr(painter, "render", _boom)
    simple = {"name": "Classic Obsidian", "base": "official", "mode": "dark", "surface": "#1A1D28", "accent": "#A68652", "trim": "#D2B378"}
    recipe_v1 = theme_engine.derive_theme_from_simple(simple)
    res = theme_engine.apply_theme_to_project(
        proj, recipe_v1, simple=simple, recipe_v2=CAPITANIA_V2, create_version_backup=False,
    )
    assert res.dds_processed == 1
    assert called_painter is False


def test_failure_midway_leaves_project_untouched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proj_root = tmp_path / "RollbackProj"
    ui_dir = proj_root / "ui"
    ui_dir.mkdir(parents=True)
    _make_violet_dds(ui_dir / "uiobj02.dds")
    (ui_dir / "UserCustom.dds").write_bytes(b"USER-CUSTOM-ART")
    (ui_dir / "Panel.xml").write_text(
        '<Root_Node><BaseWndProperty WindowID="1" WindowTop="40"><BaseCtrlProperty FontColor="0" FontStyle="0" /></BaseWndProperty></Root_Node>',
        encoding="cp950",
    )
    proj = project_module.Project(root=proj_root, name="RollbackProj", game_dir=None)
    orig_02 = (ui_dir / "uiobj02.dds").read_bytes()
    orig_custom = (ui_dir / "UserCustom.dds").read_bytes()
    orig_xml = (ui_dir / "Panel.xml").read_bytes()

    # Força falha durante a etapa de sincronização de XML (depois de copiar texturas para o projeto).
    def _fail_sync(*_args, **_kwargs):
        raise RuntimeError("falha simulada no meio")

    monkeypatch.setattr(theme_painter, "sync_xml_font_colors_v2", _fail_sync)

    simple = theme_recipe.to_simple(CAPITANIA_V2, {"base": "modern"})
    recipe_v1 = theme_engine.derive_theme_from_simple(simple)
    with pytest.raises(RuntimeError, match="falha simulada"):
        theme_engine.apply_theme_to_project(
            proj, recipe_v1, simple=simple, recipe_v2=CAPITANIA_V2, create_version_backup=False,
        )

    assert (ui_dir / "uiobj02.dds").read_bytes() == orig_02
    assert (ui_dir / "UserCustom.dds").read_bytes() == orig_custom
    assert (ui_dir / "Panel.xml").read_bytes() == orig_xml
    assert not (proj_root / theme_engine.THEME_RECIPE_FILE).exists()
    # Nenhum arquivo novo da leva do pintor permaneceu no projeto.
    assert sorted(p.name for p in ui_dir.glob("*.dds")) == ["UserCustom.dds", "uiobj02.dds"]


def test_protected_masks_preserve_project_pixels_and_keep_user_dds(tmp_path: Path) -> None:
    proj_root = tmp_path / "MaskedProj"
    ui_dir = proj_root / "ui"
    ui_dir.mkdir(parents=True)
    # Cria uiobj02.dds com cor marcadora magenta brilhante na área protegida [10..30, 10..30].
    rgba = np.full((64, 64, 4), (0x53, 0x24, 0x86, 255), dtype=np.uint8)
    rgba[10:30, 10:30] = (0xFE, 0x12, 0xDE, 255)
    theme_engine.write_dds_bgra(ui_dir / "uiobj02.dds", theme_engine.make_bgra32_dds_header(64, 64), rgba, compress_large=False)
    (ui_dir / "MinhaTela.dds").write_bytes(b"KEEP-ME")

    proj = project_module.Project(root=proj_root, name="MaskedProj", game_dir=None)
    masks = {"uiobj02.dds": [[10, 10, 20, 20]]}
    simple = theme_recipe.to_simple(CAPITANIA_V2, {"base": "modern", "protected_masks": masks})
    recipe_v1 = theme_engine.derive_theme_from_simple(simple)

    res = theme_engine.apply_theme_to_project(
        proj, recipe_v1, simple=simple, recipe_v2=CAPITANIA_V2, only_files=["uiobj02.dds"], create_version_backup=False,
    )
    assert res.dds_processed == 1
    assert (ui_dir / "MinhaTela.dds").read_bytes() == b"KEEP-ME"

    decoded = theme_engine.read_dds_any(ui_dir / "uiobj02.dds")
    assert decoded is not None
    _hdr, painted = decoded
    # Pixels protegidos permanecem exatamente com a cor marcadora do projeto.
    assert np.all(painted[12:28, 12:28, :3] == np.array([0xFE, 0x12, 0xDE], dtype=np.uint8))


def test_xml_font_colors_v2_preserves_cp950_meaningful_colors_and_outlines(tmp_path: Path) -> None:
    ui = tmp_path / "ui"
    bak = tmp_path / "bak"
    ui.mkdir()
    (ui / "Shop.xml").write_text(
        '<Root_Node>'
        '<BaseWndProperty WindowID="1" WindowTop="6"><BaseCtrlProperty FontColor="16777215" FontStyle="1" /></BaseWndProperty>'
        '<BaseWndProperty WindowID="2" WindowTop="60"><BaseCtrlProperty FontColor="0" FontStyle="1" /></BaseWndProperty>'
        '<BaseWndProperty WindowID="3" WindowTop="80"><BaseCtrlProperty FontColor="65280" FontStyle="0" /></BaseWndProperty>'
        '<BaseWndProperty WindowID="4" WindowTop="100"><BaseCtrlProperty FontColor="255" FontStyle="0" /></BaseWndProperty>'
        '<BaseWndProperty WindowID="5" WindowTop="120"><BaseCtrlProperty FontColor="65535" FontStyle="0" /></BaseWndProperty>'
        '</Root_Node>',
        encoding="cp950",
    )

    files_changed, reps = theme_painter.sync_xml_font_colors_v2(ui, bak, CAPITANIA_V2, enabled=True)
    assert files_changed == 1 and reps == 2

    out_bytes = (ui / "Shop.xml").read_bytes()
    out_text = out_bytes.decode("cp950")
    tree = ET.fromstring(out_text)
    by_id = {el.attrib["WindowID"]: el.find("BaseCtrlProperty").attrib for el in tree.iter("BaseWndProperty")}

    expected_title = str(theme_engine.hex_to_colorref(CAPITANIA_V2["text"]["titleColor"]))
    expected_body = str(theme_engine.hex_to_colorref(CAPITANIA_V2["text"]["color"]))
    assert by_id["1"]["FontColor"] == expected_title
    assert by_id["1"]["FontStyle"] == "1"  # contorno preservado
    assert by_id["2"]["FontColor"] == expected_body
    assert by_id["2"]["FontStyle"] == "1"  # contorno preservado
    # Cores com significado preservadas: verde (65280), vermelho/aviso (255), amarelo/preço (65535).
    assert by_id["3"]["FontColor"] == "65280"
    assert by_id["4"]["FontColor"] == "255"
    assert by_id["5"]["FontColor"] == "65535"


def test_switching_base_changes_modules_and_preview_windows_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Api(ThemeStudioApi):
        def __init__(self) -> None:
            self._project = None

        def _game_dir(self):
            return None

        def _emit(self, _event: str, _payload=None) -> None:
            pass

    monkeypatch.delenv("GF_UI_STUDIO_ALL", raising=False)
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    vdir = theme_engine.modern_base_dir()
    vdir.mkdir(parents=True)
    _make_violet_dds(vdir / "uiobj02.dds")

    api = _Api()
    mod_state = api.theme_studio_state("modern")
    off_state = api.theme_studio_state("official")
    cur_state = api.theme_studio_state("current")

    assert mod_state["modules"] == list(painter.capabilities())
    assert "corners" in mod_state["modules"] and "windows" not in mod_state["modules"]
    assert mod_state["module_controls"]["hud"] == ["place", "model", "targetModel", "hp", "mp", "exp"]
    assert off_state["modules"] == list(theme_recipe.ENGINE_MODULES)
    assert cur_state["modules"] == list(theme_recipe.ENGINE_MODULES)

    win_prev = api.theme_studio_preview_windows(CAPITANIA_V2)
    assert win_prev["ready"] is True
    assert [w["id"] for w in win_prev["windows"]] == list(theme_painter.PREVIEW_WINDOWS)
    assert all(w["image"].startswith("data:image/png;base64,") for w in win_prev["windows"])

    # Prévia DDS na base Moderna com recipe_v2 usa saída do pintor.
    simple = theme_recipe.to_simple(CAPITANIA_V2, {"base": "modern"})
    recipe_v1 = theme_engine.derive_theme_from_simple(simple)
    dds_prev = api.theme_studio_preview(recipe_v1, "uiobj02.dds", True, False, CAPITANIA_V2)
    assert dds_prev["ready"] is True
    assert dds_prev["after"].startswith("data:image/png;base64,")


def test_xml_adjustments_move_only_the_requested_crop(tmp_path: Path) -> None:
    ref = tmp_path / "ref"
    with zipfile.ZipFile(Path(reference_download.__file__).parent / "assets" / "ui-violet.zip") as bundle:
        name = next(n for n in bundle.namelist() if n.lower().endswith("elfui.xml"))
        ref.mkdir()
        target = ref / "ElfUI.xml"
        target.write_bytes(bundle.read(name))
    before = target.read_bytes()
    assert theme_painter.apply_xml_adjustments(ref) == 1
    after = target.read_bytes()
    assert len(before) == len(after) and sum(a != b for a, b in zip(before, after)) == 1
    assert theme_painter.apply_xml_adjustments(ref) == 0


def test_body_text_contrasts_with_the_panel_not_the_window(tmp_path: Path) -> None:
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "A.xml").write_text(
        '<Wnd><BaseWndProperty WindowID="1" WindowTop="80"><BaseCtrlProperty FontColor="16777215" FontStyle="1" />'
        "</BaseWndProperty></Wnd>", encoding="cp950",
    )
    recipe = {**CAPITANIA_V2, "window": {**CAPITANIA_V2["window"], "color": "#f7c6d5", "color2": "#f7c6d5", "panel": "#7a2f4c"},
              "text": {**CAPITANIA_V2["text"], "color": "#fff4f8"}}
    theme_painter.sync_xml_font_colors_v2(ui, tmp_path / "bak", recipe)
    value = int(re.search(r'FontColor="(\d+)"', (ui / "A.xml").read_text(encoding="cp950"))[1])
    rgb = (value & 255, value >> 8 & 255, value >> 16 & 255)
    assert theme_painter._contrast_ratio("#%02x%02x%02x" % rgb, "#7a2f4c") >= 4.5


def _font_color(ui: Path, name: str, control: str) -> str:
    text = (ui / f"{name}.xml").read_text(encoding="cp950")
    value = int(re.search(rf'WindowID="{control}".*?FontColor="(\d+)"', text, re.S)[1])
    return "#%02x%02x%02x" % (value & 255, value >> 8 & 255, value >> 16 & 255)


def test_titles_and_stat_names_take_the_chosen_color(tmp_path: Path) -> None:
    ui = tmp_path / "ui"
    ui.mkdir()
    control = '<BaseWndProperty WindowID="{}" WindowTop="{}"><BaseCtrlProperty FontColor="65535" FontStyle="{}" /></BaseWndProperty>'
    (ui / "SelfEquipment.xml").write_text(
        "<Root>" + control.format("4001", 4, 1) + control.format("20000", 60, 0) + control.format("7777", 200, 0) + "</Root>",
        encoding="cp950",
    )
    recipe = json.loads(json.dumps(CAPITANIA_V2))
    recipe["text"].update(color="#ffae00", titleColor="#ffffff")
    recipe["title"].update(top="#e86f98", bottom="#cf4f7c")
    theme_painter.sync_xml_font_colors_v2(ui, tmp_path / "bak", recipe)
    # Branco com contorno se lê no topo rosa: não pode virar preto.
    assert _font_color(ui, "SelfEquipment", "4001") == "#ffffff"
    assert _font_color(ui, "SelfEquipment", "20000") == "#ffae00"
    assert _font_color(ui, "SelfEquipment", "7777") == "#ffff00"


def test_scene_uses_the_real_windows_and_lists_the_clickable_parts() -> None:
    from gf_ui_editor import theme_scene

    scene = theme_scene.build(CAPITANIA_V2)
    assert scene["image"].startswith("data:image/png;base64,")
    modules = {spot["module"] for spot in scene["spots"]}
    assert {"window", "title", "corners", "buttons", "topButtons", "slots", "hud"} <= modules
    areas = [spot["w"] * spot["h"] for spot in scene["spots"]]
    assert areas == sorted(areas, reverse=True)
    other = json.loads(json.dumps(CAPITANIA_V2))
    other["buttons"]["color"] = "#118844"
    assert theme_scene.build(other)["image"] != scene["image"]


def test_sliced_frames_are_not_filled_with_the_slot_border() -> None:
    """Mapa e Buscador esticam pedaços da moldura: o corpo precisa ter a cor da janela."""
    from gf_ui_editor import painter

    recipe = json.loads(json.dumps(CAPITANIA_V2))
    recipe["slots"]["border"] = "#ff00ff"
    recipe["window"].update(color="#112233", border="#34e5ff")
    image = painter.atlas(recipe, "main.dds").convert("RGB")
    assert image.getpixel((1012, 270)) == (0x11, 0x22, 0x33)  # rodapé do Mapa
    assert image.getpixel((594, 290)) == (0x11, 0x22, 0x33)  # corpo do Buscador
    assert image.getpixel((996, 283)) == (0x34, 0xE5, 0xFF)  # contorno


def test_title_plate_follows_the_window_name() -> None:
    from gf_ui_editor import painter

    recipe = json.loads(json.dumps(CAPITANIA_V2))
    recipe["title"].update(style="plate", top="#00ffbf", bottom="#00ffbf", line=False)
    recipe["window"].update(color="#112233")
    row = painter.atlas(recipe, "uiobj-gallery.dds").convert("RGB")  # nome à esquerda, em x=17
    assert row.getpixel((40, 6)) != (0x11, 0x22, 0x33)
    assert row.getpixel((520, 6)) == (0x11, 0x22, 0x33)
    row = painter.atlas(recipe, "auction01.dds").convert("RGB")  # nome no centro
    assert row.getpixel((225, 6)) != (0x11, 0x22, 0x33)
    assert row.getpixel((40, 6)) == (0x11, 0x22, 0x33)


def _image_recipe(color: str = "#ff0000", **options: object) -> dict:
    import base64
    import io
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buffer, "PNG")
    data = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    recipe = json.loads(json.dumps(CAPITANIA_V2))
    recipe["images"] = {"SelfEquipment": {"image": data, "area": "window", "opacity": 100, "veil": 0, "x": 50, "y": 50, "zoom": 100, **options}}
    return recipe


def test_window_image_shows_behind_the_controls_and_only_in_its_window() -> None:
    from gf_ui_editor import painter, theme_recipe

    recipe = theme_recipe.validate(_image_recipe())
    sheet = painter.atlas(recipe, "uiobj-charsheet.dds").convert("RGB")
    plain = painter.atlas(CAPITANIA_V2, "uiobj-charsheet.dds").convert("RGB")
    assert sheet.getpixel((580, 120)) == (255, 0, 0)  # painel do equipamento
    assert sheet.getpixel((155, 68)) == (255, 0, 0)  # o mesmo painel, desenhado de novo por cima
    assert sheet.getpixel((800, 180)) == plain.getpixel((800, 180))  # a janela ao lado, no mesmo atlas
    assert sheet.getpixel((500, 10)) == plain.getpixel((500, 10))  # título
    for texture in ("main.dds", "uiobj02.dds"):
        assert painter.atlas(recipe, texture).tobytes() == painter.atlas(CAPITANIA_V2, texture).tobytes()


def test_window_images_from_a_recipe_are_checked() -> None:
    from gf_ui_editor import painter, theme_recipe

    ok = _image_recipe(opacity=999)
    assert theme_recipe.validate(ok)["images"]["SelfEquipment"]["opacity"] == 85
    for bad in ("C:/Users/x/foto.png", "https://site/x.png", "data:text/html;base64,AAAA", 7):
        recipe = _image_recipe()
        recipe["images"]["SelfEquipment"]["image"] = bad
        assert "images" not in theme_recipe.validate(recipe)
    broken = _image_recipe()
    broken["images"]["SelfEquipment"]["image"] = "data:image/png;base64,AAAA"
    assert painter.atlas(theme_recipe.validate(broken), "uiobj-charsheet.dds") is not None
