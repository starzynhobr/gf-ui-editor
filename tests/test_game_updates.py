import os
from pathlib import Path
import subprocess
import sys
import zlib

import pytest

from gf_ui_editor.game_updates import (
    copy_official_file,
    control_info,
    error_candidates,
    insert_controls,
    locate_error,
    missing_controls,
    parse_game_error,
    scan,
    snapshot_official_ui,
)

OFFICIAL_OLD = (
    '<?xml version="1.0" ?>\r\n<Root_Node UI_File_Name="T.xml">\r\n'
    '\t<BaseWndProperty WindowID="1">\r\n\t\t<Container_Node Child_Cnt="3">\r\n'
    '\t\t\t<Style CtrlType="1" />\r\n\t\t\t<BaseWndProperty WindowID="2" />\r\n'
    '\t\t\t<Style CtrlType="1" />\r\n\t\t\t<BaseWndProperty WindowID="4" />\r\n'
    '\t\t\t<Style CtrlType="1" />\r\n\t\t\t<BaseWndProperty WindowID="8301" />\r\n'
    '\t\t</Container_Node>\r\n\t</BaseWndProperty>\r\n</Root_Node>\r\n'
)
# A atualização trouxe o 5130.
OFFICIAL = OFFICIAL_OLD.replace('Child_Cnt="3"', 'Child_Cnt="4"').replace(
    '\t\t\t<Style CtrlType="1" />\r\n\t\t\t<BaseWndProperty WindowID="4" />',
    '\t\t\t<Style ParentNode="1" CtrlType="268435456" />\r\n\t\t\t<BaseWndProperty WindowID="5130" WindowLeft="9" WindowTop="3" WindowHeight="20" WindowWidth="8">\r\n'
    '\t\t\t\t<BackGroundMap BGmap="main.dds" />\r\n\t\t\t</BaseWndProperty>\r\n'
    '\t\t\t<Style CtrlType="1" />\r\n\t\t\t<BaseWndProperty WindowID="4" />',
)
# UI custom de antes da atualização: removeu o 8301 de propósito e mudou o 4.
CUSTOM = (
    '<?xml version="1.0" ?>\r\n<Root_Node UI_File_Name="T.xml">\r\n'
    '\t<BaseWndProperty WindowID="1">\r\n\t\t<Container_Node Child_Cnt="2">\r\n'
    '\t\t\t<Style CtrlType="1" />\r\n\t\t\t<BaseWndProperty WindowID="2" />\r\n'
    '\t\t\t<Style CtrlType="1" />\r\n\t\t\t<BaseWndProperty WindowID="4" WindowLeft="77" />\r\n'
    '\t\t</Container_Node>\r\n\t</BaseWndProperty>\r\n</Root_Node>\r\n'
)


def _write_official(game: Path, text: str, extra: bytes | None = None) -> None:
    official = text.encode("big5")
    (game / "UI").mkdir(parents=True, exist_ok=True)
    (game / "UI" / "T.xml").write_bytes(official)
    lines = ["GrandFantasia.exe|1|00000000|1|0|", f"UI\\T.xml|{len(official)}|{zlib.crc32(official):08X}|1|0|"]
    if extra is not None:
        (game / "UI" / "Novo.xml").write_bytes(extra)
        lines.append(f"UI\\Novo.xml|{len(extra)}|{zlib.crc32(extra):08X}|1|0|")
    (game / "GameDataFileList.txt").write_text("\n".join(lines) + "\n", encoding="latin-1")


def test_selected_controls_are_inserted_in_official_order_keeping_custom_edits() -> None:
    assert missing_controls(CUSTOM, OFFICIAL) == ["5130", "8301"]
    text, inserted = insert_controls(CUSTOM, OFFICIAL, {"5130"})
    assert inserted == ["5130"]
    assert 'Child_Cnt="3"' in text
    assert 'WindowID="4" WindowLeft="77"' in text  # edição da UI custom intacta
    assert 'WindowID="8301"' not in text  # não marcado, continua de fora
    assert text.index('WindowID="2"') < text.index('WindowID="5130"') < text.index('WindowID="4"')
    assert "\n" not in text.replace("\r\n", "")  # mantém as quebras CRLF do arquivo
    assert missing_controls(text, OFFICIAL) == ["8301"]


