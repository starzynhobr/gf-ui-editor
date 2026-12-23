"""Caixa do ouro das UIs antigas (5 dígitos) alargada com a arte da própria UI."""
from types import SimpleNamespace

import numpy as np

from gf_ui_editor import coins, ui_health

GROUND, BORDER, FILL = (90, 80, 70, 255), (10, 10, 10, 255), (30, 40, 90, 255)


def _art(row: coins.Row, width: int = 420, height: int = 500) -> np.ndarray:
    art = np.zeros((height, width, 4), np.uint8)
    art[:] = GROUND
    end = row.left + coins.OLD_WIDTH
    art[row.top:row.top + coins.HEIGHT, row.left:end] = BORDER
    art[row.top + 1:row.top + coins.HEIGHT - 1, row.left + 1:end - 1] = FILL
    art[row.top + 3:row.top + 12, end + 2:end + 11] = (255, 215, 0, 255)  # moeda
    return art


def _control(window_id: str, rect, states=(), *, texture="", root=False, style="33554432"):
    return SimpleNamespace(window_id=window_id, rect=rect, states=list(states), texture=texture, is_root=root, style=style)


def test_box_grows_and_pushes_the_coins() -> None:
    for rows in coins.ROWS.values():
        for row in rows:
            art = _art(row)
            assert coins.has_old_box(art, row.left, row.top)
            wide = coins.widen(art, row)
            line = wide[row.top + 7, :, :3]
            inside = np.nonzero((line == FILL[:3]).all(1))[0]
            assert (inside[0], inside[-1]) == (row.new_left + 1, row.new_left + row.new_width - 2)
            assert len(inside) >= 36  # seis dígitos de 6 pixels
            coin = np.nonzero((line == (255, 215, 0)).all(1))[0]
            assert coin[0] == row.left + coins.OLD_WIDTH + 2 + row.push and len(coin) == 9
            assert not coins.has_old_box(wide, row.left, row.top)
            untouched = np.ones(art.shape[:2], bool)
            untouched[row.top:row.top + coins.HEIGHT] = False
            assert (wide[untouched] == art[untouched]).all()


def test_gradient_ground_has_no_seam_after_the_push() -> None:
    row = coins.ROWS["tradeui.xml"][0]
    art = _art(row)
    ramp = np.tile((np.arange(art.shape[1]) // 3 + 40).astype(np.uint8)[None, :, None], (art.shape[0], 1, 3))
    ground = (art == GROUND).all(-1)
    art[ground, :3] = ramp[ground]
    line = coins.widen(art, row)[row.top + 1, row.new_left + row.new_width:, 0].astype(int)
    assert np.abs(np.diff(line)).max() <= 2


def test_author_layout_is_left_alone() -> None:
    row = coins.ROWS["inventory.xml"][0]
    plain = np.zeros((66, 418, 4), np.uint8)
    ground = _control(row.ground, (0, 98, 418, 66), [(0, 0, 418, 66)], texture="A.dds")
    assert coins.old_rows("Inventory.xml", [ground], lambda _name: plain) == []
    moved = _art(coins.Row(row.ground, row.left, row.top - 98 + 5, 0, 0, ""), 418, 66)
    assert coins.old_rows("Inventory.xml", [ground], lambda _name: moved) == []
    old = _art(coins.Row(row.ground, row.left, row.top - 98, 0, 0, ""), 418, 66)
    assert [found for found, _ground in coins.old_rows("Inventory.xml", [ground], lambda _name: old)] == [row]
    assert coins.old_rows("Outra.xml", [ground], lambda _name: old) == []


def test_auction_prices_move_only_next_to_the_old_bar() -> None:
    bar = _control("1502", (365, 154, 97, 16), [(0, 516, 97, 16)])
    controls = [
        bar, _control("3500", (399, 162, 0, 0)), _control("1501", (424, 157, 10, 10)),
        _control("3502", (449, 162, 0, 0)), _control("9", (399, 300, 0, 0)),
    ]
    assert coins.old_prices("AuctionBuy.xml", controls) == {"3500": (404, 162, 0, 0), "1501": (426, 157, 10, 10)}
    assert coins.old_prices("AuctionBuy.xml", controls[1:]) == {}
    assert coins.old_prices("Shop.xml", controls) == {}


def test_sort_button_borrows_the_other_button() -> None:
    def button(window_id: str, left: int, top: int, width: int, height: int, crop: int) -> str:
        states = "".join(
            f'<{name}UV {name}UVLeft="{crop}" {name}UVTop="{index * 20}" {name}UVWidth="{width}" {name}UVHeight="{height}" />'
            for index, name in enumerate(("Focus", "Down", "Disable"), 1)
        )
        return (
            f'<Style ParentNode="1002" CtrlType="262144" /><BaseWndProperty WindowID="{window_id}" WindowLeft="{left}" '
            f'WindowTop="{top}" WindowHeight="{width}" WindowWidth="{height}"><BackGroundMap BGmap="main.dds">'
            f'<NorUV NorUVLeft="{crop}" NorUVTop="0" NorUVWidth="{width}" NorUVHeight="{height}" /></BackGroundMap>'
            f'<BaseCtrlProperty FontColor="{crop}" /><ButtonNode BtnState="0">{states}</ButtonNode></BaseWndProperty>'
        )

    text = (
        '<Root_Node><Style Style="0" /><BaseWndProperty WindowID="1" WindowHeight="418" WindowWidth="164">'
        '<Container_Node Child_Cnt="2">' + button("5002", 348, 140, 64, 18, 536) + button("7000", 131, 142, 31, 14, 655)
        + "</Container_Node></BaseWndProperty></Root_Node>"
    )
    fixed = ui_health._widen_sort_button(text)
    known = {control.window_id: control for control in ui_health._controls(fixed)}
    assert known["7000"].rect == (131, 142, 70, 16) and known["7000"].states == known["5002"].states
    assert 'FontColor="655"' in fixed  # a cor do texto continua a da UI
    assert ui_health._widen_sort_button(fixed) == fixed
