import json
import os
from pathlib import Path

import pytest

from gf_ui_editor import game_updates, project as project_module, storage, text_data
from gf_ui_editor.project import Project


def test_old_json_project_is_imported_into_sqlite_and_keeps_the_originals(tmp_path: Path) -> None:
    root = tmp_path / "Antigo"
    (root / "ui").mkdir(parents=True)
    (root / "ui" / "Menu.xml").write_bytes(b"<Root_Node />")
    (root / "data").mkdir()
    (root / "project.json").write_text(json.dumps({
        "name": "Antigo", "game_dir": str(tmp_path / "game"), "include_assets": False,
        "root_modes": {"Menu.xml": "center"}, "publish_folder": "STZ-UI",
        "reference_layers": ["Radar.xml", "Menu.xml"], "base_hashes": {"Menu.xml": "abc"},
    }), encoding="utf-8")
    (root / ".hash-cache.json").write_text(json.dumps({"Menu.xml": [13, 5, "def"]}), encoding="utf-8")
    (root / "data" / "text-edits.json").write_text(json.dumps(
        {"T_TextIndex.ini": {"935": {"fields": ["slots remaining."], "original": ["message slots remaining."]}}}
    ), encoding="utf-8")

    project = Project.load(root)
    assert (project.name, project.publish_folder, project.root_modes) == ("Antigo", "STZ-UI", {"Menu.xml": "center"})
    assert project.reference_layers == ["Radar.xml", "Menu.xml"]  # a ordem das camadas se mantém
    assert project.base_hashes == {"Menu.xml": "abc"}
    assert text_data.load_edits(root)["T_TextIndex.ini"]["935"].fields == ["slots remaining."]
    assert (root / storage.PROJECT_DB).is_file()
    assert (root / "project.json.migrated").is_file() and not (root / "project.json").exists()
    assert (root / "data" / "text-edits.json.migrated").is_file()
    assert project_module.list_projects(tmp_path) == [root]

    project.reference_layers = ["Menu.xml"]
    project.save_manifest()
    storage.close_all()
    assert Project.load(root).reference_layers == ["Menu.xml"]  # reabre do banco, sem JSON


def test_schema_version_is_recorded_so_future_migrations_can_run(tmp_path: Path) -> None:
    database = storage.project_database(tmp_path)
    assert database.query("PRAGMA user_version")[0][0] == len(storage.PROJECT_MIGRATIONS)
    storage.close_all()
    # Abrir de novo não reaplica as migrações já feitas.
    assert storage.project_database(tmp_path).query("PRAGMA user_version")[0][0] == len(storage.PROJECT_MIGRATIONS)


PT_EDIT = "Você não tem espaço para o item da sua bolsa. " * 30
EN_BACKUP = "You do not have space for the item in your bag."


@pytest.mark.parametrize(("edit_text", "game_language", "expected"), [
    # O texto das edições decide (no STZ-UI o backup oficial mais antigo estava em inglês e as edições em português).
    (PT_EDIT, "en", "pt"),
    # Texto curto demais para dizer: idioma atual do jogo.
    ("Editado", "fr", "fr"),
    ("Editado", None, "pt"),
])
def test_text_language_migration(tmp_path: Path, edit_text: str, game_language: str | None, expected: str) -> None:
    root, game = tmp_path / "project", tmp_path / "game"
    game.mkdir()
    if game_language:
        (game / "Launcher.ini").write_text(f"[Config]\nLanguage={game_language}\n")
    backup = root / ".history" / "data" / "20261026-111316"
    backup.mkdir(parents=True)
    (backup / "T_Item.ini").write_bytes("".join(f"{i}|{EN_BACKUP}|\r\n" for i in range(30)).encode("cp1252"))
    database = storage.Database(root / storage.PROJECT_DB, storage.PROJECT_MIGRATIONS[:1])
    with database.transaction() as connection:
        connection.execute("INSERT INTO settings VALUES ('game_dir', ?)", (json.dumps(str(game)),))
        connection.execute(
            "INSERT INTO text_edits VALUES ('T_Item.ini', '1', ?, '[\"Oficial\"]', '2026-10-26')", (json.dumps([edit_text]),)
        )
    database.close()

    store = storage.ProjectStore(root)
    assert store.text_edit_counts() == {expected: 1}
    assert store.db.query("SELECT fields, original, updated_at, language FROM text_edits") == [
        (json.dumps([edit_text]), '["Oficial"]', "2026-10-26", expected)
    ]
    assert text_data.load_edits(root, expected)["T_Item.ini"]["1"].language == expected