def test_only_ids_added_between_official_versions_count_as_new(tmp_path: Path) -> None:
    game = tmp_path / "game"
    ui = tmp_path / "project" / "ui"
    ui.mkdir(parents=True)
    (ui / "T.xml").write_bytes(CUSTOM.encode("big5"))

    _write_official(game, OFFICIAL_OLD)
    assert snapshot_official_ui(game) == (1, 1)  # editor viu a versão antiga
    _write_official(game, OFFICIAL, extra=b"<Root_Node />")  # o jogo atualizou
    snapshot_official_ui(game)
    (game / "UI" / "T.xml").write_bytes(CUSTOM.encode("big5"))  # launcher aplicou a UI custom

    diffs, unavailable = scan(game, ui)
    assert unavailable == 0
    assert diffs["t.xml"].new_ids == ["5130"]
    assert diffs["t.xml"].other_ids == ["8301"]  # removido de propósito: não é "novo"
    assert diffs["novo.xml"].missing_file

    info = control_info(OFFICIAL, ["5130"])["5130"]
    assert (info.kind, info.texture, info.position) == ("panel", "main.dds", (9, 3))

    copy_official_file(game, ui, "Novo.xml")
    assert (ui / "Novo.xml").read_bytes() == b"<Root_Node />"


def test_without_history_nothing_is_marked_new_unless_the_project_started_from_official(tmp_path: Path) -> None:
    game = tmp_path / "game"
    ui = tmp_path / "ui"
    ui.mkdir()
    _write_official(game, OFFICIAL)
    (ui / "T.xml").write_bytes(CUSTOM.encode("big5"))

    diffs, _ = scan(game, ui)
    assert diffs["t.xml"].new_ids == [] and diffs["t.xml"].other_ids == ["5130", "8301"]

    # O projeto partiu da UI oficial antiga, já guardada no cache.
    old = OFFICIAL_OLD.encode("big5")
    (tmp_path / "old").mkdir()
    old_game = tmp_path / "old"
    _write_official(old_game, OFFICIAL_OLD)
    snapshot_official_ui(old_game)
    diffs, _ = scan(game, ui, base_bytes=lambda relative: old)
    assert diffs["t.xml"].new_ids == ["5130"]


def test_game_error_points_to_the_xml_that_has_the_id(tmp_path: Path) -> None:
    assert parse_game_error("FILE: ..\\FrameWnd.cpp (663)\n..\\MiniInfo.cpp ERROR: ID=8301 Child control can not found!") == (
        "MiniInfo.cpp",
        "8301",
    )
    assert parse_game_error("nada aqui") is None
    game = tmp_path / "game"
    official = OFFICIAL.replace("T.xml", "BasicChar.xml").encode("big5")
    (game / "UI").mkdir(parents=True)
    (game / "UI" / "BasicChar.xml").write_bytes(official)
    (game / "GameDataFileList.txt").write_text(
        f"UI\\BasicChar.xml|{len(official)}|{zlib.crc32(official):08X}|1|0|\n", encoding="latin-1"
    )
    assert error_candidates(game, "miniinfo.cpp", "8301") == ["BasicChar.xml"]
    assert locate_error(game, None, "MiniInfo.cpp ERROR: ID=8301") == ("MiniInfo.cpp", "8301", ["BasicChar.xml"])
    # Radar.xml e Target.xml (também do MiniInfo.cpp) não têm cópia oficial aqui: ficam como opção.
    assert error_candidates(game, "MiniInfo.cpp", "99999") == ["Radar.xml", "Target.xml"]


def test_locate_error_searches_for_the_missing_id_when_cpp_is_unknown(tmp_path: Path) -> None:
    game = tmp_path / "game"
    _write_official(game, OFFICIAL)
    ui = tmp_path / "project" / "ui"
    ui.mkdir(parents=True)
    (ui / "T.xml").write_bytes(CUSTOM.encode("big5"))
    text = "Filename.cpp ERROR: ID=5130"

    assert locate_error(lambda: game, ui, text) == ("Filename.cpp", "5130", ["T.xml"])
    assert locate_error(game, None, text) == ("Filename.cpp", "5130", [])
    assert locate_error(None, ui, text) == ("Filename.cpp", "5130", [])
    assert locate_error(game, ui, "Filename.cpp ERROR: ID=2") == ("Filename.cpp", "2", [])


