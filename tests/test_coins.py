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
    assert coins.plan("Inventory.xml", [ground], lambda _name: plain) == coins.Plan()
    old = _art(coins.Row(row.ground, row.left, row.top - 98, 0, 0, ""), 418, 66)
    found = coins.plan("Inventory.xml", [ground], lambda _name: old)
    assert found.fields == [row.field] and (found.grounds["1002"][1] == coins.widen(old, row, 0, 98)).all()
    assert coins.plan("Outra.xml", [ground], lambda _name: old) == coins.Plan()


def _bag(art: np.ndarray, number=(41, 149), sort=None):
    ground = _control("1002", (0, 98, 418, 66), [(0, 0, 418, 66)], texture="A.dds")
    texts = [_control(key, (x, number[1], 0, 0)) for key, x in (("4001", number[0]), ("4002", 74), ("4003", 107))]
    like = _control("5002", (348, 140, 64, 18), [(0, i, 64, 18) for i in range(4)], style="262144")
    buttons = [like, _control("7000", sort, [(9, 9, 31, 14)] * 4, style="262144")] if sort else []
    return [ground, *texts, *buttons], lambda _name: art


def _inside(line: np.ndarray, x: int) -> int:
    return coins._inner_width(line[None], x, 0)


def test_box_a_few_pixels_away_grows_where_the_author_put_it() -> None:
    art = _art(coins.Row("1002", 7, 41, 0, 0, ""), 418, 66)  # 2 pixels acima, como na UI do LoL
    found = coins.plan("Inventory.xml", *_bag(art, (41, 147)))
    wide = found.grounds["1002"][1]
    assert found.fields == ["4001"] and not found.places and _inside(wide[48], 20) == 39
    assert (wide[:, 44:] == art[:, 44:]).all()  # as moedas ficam no lugar


def test_frame_around_the_row_grows_with_the_box() -> None:
    art = _art(coins.Row("1002", 7, 41, 0, 0, ""), 418, 66)
    art[[38, 59], 4:125] = (255, 255, 255, 255)
    art[38:60, [4, 124]] = (255, 255, 255, 255)
    art[62] = (255, 0, 0, 255)  # linha que atravessa a janela
    found = coins.plan("Inventory.xml", *_bag(art, (41, 147)))
    wide = found.grounds["1002"][1]
    assert _inside(wide[48], 20) == 39 and (wide[:, :8] == art[:, :8]).all()
    assert (wide[38:60, 128] == 255).all() and (wide[45, 125:128] == GROUND).all() and (wide[62] == art[62]).all()
    assert found.places == {"4001": (45, 147, 0, 0), "4002": (78, 147, 0, 0), "4003": (111, 147, 0, 0)}


def test_unknown_narrow_box_becomes_the_reference_row() -> None:
    art = np.zeros((66, 418, 4), np.uint8)
    art[:] = GROUND
    art[42:60, 12:40] = FILL  # caixa estreita sem a borda de sempre
    row = np.full((16, 119, 4), 200, np.uint8)
    asked = []

    def component(found: coins.Row, area):
        asked.append(area)
        return row, {"4001": (41, 149, 0, 0), "9999": (50, 149, 0, 0)}

    controls, load = _bag(art, (30, 149))
    found = coins.plan("Inventory.xml", controls, load, component)
    assert asked == [(3, 141, 119, 16)] and (found.grounds["1002"][1][43:59, 3:122] == 200).all()
    assert found.places == {"4001": (41, 149, 0, 0)} and found.fields == ["4001"]
    assert coins.plan("Inventory.xml", controls, load) == coins.Plan()  # sem a UI Violet fica como está
    art[42:60, 3:44] = FILL  # já cabe
    assert coins.plan("Inventory.xml", controls, load, component) == coins.Plan()


def test_sort_button_grows_left_with_its_frame() -> None:
    art = np.zeros((66, 418, 4), np.uint8)
    art[:] = GROUND
    art[40:66, 308:343] = BORDER
    art[41:65, 309:342] = FILL
    found = coins.plan("Inventory.xml", *_bag(art, sort=(310, 143, 31, 14)))
    assert found.sort[2] == (271, 142, 70, 16) and found.fields == ["7000"]
    line = found.grounds["1002"][1][50]
    assert (line[269] == BORDER).all() and (line[270:342] == FILL).all() and (line[343:] == art[50, 343:]).all()
    crowded, load = _bag(art, sort=(310, 143, 31, 14))
    crowded.append(_control("8", (280, 140, 20, 20)))
    assert coins.plan("Inventory.xml", crowded, load) == coins.Plan()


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
    def widen(source: str) -> str:
        found = coins.plan("Inventory.xml", ui_health._controls(source), lambda _name: None).sort
        return ui_health._widen_sort_button(source, found[0].window_id, found[1].window_id, found[2]) if found else source

    fixed = widen(text)
    known = {control.window_id: control for control in ui_health._controls(fixed)}
    assert known["7000"].rect == (131, 142, 70, 16) and known["7000"].states == known["5002"].states
    assert 'FontColor="655"' in fixed  # a cor do texto continua a da UI
    assert widen(fixed) == fixed
