"""Testes do serviço de revisão do modo moderador (catalog_mod)."""

from __future__ import annotations

import base64
import io
from pathlib import Path
import struct
import zlib

from PIL import Image
import pytest

from gf_ui_editor import catalog_mod as cm, catalog_package as cp
from harness.catalog_fake import build_package


def _rgba_dds(img: Image.Image) -> bytes:
    rgba = img.convert("RGBA")
    w, h = rgba.size
    header = struct.pack(
        "<4s7I44x2I4s5I5I",
        b"DDS ", 124, 0x100F, h, w, w * 4, 0, 0,
        32, 0x41, b"\0\0\0\0", 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000,
        0x1000, 0, 0, 0, 0,
    )
    # Pillow writes RGBA; DDS with masks 0xFF0000/0xFF00/0xFF/0xFF000000 is BGRA.
    r, g, b, a = rgba.split()
    bgra = Image.merge("RGBA", (b, g, r, a))
    return header + bgra.tobytes()


def _write_game(tmp_path: Path, ui_files: dict[str, bytes]) -> Path:
    game = tmp_path / "game"
    ui_dir = game / "UI"
    ui_dir.mkdir(parents=True)
    lines = []
    for name, data in ui_files.items():
        (ui_dir / name).write_bytes(data)
        crc = f"{zlib.crc32(data) & 0xFFFFFFFF:08X}"
        lines.append(f"UI\\{name}|{len(data)}|{crc}|0|0|")
    (game / "GameDataFileList.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return game


def _decode_data_url(url: str) -> Image.Image:
    assert url.startswith("data:image/png;base64,")
    raw = base64.b64decode(url.split(",", 1)[1])
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def _sample_xml(atlas: str, *, left: int = 0, top: int = 0, width: int = 24, height: int = 24) -> bytes:
    return (
        '<?xml version="1.0" encoding="big5"?>\r\n'
        '<Root_Node><BaseWndProperty WindowID="1" WindowLeft="0" WindowTop="0" WindowHeight="24" WindowWidth="24">'
        f'<BackGroundMap BGmap="{atlas}"><NorUV NorUVLeft="{left}" NorUVTop="{top}" NorUVWidth="{width}" NorUVHeight="{height}"/>'
        '</BackGroundMap></BaseWndProperty></Root_Node>\r\n'
    ).encode("big5")


def test_extract_xml_uvs_reads_nor_button_and_progress_offsets():
    raw = (
        '<Root_Node><BaseWndProperty WindowID="1">'
        '<BackGroundMap BGmap="Main.dds"><NorUV NorUVLeft="10" NorUVTop="20" NorUVWidth="30" NorUVHeight="12"/></BackGroundMap>'
        '<ButtonNode><FocusUV FocusUVLeft="50" FocusUVTop="20" FocusUVWidth="30" FocusUVHeight="12"/></ButtonNode>'
        '<ProgressNode><OffSetUV><SOffset-0 x="0" y="14"/></OffSetUV></ProgressNode>'
        '</BaseWndProperty></Root_Node>'
    ).encode("big5")
    uvs = cm.extract_xml_uvs(raw)
    assert "main.dds" in uvs
    assert (10, 20, 30, 12) in uvs["main.dds"]
    assert (50, 20, 30, 12) in uvs["main.dds"]
    assert (10, 34, 30, 12) in uvs["main.dds"]


def test_prepare_review_flags_unused_changes_and_sorts_new_first(tmp_path: Path):
    base_img = Image.new("RGBA", (64, 64), (20, 40, 80, 255))
    inside_img = base_img.copy()
    inside_img.paste((220, 180, 40, 255), (2, 2, 20, 20))  # inside NorUV (0,0,24,24)

    outside_img = base_img.copy()
    outside_img.paste((255, 0, 200, 255), (40, 40, 56, 56))  # 16x16 = 256px outside UV

    game = _write_game(tmp_path, {
        "a_clean.dds": _rgba_dds(base_img),
        "b_dirty.dds": _rgba_dds(base_img),
        "c_unknown.dds": _rgba_dds(base_img),
        "win.xml": _sample_xml("a_clean.dds"),
        "win2.xml": _sample_xml("b_dirty.dds"),
    })

    new_dds = _rgba_dds(Image.new("RGBA", (32, 32), (10, 200, 100, 255)))
    zip_bytes = build_package(
        {"name": "Mod Test", "type": "ui", "version": "1.0.0"},
        {
            "ui/a_clean.dds": _rgba_dds(inside_img),
            "ui/b_dirty.dds": _rgba_dds(outside_img),
            "ui/c_unknown.dds": _rgba_dds(outside_img),
            "ui/z_brand_new.dds": new_dds,
        },
    )
    zip_path = tmp_path / "pkg.zip"
    zip_path.write_bytes(zip_bytes)

    session = cm.prepare_review("ver_1", zip_path, game_dir=game, projects_root=tmp_path / "projects")
    try:
        ordered = [item.name for item in session.sorted_dds()]
        # New first, then unused-area warnings, then remaining alphabetical.
        assert ordered == ["z_brand_new.dds", "b_dirty.dds", "a_clean.dds", "c_unknown.dds"]

        assert session.dds["z_brand_new.dds"].is_new is True
        assert session.dds["a_clean.dds"].uv_known is True
        assert session.dds["a_clean.dds"].changed_pixels > 0
        assert session.dds["a_clean.dds"].has_unused_changes is False

        assert session.dds["b_dirty.dds"].uv_known is True
        assert session.dds["b_dirty.dds"].unused_changed_pixels >= 200
        assert session.dds["b_dirty.dds"].has_unused_changes is True

        # No XML references c_unknown.dds -> uv_known=False -> never falsely flagged.
        assert session.dds["c_unknown.dds"].uv_known is False
        assert session.dds["c_unknown.dds"].has_unused_changes is False

        rendered = cm.render_dds_review(session, "b_dirty.dds")
        assert rendered["new"] and rendered["official"] and rendered["diff"]
        diff_img = _decode_data_url(rendered["diff"])
        # Pixel inside altered unused region should be strongly red-tinted.
        r, g, b, _ = diff_img.getpixel((45, 45))
        assert r > 180 and r > g * 2 and r > b
        # Pixel in unchanged area should be dimmed dark.
        ur, ug, ub, _ = diff_img.getpixel((5, 5))
        assert ur < 40 and ug < 40 and ub < 40
    finally:
        folder = session.folder
        session.cleanup()
        assert not folder.exists()


def test_prepare_review_extracts_texts_and_rejects_bad_sha256(tmp_path: Path):
    kit = '{"language":"pt","files":{"T_Item.ini":{"100":{"fields":["$13$Espada Nova"],"original":["Espada"]}}}}'.encode("utf-8")
    zip_bytes = build_package(
        {"name": "Kit", "type": "texts", "version": "1.0.0", "language": "pt", "texts": {"T_Item.ini": 1}},
        {"texts.json": kit},
    )
    zip_path = tmp_path / "kit.zip"
    zip_path.write_bytes(zip_bytes)

    with pytest.raises(cp.PackageError):
        cm.prepare_review("ver_bad", zip_path, expected_sha256="0" * 64)

    session = cm.prepare_review("ver_ok", zip_path)
    try:
        assert session.text_rows == [{"file": "T_Item.ini", "id": "100", "before": "Espada", "after": "Espada Nova"}]
    finally:
        session.cleanup()