def test_locate_error_skips_game_lookup_for_unrecognized_messages() -> None:
    def get_game_dir():
        pytest.fail("A pasta do jogo só deve ser consultada se o erro for reconhecido.")

    assert locate_error(get_game_dir, None, "nada aqui") is None


@pytest.mark.parametrize("module", ["project", "game_updates"])
def test_service_does_not_import_qt(module: str) -> None:
    from gf_ui_editor import game_updates

    code = f"import sys, gf_ui_editor.{module}; print(any(name.startswith('PySide6') for name in sys.modules))"
    env = {**os.environ, "PYTHONPATH": str(Path(game_updates.__file__).parents[1])}
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True)
    assert result.stdout.strip() == "False"


def test_reference_is_ready_once_most_official_files_are_cached(tmp_path: Path) -> None:
    from gf_ui_editor.game_updates import cached_count, reference_ready

    game = tmp_path / "game"
    _write_official(game, OFFICIAL)
    (game / "UI" / "T.xml").write_bytes(CUSTOM.encode("big5"))  # pasta UI com a UI custom
    snapshot_official_ui(game)
    assert cached_count(game) == (0, 1) and not reference_ready(game)
    _write_official(game, OFFICIAL)  # launcher restaurou a UI Padrão
    snapshot_official_ui(game)
    assert cached_count(game) == (1, 1) and reference_ready(game)


@pytest.mark.parametrize(
    ("filename", "required_id"),
    [("BasicChar.xml", "5130"), ("ElfInventory.xml", "9547")],
)
def test_known_update_ids_are_new_and_unknown_cpp_errors_search_by_id(
    tmp_path: Path, filename: str, required_id: str
) -> None:
    from gf_ui_editor.game_updates import files_missing_id

    game = tmp_path / "game"
    official = OFFICIAL.replace("T.xml", filename).replace("5130", required_id).encode("big5")
    (game / "UI").mkdir(parents=True)
    (game / "UI" / filename).write_bytes(official)
    (game / "GameDataFileList.txt").write_text(
        f"UI\\{filename}|{len(official)}|{zlib.crc32(official):08X}|1|0|\n", encoding="latin-1"
    )
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / filename).write_bytes(CUSTOM.encode("big5"))
    diffs, _ = scan(game, ui)
    assert diffs[filename.lower()].new_ids == [required_id]
    assert diffs[filename.lower()].other_ids == ["8301"]
    assert files_missing_id(game, ui, required_id) == [filename]
    assert files_missing_id(game, ui, "2") == []


def test_elfinventory_9547_is_inserted_hidden_when_missing() -> None:
    official_elf = """<Root_Node>
    <BaseWndProperty WindowID="1" WindowText="Elf" WindowLeft="0" WindowTop="0" WindowHeight="100" WindowWidth="100">
        <Container_Node Child_Cnt="2">
            <Style CtrlType="1" />
            <BaseWndProperty WindowID="4" WindowLeft="0" WindowTop="0" WindowHeight="10" WindowWidth="10" Visible="1" />
            <Style CtrlType="2097152" />
            <BaseWndProperty WindowID="9547" WindowText="" WindowLeft="290" WindowTop="0" WindowHeight="11" WindowWidth="257" Visible="1" FixSize="0" Drag="0" Drop="0">
                <BackGroundMap BGmap="main.dds">
                    <NorUV NorUVLeft="0" NorUVTop="0" NorUVWidth="5" NorUVHeight="6" />
                </BackGroundMap>
                <TrackNode Max="1" Min="1" cur="0" Page="1">
                    <ThumbUV ThumbUVLeft="986" ThumbUVTop="301" ThumbUVWidth="11" ThumbUVHeight="46" />
                </TrackNode>
            </BaseWndProperty>
        </Container_Node>
    </BaseWndProperty>
</Root_Node>"""
    custom_without = """<Root_Node>
    <BaseWndProperty WindowID="1" WindowText="Elf" WindowLeft="0" WindowTop="0" WindowHeight="100" WindowWidth="100">
        <Container_Node Child_Cnt="1">
            <Style CtrlType="1" />
            <BaseWndProperty WindowID="4" WindowLeft="0" WindowTop="0" WindowHeight="10" WindowWidth="10" Visible="1" />
        </Container_Node>
    </BaseWndProperty>
</Root_Node>"""

    text, inserted = insert_controls(custom_without, official_elf, {"9547"}, relative="ElfInventory.xml")
    assert inserted == ["9547"]
    assert 'Child_Cnt="2"' in text
    assert 'WindowID="9547"' in text
    assert 'WindowHeight="0" WindowWidth="0" Visible="0"' in text
    assert 'NorUVWidth="0" NorUVHeight="0"' in text
    assert 'ThumbUVWidth="0" ThumbUVHeight="0"' in text
    # Controle existente não é afetado
    assert 'WindowID="4" WindowLeft="0" WindowTop="0" WindowHeight="10" WindowWidth="10" Visible="1"' in text


