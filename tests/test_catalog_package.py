"""Pacote do catálogo: exportar e cada item do checklist "No PC de quem instala" (vault/catalogo.md)."""

from __future__ import annotations

import hashlib
import json
import zipfile

import pytest

from gf_ui_editor import catalog_package as cp, text_data
from gf_ui_editor.project import Project

from catalog_helpers import OFFICIAL, dds_header, kit, make_dds, make_game, manifest, package_bytes, write_package, xml

GOOD = {"ui/Window.xml": xml(99), "ui/New.dds": make_dds(8, 8)}


def refused(tmp_path, data: bytes, code: str, **kwargs) -> cp.PackageError:
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "pkg.zip"
    path.write_bytes(data)
    with pytest.raises(cp.PackageError) as info:
        cp.validate_package(path, tmp_path / "out", **kwargs)
    assert info.value.code == code, info.value
    out = tmp_path / "out"
    # Nada fora da pasta de destino; e nada de arquivo proibido dentro.
    assert not (tmp_path / "evil.xml").exists()
    if out.exists():
        assert not any(path.suffix.lower() not in (".xml", ".dds", ".json") for path in out.rglob("*") if path.is_file())
    return info.value


def test_valid_package_is_extracted_rewritten(tmp_path):
    path = write_package(tmp_path / "pkg.zip", {**GOOD, "texts.json": kit()}, language="pt")
    contents = cp.validate_package(path, tmp_path / "out", expected_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    assert sorted(contents.ui_files) == ["New.dds", "Window.xml"]
    assert (tmp_path / "out" / "ui" / "Window.xml").read_bytes() == GOOD["ui/Window.xml"]
    assert contents.texts["language"] == "pt" and contents.language == "pt"


# ---- extração segura -----------------------------------------------------------
@pytest.mark.parametrize("name, code", [
    ("../evil.xml", "bad_path"),
    ("ui/../../evil.xml", "bad_path"),
    ("/evil.xml", "bad_path"),
    ("C:/evil.xml", "bad_path"),
    ("ui/Window.xml:stream", "bad_path"),  # fluxo alternativo do NTFS
    ("ui/CON.xml", "reserved_name"),
    ("ui/nul.dds", "reserved_name"),
    ("ui/com1.xml", "reserved_name"),
    ("ui/" + "a" * 200 + ".xml", "bad_path"),
    ("ui/sub/Window.xml", "bad_path"),  # sem subpastas em ui/
    ("ui/Window.xml ", "bad_path"),
    ("ui/Window.xml.", "bad_path"),
])
def test_dangerous_names_are_refused(tmp_path, name, code):
    info = zipfile.ZipInfo("placeholder")
    info.filename = name  # sem a normalização do ZipInfo: como um zip malicioso traria
    refused(tmp_path, package_bytes(GOOD, raw_entries=[(info, xml())]), code)


def test_backslash_names_are_refused():
    with pytest.raises(cp.PackageError):
        cp.check_member_name("ui\\..\\evil.xml")


def test_symlink_is_refused(tmp_path):
    info = zipfile.ZipInfo("ui/Link.xml")
    info.external_attr = (0o120777 << 16)
    data = package_bytes(GOOD, raw_entries=[(info, b"C:/Windows/win.ini")])
    refused(tmp_path, data, "link")


def test_destination_is_recomputed_inside(tmp_path):
    with pytest.raises(cp.PackageError):
        cp._inside(tmp_path.resolve(), "../x.xml")


# ---- nome do pacote vira pasta ---------------------------------------------------
@pytest.mark.parametrize("name, expected", [
    ("CON", "UI-CON"),
    ("../../Windows", "Windows"),
    ("a/b\\c:d", "abcd"),
    ("   ", "UI-Projeto"),
    ("STZ UI", "STZ-UI"),
])
def test_package_name_is_cleaned_for_folders(name, expected):
    assert cp.folder_name(name) == expected


def test_manifest_name_with_path_characters_is_refused(tmp_path):
    refused(tmp_path, package_bytes(GOOD, name="../UI"), "bad_manifest")


# ---- só extensões permitidas -----------------------------------------------------
@pytest.mark.parametrize("name", ["ui/run.exe", "ui/x.dll", "ui/a.ini", "T_Item.ini", "script.ps1", "ui/a.png", "ui/a.tga"])
def test_only_allowed_extensions(tmp_path, name):
    files = {**GOOD, name: b"MZ"}
    refused(tmp_path, package_bytes(files), "not_allowed")


def test_files_outside_the_manifest_are_refused(tmp_path):
    info = zipfile.ZipInfo("ui/Extra.xml")
    refused(tmp_path, package_bytes(GOOD, raw_entries=[(info, xml())]), "not_listed")


def test_missing_listed_file_is_refused(tmp_path):
    data = package_bytes({}, manifest_data=manifest(GOOD))
    refused(tmp_path, data, "missing_file")


def test_duplicate_names_differing_in_case_are_refused(tmp_path):
    info = zipfile.ZipInfo("ui/WINDOW.xml")
    refused(tmp_path, package_bytes(GOOD, raw_entries=[(info, xml())]), "duplicate")


# ---- zip bomb --------------------------------------------------------------------
def test_total_size_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(cp, "MAX_TOTAL_SIZE", 1000)
    big = make_dds(32, 32)
    refused(tmp_path, package_bytes({"ui/Big.dds": big}), "too_large")


def test_file_count_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(cp, "MAX_FILES", 3)
    files = {f"ui/W{i}.xml": xml(i) for i in range(10)}
    refused(tmp_path, package_bytes(files), "too_many_files")


def test_compression_ratio_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(cp, "MAX_RATIO", 5)
    zeros = dds_header(1024, 512) + bytes(1024 * 512 * 4)
    refused(tmp_path, package_bytes({"ui/Zero.dds": zeros}), "compression_ratio")


def test_header_size_lies_are_caught_while_reading(tmp_path):
    """O tamanho declarado no manifesto é menor que o real: a leitura para no limite."""
    real = make_dds(16, 16)
    files = {"ui/A.dds": real}
    data_manifest = manifest(files)
    data_manifest["files"][0]["size"] = 200
    refused(tmp_path, package_bytes(files, manifest_data=data_manifest), "too_large")


# ---- DDS -------------------------------------------------------------------------
def test_dds_too_large(tmp_path):
    refused(tmp_path, package_bytes({"ui/Huge.dds": dds_header(8192, 16) + bytes(16)}), "dds_too_large")


def test_dds_header_must_match_size(tmp_path):
    refused(tmp_path, package_bytes({"ui/Short.dds": dds_header(64, 64) + bytes(100)}), "bad_dds")


def test_dds_garbage_and_dx10_refused(tmp_path):
    refused(tmp_path, package_bytes({"ui/Fake.dds": b"MZ" + bytes(200)}), "bad_dds")
    refused(tmp_path, package_bytes({"ui/Dx10.dds": dds_header(4, 4, fourcc=b"DX10") + bytes(100)}), "bad_dds")


def test_dxt_sizes_accepted():
    cp.check_dds("ui/a.dds", dds_header(8, 8, fourcc=b"DXT1") + bytes(32))
    cp.check_dds("ui/b.dds", dds_header(8, 8, fourcc=b"DXT5") + bytes(64))


# ---- XML -------------------------------------------------------------------------
BILLION_LAUGHS = b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]><Root_Node>&lol2;</Root_Node>'