def test_official_versions_move_from_versions_json_to_the_shared_database(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(game_updates, "_versions_cache", None)
    cache = game_updates.cache_dir()
    cache.mkdir(parents=True)
    (cache / game_updates.VERSIONS).write_text(json.dumps({"basicchar.xml": ["AAA", "BBB"]}), encoding="utf-8")
    assert game_updates._versions() == {"basicchar.xml": ["AAA", "BBB"]}
    game_updates._record_version("BasicChar.xml", "CCC")
    assert (cache / "versions.json.migrated").is_file()
    monkeypatch.setattr(game_updates, "_versions_cache", None)
    assert storage.SharedStore(tmp_path).official_versions() == {"basicchar.xml": ["AAA", "BBB", "CCC"]}


def test_text_index_finds_substrings_and_only_rebuilds_changed_files(tmp_path: Path, monkeypatch) -> None:
    import os

    from PySide6.QtWidgets import QApplication

    from gf_ui_editor import texts_panel

    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    folder = tmp_path / "game" / "data" / "Translate"
    folder.mkdir(parents=True)
    (folder / "T_TextIndex.ini").write_bytes(b"935|message slots remaining.|\r\n936|Guild Rank|\r\n")
    (folder / "T_Item.ini").write_bytes("539|Runa Ação|Uma runa.|\r\n".encode("cp1252"))
    game = tmp_path / "game"
    assert text_data.sync_text_index(game, tmp_path / "projects") == 2
    assert text_data.sync_text_index(game, tmp_path / "projects") == 0  # nada mudou

    store = storage.TextIndexStore(tmp_path / "projects")
    rows, total = store.search(game, "SAGE SLO", 10)  # trecho no meio das palavras
    assert total == 1 and rows == [("T_TextIndex.ini", "935", ["message slots remaining."])]
    assert store.search(game, "ação", 10)[1] == 1
    assert store.search(game, "100%", 10)[1] == 0  # % é texto, não curinga

    (folder / "T_TextIndex.ini").write_bytes(b"935|slots remaining.|\r\n")
    os.utime(folder / "T_TextIndex.ini", ns=(1, 1))
    assert text_data.sync_text_index(game, tmp_path / "projects") == 1  # só o arquivo trocado
    assert store.search(game, "message", 10)[1] == 0

    panel = texts_panel.TextsPanel()
    panel.set_context(game, tmp_path / "project")
    assert panel.wait_for_index()
    panel.search_edit.setText("remaining")
    panel.refresh_results()
    assert panel.results.topLevelItemCount() == 1 and panel.files is None  # veio do índice, sem ler tudo
    panel.close()


def test_peek_project_reads_name_and_count_without_touching_the_project_date(tmp_path) -> None:
    import os

    from gf_ui_editor import storage
    from gf_ui_editor.project import Project

    source = tmp_path / "source"
    source.mkdir()
    (source / "A.xml").write_bytes(b"<Root_Node />")
    (source / "B.xml").write_bytes(b"<Root_Node />")
    project = Project.create("Meu Projeto", source, None, projects_root=tmp_path / "projects")
    storage.close_all()
    old = 1_600_000_000
    for name in os.listdir(project.root):
        if name.startswith(storage.PROJECT_DB) or name == "project.json":
            os.utime(project.root / name, (old, old))
    assert storage.last_modified(project.root) == old
    assert storage.peek_project(project.root) == ("Meu Projeto", 2)
    assert storage.last_modified(project.root) == old  # a lista da tela inicial não "edita" o projeto
    assert storage.peek_project(tmp_path) == (None, None)


def test_opening_a_project_is_not_an_edit(tmp_path):
    root = tmp_path / "projeto"
    (root / "ui").mkdir(parents=True)
    (root / "ui" / "Bank.xml").write_bytes(b"<x/>")
    storage.project_database(root)
    storage.close_all()
    os.utime(root / storage.PROJECT_DB, (1_000_000, 1_000_000))
    wal = root / f"{storage.PROJECT_DB}-wal"
    wal.write_bytes(b"")  # o que fica quando o banco só é aberto
    assert storage.last_modified(root) == 1_000_000
    wal.write_bytes(b"gravado")
    assert storage.last_modified(root) > 1_000_000
    wal.unlink()
    assert storage.peek_project(root)[1] == 1  # sem referências gravadas, conta a pasta