def test_elfinventory_9547_existing_visible_control_is_untouched() -> None:
    official_elf = """<Root_Node>
    <BaseWndProperty WindowID="1">
        <Container_Node Child_Cnt="1">
            <Style CtrlType="2097152" />
            <BaseWndProperty WindowID="9547" WindowHeight="11" WindowWidth="257" Visible="1">
                <TrackNode Max="1" Min="1" cur="0" Page="1">
                    <ThumbUV ThumbUVLeft="986" ThumbUVTop="301" ThumbUVWidth="11" ThumbUVHeight="46" />
                </TrackNode>
            </BaseWndProperty>
        </Container_Node>
    </BaseWndProperty>
</Root_Node>"""

    text, inserted = insert_controls(official_elf, official_elf, {"9547"}, relative="ElfInventory.xml")
    assert inserted == []
    assert text == official_elf


def test_basicchar_5130_stays_visible_on_insert() -> None:
    official_bc = OFFICIAL.replace(
        'WindowID="5130" WindowLeft="9" WindowTop="3" WindowHeight="20" WindowWidth="8"',
        'WindowID="5130" WindowLeft="9" WindowTop="3" WindowHeight="20" WindowWidth="8" Visible="1"',
    )
    text, inserted = insert_controls(CUSTOM, official_bc, {"5130"}, relative="BasicChar.xml")
    assert inserted == ["5130"]
    assert 'WindowID="5130" WindowLeft="9" WindowTop="3" WindowHeight="20" WindowWidth="8" Visible="1"' in text


def test_insert_controls_strips_dangling_parent_node() -> None:
    official = """<Root_Node>
    <BaseWndProperty WindowID="1">
        <Container_Node Child_Cnt="2">
            <Style CtrlType="1" />
            <BaseWndProperty WindowID="1003" />
            <Style ParentNode="1003" CtrlType="262144" />
            <BaseWndProperty WindowID="2050" />
        </Container_Node>
    </BaseWndProperty>
</Root_Node>"""
    custom = """<Root_Node>
    <BaseWndProperty WindowID="1">
        <Container_Node Child_Cnt="0">
        </Container_Node>
    </BaseWndProperty>
</Root_Node>"""
    text, inserted = insert_controls(custom, official, {"2050"})
    assert inserted == ["2050"]
    assert '<Style CtrlType="262144" />' in text
    assert 'ParentNode="1003"' not in text


def test_insert_controls_preserves_existing_root_parent_node() -> None:
    official = """<Root_Node>
    <BaseWndProperty WindowID="1">
        <Container_Node Child_Cnt="1">
            <Style ParentNode="1" CtrlType="262144" />
            <BaseWndProperty WindowID="2050" />
        </Container_Node>
    </BaseWndProperty>
</Root_Node>"""
    custom = """<Root_Node>
    <BaseWndProperty WindowID="1">
        <Container_Node Child_Cnt="0">
        </Container_Node>
    </BaseWndProperty>
</Root_Node>"""
    text, inserted = insert_controls(custom, official, {"2050"})
    assert inserted == ["2050"]
    assert '<Style ParentNode="1" CtrlType="262144" />' in text