@pytest.mark.parametrize("raw", [
    BILLION_LAUGHS,
    b'<!ENTITY x SYSTEM "file:///C:/Windows/win.ini"><Root_Node/>',
    b'<!doctype r><Root_Node/>',
])
def test_xml_with_dtd_is_refused(tmp_path, raw):
    refused(tmp_path, package_bytes({"ui/Evil.xml": raw}), "xml_doctype")


def test_xml_the_editor_does_not_understand_is_refused(tmp_path):
    refused(tmp_path, package_bytes({"ui/Broken.xml": b"<Root_Node><a></Root_Node>"}), "bad_xml")
    long_attr = xml().replace(b'WindowID="1"', b'WindowID="1" WindowText="' + b"A" * 5000 + b'"')
    refused(tmp_path, package_bytes({"ui/Long.xml": long_attr}), "bad_xml")
    stray = xml().replace(b"</Root_Node>", b"lixo</Root_Node>")
    refused(tmp_path, package_bytes({"ui/Stray.xml": stray}), "bad_xml")


# ---- textos ----------------------------------------------------------------------
@pytest.mark.parametrize("fields, code", [
    (["Armadura|99999|Hack"], "text_injection"),
    (["Linha\r\n99999|registro novo"], "text_injection"),
    (["Linha\n 42 |outro"], "text_injection"),
    (["中文"], "bad_texts"),  # fora do cp1252
])
def test_text_kit_injection_is_refused(tmp_path, fields, code):
    data = json.dumps({"language": "pt", "files": {"T_Item.ini": {"15270": {"fields": fields, "original": []}}}}).encode()
    refused(tmp_path, package_bytes({"texts.json": data}, type="texts", language="pt"), code)


def test_text_kit_columns_and_names(tmp_path):
    bad_columns = json.dumps({"language": "pt", "files": {"T_Item.ini": {"1": {"fields": ["a", "b"], "original": ["a"]}}}}).encode()
    refused(tmp_path, package_bytes({"texts.json": bad_columns}, type="texts", language="pt"), "text_columns")
    bad_name = json.dumps({"language": "pt", "files": {"../x.ini": {"1": {"fields": ["a"]}}}}).encode()
    refused(tmp_path / "b", package_bytes({"texts.json": bad_name}, type="texts", language="pt"), "bad_texts")


def test_text_kit_requires_language(tmp_path):
    refused(tmp_path, package_bytes({"texts.json": kit()}, type="texts", language=None), "language_required")
    refused(tmp_path / "b", package_bytes({"texts.json": kit("en")}, type="texts", language="pt"), "bad_texts")


# ---- hash ------------------------------------------------------------------------
def test_index_hash_is_checked_before_opening(tmp_path):
    data = package_bytes(GOOD)
    refused(tmp_path, data, "hash_mismatch", expected_sha256="0" * 64)


def test_file_hash_must_match_manifest(tmp_path):
    data_manifest = manifest(GOOD)
    data_manifest["files"][0]["sha256"] = "1" * 64
    refused(tmp_path, package_bytes(GOOD, manifest_data=data_manifest), "file_hash")


def test_bad_manifest_fields(tmp_path):
    for override in ({"format": 2}, {"type": "exe"}, {"version": "latest"}, {"summary": "x" * 300}, {"based_on": "../x"}):
        target = tmp_path / str(len(list(tmp_path.iterdir())))
        target.mkdir()
        path = target / "p.zip"
        path.write_bytes(package_bytes(GOOD, **override))
        with pytest.raises(cp.PackageError):
            cp.validate_package(path, target / "out")


def test_not_a_zip(tmp_path):
    refused(tmp_path, b"MZ\x90\x00 not a zip", "bad_zip")


# ---- exportar ----------------------------------------------------------------------
def test_export_takes_only_what_differs_and_validates(tmp_path):
    game = make_game(tmp_path)
    project = Project.create("Minha UI", game / "UI", game, tmp_path / "projects", light=True)
    (project.ui_dir / "Window.xml").write_bytes(xml(77))
    (project.ui_dir / "Extra.dds").write_bytes(make_dds(4, 4))
    (project.ui_dir / "sub").mkdir()
    (project.ui_dir / "sub" / "Deep.xml").write_bytes(xml(5))
    text_data.save_edits(project.root, {"T_Item.ini": {
        "15270": text_data.TextEdit(["Armadura Nova", "Desc"], ["Armadura", "Desc"]),
        "15271": text_data.TextEdit(["Elmo", "Outra"], ["Elmo", "Outra"]),  # igual ao original: fica de fora
    }})
    result = cp.export_package(project, tmp_path / "out.zip", {
        "name": "Minha UI", "type": "partial", "version": "1.2.0", "language": "pt",
    })
    assert sorted(result.ui_files) == ["Extra.dds", "Window.xml"]
    assert result.skipped == ["sub/Deep.xml"] and result.texts == 1
    assert result.manifest["game"]["ui_list_crc"] and result.manifest["game"]["texts_list_crc"]
    contents = cp.validate_package(result.path, tmp_path / "check")
    assert contents.texts["files"]["T_Item.ini"] == {"15270": {"fields": ["Armadura Nova", "Desc"], "original": ["Armadura", "Desc"]}}
    with zipfile.ZipFile(result.path) as archive:
        names = archive.namelist()
    assert "ui/Other.xml" not in names and "ui/Main.dds" not in names and "ui/itemicon/Sword.dds" not in names
    assert OFFICIAL  # o oficial continua vindo do jogo de quem instala