def test_insert_controls_preserves_parent_node_inserted_before_child() -> None:
    official = """<Root_Node>
    <BaseWndProperty WindowID="1">
        <Container_Node Child_Cnt="2">
            <Style CtrlType="1" />
            <BaseWndProperty WindowID="100" />
            <Style ParentNode="100" CtrlType="262144" />
            <BaseWndProperty WindowID="1100" />
        </Container_Node>
    </BaseWndProperty>
</Root_Node>"""
    custom = """<Root_Node>
    <BaseWndProperty WindowID="1">
        <Container_Node Child_Cnt="0">
        </Container_Node>
    </BaseWndProperty>
</Root_Node>"""
    text, inserted = insert_controls(custom, official, {"100", "1100"})
    assert inserted == ["100", "1100"]
    assert '<Style ParentNode="100" CtrlType="262144" />' in text


def test_known_update_ids_includes_legacy_violet_controls() -> None:
    from gf_ui_editor.game_updates import KNOWN_UPDATE_IDS

    assert "2050" in KNOWN_UPDATE_IDS["systemwnd.xml"]
    assert "204" in KNOWN_UPDATE_IDS["itemmallhot.xml"]
    assert "8000" in KNOWN_UPDATE_IDS["inventory.xml"]
    assert {"3030", "4027"}.issubset(KNOWN_UPDATE_IDS["option_ui.xml"])
    assert {"5130", "5131", "5132"}.issubset(KNOWN_UPDATE_IDS["basicchar.xml"])
    assert "9547" in KNOWN_UPDATE_IDS["elfinventory.xml"]


def test_option_ui_background_controls_are_required_and_inserted_hidden() -> None:
    """Sem o 8112 o jogo fecha ao carregar a UI (UISetingWnd.cpp não testa nulo)."""
    from gf_ui_editor.game_updates import KNOWN_UPDATE_IDS, insert_controls

    def xml(children: str, count: int) -> str:
        return (
            '<Root_Node><BaseWndProperty WindowID="8002">'
            f'<Container_Node Child_Cnt="{count}">{children}</Container_Node></BaseWndProperty></Root_Node>'
        )

    first = '<Style CtrlType="268435456" /><BaseWndProperty WindowID="3"></BaseWndProperty>'
    required = (
        '<Style CtrlType="268435456" /><BaseWndProperty WindowID="8112" WindowHeight="12" WindowWidth="12" Visible="1">'
        '<BackGroundMap BGmap="uiobj01.dds"><NorUV NorUVLeft="5" NorUVTop="6" NorUVWidth="12" NorUVHeight="12" /></BackGroundMap>'
        '<PictureNode><ForegroundUV ForegroundUVWidth="10" ForegroundUVHeight="10" /></PictureNode></BaseWndProperty>'
    )
    known = KNOWN_UPDATE_IDS["option_ui.xml"]
    assert "8112" in known
    text, inserted = insert_controls(xml(first, 1), xml(first + required, 2), set(known), relative="Option_ui.xml")
    assert inserted == ["8112"]
    assert 'Child_Cnt="2"' in text and 'CtrlType="268435456" /><BaseWndProperty WindowID="8112"' in text
    for size in ("WindowWidth", "WindowHeight", "NorUVWidth", "ForegroundUVWidth", "ForegroundUVHeight", "Visible"):
        assert f'{size}="0"' in text

    child = '<Style ParentNode="8112" CtrlType="33554432" /><BaseWndProperty WindowID="3028"></BaseWndProperty>'
    text, _ = insert_controls(xml(first, 1), xml(first + required + child, 3), set(known), relative="Option_ui.xml")
    assert 'WindowID="3028"' in text and "ParentNode" not in text


def test_main_window_is_compared_even_when_its_number_changed() -> None:
    """Option_video: a janela é 8000 na oficial e 1 nas UIs antigas; antes ela era pulada em silêncio."""
    official = OFFICIAL.replace('<BaseWndProperty WindowID="1">', '<BaseWndProperty WindowID="8000">').replace('ParentNode="1"', 'ParentNode="8000"')
    assert missing_controls(CUSTOM, official) == missing_controls(CUSTOM, OFFICIAL)
    text, inserted = insert_controls(CUSTOM, official, {"5130"})
    assert inserted == ["5130"] and text.count('WindowID="5130"') == 1
    assert 'Child_Cnt="3"' in text and "8000" not in text