def test_ui_leaves_in_the_launcher_format(tmp_path):
    """O launcher importa a pasta com o nome da UI e os XML soltos nela (testado no jogo em 23/12/2026)."""
    game = make_game(tmp_path)
    project = Project.create("Minha UI", game / "UI", game, tmp_path / "projects", light=True)
    (project.ui_dir / "Window.xml").write_bytes(xml(77))
    result = cp.export_package(project, tmp_path / "out.zip", {"name": "Minha UI", "type": "ui", "version": "1.0.0"})
    with zipfile.ZipFile(result.path) as archive:
        assert sorted(archive.namelist()) == ["Minha-UI/Window.xml", "Minha-UI/manifest.json"]
    assert [entry["path"] for entry in result.manifest["files"]] == ["ui/Window.xml"]  # o servidor lê como antes
    contents = cp.validate_package(result.path, tmp_path / "check")
    assert contents.ui_files == ["Window.xml"] and (tmp_path / "check" / "ui" / "Window.xml").is_file()


@pytest.mark.parametrize("entry, folder, code", [
    ("Fora.xml", "UI-X", "not_allowed"),  # solto ao lado da pasta
    ("Outra/Window.xml", "UI-X", "not_allowed"),
    ("UI-X/../Window.xml", "UI-X", "bad_path"),
    ("UI-X/sub/Window.xml", "UI-X", "bad_path"),
    ("UI-X/Program.exe", "UI-X", "not_allowed"),
    ("UI-X/Window.xml", "UI-Y", "bad_manifest"),  # o manifesto fala de outra pasta
    ("UI-X/Window.xml", None, "bad_manifest"),
])
def test_launcher_format_keeps_every_check(tmp_path, entry, folder, code):
    data = {"ui/Window.xml": xml()}
    path = tmp_path / "p.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("UI-X/manifest.json", json.dumps(manifest(data, type="ui", **({"folder": folder} if folder else {}))))
        archive.writestr(entry, xml())
    with pytest.raises(cp.PackageError) as error:
        cp.validate_package(path, tmp_path / "out")
    assert error.value.code == code


def test_export_texts_without_language_is_refused(tmp_path):
    game = make_game(tmp_path)
    project = Project.create("Kit", game / "UI", game, tmp_path / "projects", light=True)
    text_data.save_edits(project.root, {"T_Item.ini": {"15270": text_data.TextEdit(["A", "B"], ["Armadura", "Desc"])}})
    with pytest.raises(cp.PackageError) as info:
        cp.export_package(project, tmp_path / "k.zip", {"name": "Kit", "type": "texts", "version": "1.0.0"})
    assert info.value.code == "language_required"
    result = cp.export_package(project, tmp_path / "k.zip", {"name": "Kit", "type": "texts", "version": "1.0.0", "language": "pt"})
    assert result.ui_files == [] and result.texts == 1


def test_export_nothing_changed(tmp_path):
    game = make_game(tmp_path)
    project = Project.create("Vazio", game / "UI", game, tmp_path / "projects", light=True)
    with pytest.raises(cp.PackageError) as info:
        cp.export_package(project, tmp_path / "v.zip", {"name": "Vazio", "type": "ui", "version": "1.0.0"})
    assert info.value.code == "empty"


def test_partial_ships_only_the_chosen_files(tmp_path):
    game = make_game(tmp_path)
    project = Project.create("Parcial", game / "UI", game, tmp_path / "projects", light=True)
    (project.ui_dir / "Window.xml").write_bytes(xml(77))
    (project.ui_dir / "Extra.dds").write_bytes(make_dds(4, 4))
    result = cp.export_package(project, tmp_path / "p.zip", {
        "name": "Parcial", "type": "partial", "version": "1.0.0", "files": ["window.xml"],
    })
    assert result.ui_files == ["Window.xml"]
    with zipfile.ZipFile(result.path) as archive:
        assert sorted(archive.namelist()) == ["Parcial/Window.xml", "Parcial/manifest.json"]
    with pytest.raises(cp.PackageError) as info:
        cp.export_package(project, tmp_path / "n.zip", {"name": "Parcial", "type": "partial", "version": "1.0.0", "files": []})
    assert info.value.code == "empty"


def test_text_kit_ships_only_texts_with_counts_and_samples(tmp_path):
    game = make_game(tmp_path)
    project = Project.create("Kit", game / "UI", game, tmp_path / "projects", light=True)
    (project.ui_dir / "Window.xml").write_bytes(xml(77))  # janela alterada não entra num kit
    text_data.save_edits(project.root, {"T_Item.ini": {
        "15270": text_data.TextEdit(["Armadura Nova", "$13$Desc nova"], ["Armadura", "$13$Desc"]),
        "15271": text_data.TextEdit(["Elmo", "$7$Outra\r\nlinha"], ["Elmo", "Outra"]),
    }})
    texts = cp.project_texts(project, "pt")
    samples = cp.text_samples(texts)
    assert samples == [
        {"file": "T_Item.ini", "id": "15270", "before": "Armadura", "after": "Armadura Nova"},
        {"file": "T_Item.ini", "id": "15271", "before": "Outra", "after": "Outra linha"},
    ]
    sent = [*samples, {"file": "../x.ini", "id": "1", "after": "x"}, {"file": "T_Item.ini", "id": "9", "after": "y" * 900}]
    result = cp.export_package(project, tmp_path / "k.zip", {
        "name": "Kit", "type": "texts", "version": "1.0.0", "language": "pt", "samples": sent,
    })
    with zipfile.ZipFile(result.path) as archive:
        assert sorted(archive.namelist()) == ["manifest.json", "texts.json"]
    assert result.manifest["texts"] == {"T_Item.ini": 2}
    assert result.manifest["samples"][:2] == samples
    assert len(result.manifest["samples"]) == 3 and len(result.manifest["samples"][2]["after"]) == cp.SAMPLE_MAX
    cp.validate_package(result.path, tmp_path / "check")


def test_manifest_samples_are_checked():
    base = {
        "format": 1, "name": "Kit", "type": "texts", "version": "1.0.0", "language": "pt", "files": [],
    }
    cp.check_manifest({**base, "samples": [{"file": "T_Item.ini", "id": "1", "before": "", "after": "a"}], "texts": {"T_Item.ini": 1}})
    for bad in (
        {"samples": [{"file": "T_Item.ini", "id": "1", "after": ""}]},
        {"samples": [{"file": "x.ini", "id": "1", "after": "a"}]},
        {"samples": [{"file": "T_Item.ini", "id": "a", "after": "a"}]},
        {"samples": [{"file": "T_Item.ini", "id": "1", "after": "a" * 301}]},
        {"samples": [{"file": "T_Item.ini", "id": "1", "after": "a"}] * 6},
        {"texts": {"T_Item.ini": -1}},
        {"texts": {"../T.ini": 1}},
    ):
        with pytest.raises(cp.PackageError):
            cp.check_manifest({**base, **bad})


# ---- pastas de resolução -------------------------------------------------------
def test_screen_folders_are_accepted_only_for_xml(tmp_path):
    path = write_package(tmp_path / "pkg.zip", {**GOOD, "ui/1600x900/Window.xml": xml(5)})
    contents = cp.validate_package(path, tmp_path / "out")
    assert "1600x900/Window.xml" in contents.ui_files
    assert (tmp_path / "out" / "ui" / "1600x900" / "Window.xml").is_file()
    refused(tmp_path / "dds", package_bytes({**GOOD, "ui/1600x900/New.dds": make_dds(8, 8)}), "not_allowed")
    refused(tmp_path / "deep", package_bytes({**GOOD, "ui/1600x900/a/Window.xml": xml(5)}), "bad_path")


def test_complete_ui_takes_its_screen_folders_and_installs_them(tmp_path):
    from gf_ui_editor import multi_resolution as mr

    game = make_game(tmp_path / "game")
    project = Project.create("Telas", game / "UI", game, projects_root=tmp_path / "projects")
    (project.ui_dir / "BasicChar.xml").write_bytes(xml(99))
    (project.ui_dir / "1600x900").mkdir()
    (project.ui_dir / "1600x900" / "BasicChar.xml").write_bytes(xml(42))
    project.files(refresh=True)
    result = cp.export_package(project, tmp_path / "pkg.zip", {"name": "Telas", "type": "ui", "version": "1.0.0"})
    assert mr.ResolutionStore(project.root).load().base is None
    paths = {entry["path"] for entry in result.manifest["files"]}
    assert "ui/1600x900/BasicChar.xml" in paths
    with zipfile.ZipFile(result.path) as archive:
        assert "Telas/1600x900/BasicChar.xml" in archive.namelist()  # o formato que o launcher importa
    contents = cp.validate_package(result.path, tmp_path / "out")
    assert "1600x900/BasicChar.xml" in contents.ui_files
    partial = cp.export_package(project, tmp_path / "partial.zip", {"name": "Parte", "type": "partial", "version": "1.0.0"})
    assert not any("1600x900" in entry["path"] for entry in partial.manifest["files"])
