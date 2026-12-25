"""Persistência em SQLite: um banco por projeto e um compartilhado entre projetos.

Todo acesso a disco de dados do editor passa por aqui. Cada banco guarda a versão do
esquema em ``PRAGMA user_version`` e sobe de versão aplicando MIGRATIONS em ordem: para
mudar o formato no futuro, acrescenta-se um passo à lista, sem reescrever o resto.

- ``project.db`` (na pasta do projeto): configurações, camadas, modo de posição por
  arquivo, hashes dos arquivos e textos editados.
- ``gf-ui-editor.db`` (na pasta de projetos): o que vale para todos, como as versões
  da UI oficial já vistas.

Projetos antigos em JSON são importados na primeira abertura (ver migrate_project_json);
os arquivos originais ficam com o sufixo ``.migrated``.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Callable, Iterable, Sequence
from contextlib import contextmanager
from pathlib import Path

PROJECT_DB = "project.db"
SHARED_DB = "gf-ui-editor.db"
TEXT_INDEX_DB = "text-index.db"

Migration = str | Callable[[sqlite3.Connection, Path], None]


def _migrate_text_languages(connection: sqlite3.Connection, path: Path) -> None:
    from . import text_data

    language = "pt"
    if connection.execute("SELECT 1 FROM text_edits LIMIT 1").fetchone():
        row = connection.execute("SELECT value FROM settings WHERE key = 'game_dir'").fetchone()
        directory = json.loads(row[0]) if row else None
        texts = [value for (encoded,) in connection.execute("SELECT fields FROM text_edits") for value in json.loads(encoded)]
        language = text_data.legacy_edits_language(path.parent, Path(directory) if directory else None, texts)
    _run_script(connection, """
        ALTER TABLE text_edits RENAME TO text_edits_v1;
        CREATE TABLE text_edits (
            file TEXT NOT NULL,
            record_id TEXT NOT NULL,
            fields TEXT NOT NULL,
            original TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            language TEXT NOT NULL DEFAULT 'pt' CHECK (language IN ('pt', 'en', 'es', 'fr')),
            PRIMARY KEY (file, record_id, language)
        );
    """)
    connection.execute(
        "INSERT INTO text_edits (file, record_id, fields, original, updated_at, language) "
        "SELECT file, record_id, fields, original, updated_at, ? FROM text_edits_v1", (language,)
    )
    connection.execute("DROP TABLE text_edits_v1")


PROJECT_MIGRATIONS: Sequence[Migration] = (
    # 1: tudo o que ficava em project.json, .hash-cache.json e data/text-edits.json.
    """
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE base_hashes (path TEXT PRIMARY KEY, digest TEXT NOT NULL);
    CREATE TABLE file_hashes (
        path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, digest TEXT NOT NULL
    );
    CREATE TABLE root_modes (path TEXT PRIMARY KEY, mode TEXT NOT NULL);
    CREATE TABLE reference_layers (position INTEGER PRIMARY KEY, path TEXT NOT NULL);
    CREATE TABLE text_edits (
        file TEXT NOT NULL,
        record_id TEXT NOT NULL,
        fields TEXT NOT NULL,
        original TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (file, record_id)
    );
    """,
    # 2: o mesmo registro pode ter uma edição por idioma.
    _migrate_text_languages,
)

SHARED_MIGRATIONS: Sequence[str] = (
    # 1: versões (CRC) de cada XML oficial já vistas, antes em .official-ui/versions.json.
    """
    CREATE TABLE official_versions (
        relative TEXT NOT NULL,
        crc TEXT NOT NULL,
        position INTEGER NOT NULL,
        seen_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (relative, crc)
    );
    """,
    # 2: primeira versão do índice de textos, aqui dentro (substituída pela 3).
    """
    CREATE TABLE text_index_files (
        game_dir TEXT NOT NULL, file TEXT NOT NULL, mtime_ns INTEGER NOT NULL, size INTEGER NOT NULL,
        PRIMARY KEY (game_dir, file)
    );
    CREATE VIRTUAL TABLE text_index USING fts5(
        game_dir UNINDEXED, file UNINDEXED, record_id UNINDEXED, fields UNINDEXED, body, tokenize = 'trigram'
    );
    """,
    # 3: o índice (~150 MB) foi para text-index.db: este banco guarda só dados do usuário.
    """
    DROP TABLE text_index;
    DROP TABLE text_index_files;
    """,
)

# Cache que pode ser apagado: o editor o refaz a partir de data/Translate.
INDEX_MIGRATIONS: Sequence[str] = (
    # 1: índice de busca dos textos do jogo. O trigram acha trechos no meio das palavras,
    # como a busca em memória, e responde em poucos ms (MATCH com a frase entre aspas).
    """
    CREATE TABLE indexed_files (
        game_dir TEXT NOT NULL, file TEXT NOT NULL, mtime_ns INTEGER NOT NULL, size INTEGER NOT NULL,
        PRIMARY KEY (game_dir, file)
    );
    CREATE VIRTUAL TABLE texts USING fts5(
        game_dir UNINDEXED, file UNINDEXED, record_id UNINDEXED, body, tokenize = 'trigram', columnsize = 0
    );
    """,
)

_lock = threading.RLock()


class Database:
    """Conexão SQLite com migrações. Segura para a thread de comparação em segundo plano."""

    def __init__(self, path: Path, migrations: Sequence[Migration]):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA synchronous=NORMAL")
        self._migrate(migrations)
        self._compact_if_bloated()

    def _compact_if_bloated(self) -> None:
        """Arquivo bem maior que os dados (tabelas apagadas numa migração): devolve o espaço.

        Com outro processo usando o banco o Windows não deixa encolher o arquivo; tenta de
        novo na próxima abertura.
        """
        try:
            pages = self._connection.execute("PRAGMA page_count").fetchone()[0]
            page_size = self._connection.execute("PRAGMA page_size").fetchone()[0]
            if self.path.stat().st_size > max(pages * page_size * 2, 8 * 1024 * 1024):
                with _lock:
                    self._connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    self._connection.execute("VACUUM")
        except (OSError, sqlite3.Error):
            pass

    def _migrate(self, migrations: Sequence[Migration]) -> None:
        version = self.query("PRAGMA user_version")[0][0]
        for number, migration in enumerate(migrations[version:], version + 1):
            with self.transaction() as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version >= number:
                    continue
                if isinstance(migration, str):
                    _run_script(connection, migration)
                else:
                    migration(connection, self.path)
                connection.execute(f"PRAGMA user_version = {number}")

    @contextmanager
    def transaction(self):
        with _lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield self._connection
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
            self._connection.execute("COMMIT")

    def query(self, sql: str, parameters: Iterable = ()) -> list[tuple]:
        with _lock:
            return self._connection.execute(sql, tuple(parameters)).fetchall()

    def close(self) -> None:
        with _lock:
            self._connection.close()


def _run_script(connection: sqlite3.Connection, script: str) -> None:
    # executescript faria COMMIT da transação aberta; executa comando por comando.
    for statement in script.split(";"):
        if statement.strip():
            connection.execute(statement)


_open: dict[str, Database] = {}


def _database(path: Path, migrations: Sequence[Migration]) -> Database:
    key = str(path.resolve())
    with _lock:
        database = _open.get(key)
        if database is None:
            database = _open[key] = Database(path, migrations)
        return database


def project_database(root: Path) -> Database:
    return _database(root / PROJECT_DB, PROJECT_MIGRATIONS)


def shared_database(projects_root: Path) -> Database:
    return _database(projects_root / SHARED_DB, SHARED_MIGRATIONS)


def text_index_database(projects_root: Path) -> Database:
    return _database(projects_root / TEXT_INDEX_DB, INDEX_MIGRATIONS)


def close(root: Path) -> None:
    """Fecha o banco de um projeto que vai ser apagado (o Windows não apaga arquivo aberto)."""
    with _lock:
        database = _open.pop(str((root / PROJECT_DB).resolve()), None)
        if database is not None:
            database.close()


def close_all() -> None:
    """Fecha as conexões abertas (testes e pastas temporárias no Windows)."""
    with _lock:
        for database in _open.values():
            database.close()
        _open.clear()


def is_project(root: Path) -> bool:
    return (root / PROJECT_DB).is_file() or (root / "project.json").is_file()


def last_modified(root: Path) -> float:
    """Última gravação no projeto (com WAL, a escrita recente fica no arquivo -wal).

    Só abrir o banco já cria um -wal vazio com a hora de agora: ele não conta como edição.
    """
    times = []
    for name in (PROJECT_DB, PROJECT_DB + "-wal", "project.json"):
        try:
            info = (root / name).stat()
            if info.st_size or not name.endswith("-wal"):
                times.append(info.st_mtime)
        except OSError:
            continue
    return max(times, default=0.0)


def _read_only(root: Path) -> sqlite3.Connection | None:
    """Conexão só leitura ao project.db que não cria -wal nem prende o arquivo depois de fechada.

    Abrir pelo caminho normal cria/atualiza o -wal (muda a data do projeto) e fica em cache
    enquanto a janela estiver aberta: outro editor aberto impediria excluir ou renomear o projeto.
    """
    path = root / PROJECT_DB
    if not path.is_file():
        return None
    # Sem -wal o banco está fechado e consolidado: "immutable" evita que o SQLite crie um -wal
    # novo. Com -wal, alguém pode estar escrevendo: só leitura comum.
    wal = path.with_name(path.name + "-wal").exists()
    flags = "mode=ro" if wal else "mode=ro&immutable=1"
    try:
        return sqlite3.connect(f"{path.resolve().as_uri()}?{flags}", uri=True, timeout=1)
    except sqlite3.Error:
        return None


def peek_settings(root: Path) -> dict[str, object] | None:
    """Configurações do projeto (nome, pasta de publicação…) sem abrir o banco para escrita."""
    connection = _read_only(root)
    if connection is None:
        return None
    try:
        rows = connection.execute("SELECT key, value FROM settings").fetchall()
    except sqlite3.Error:
        return None
    finally:
        connection.close()
    settings: dict[str, object] = {}
    for key, value in rows:
        try:
            settings[key] = json.loads(value)
        except ValueError:
            continue
    return settings


def peek_project(root: Path) -> tuple[str | None, int | None]:
    """Nome e número de arquivos do projeto sem abrir o banco para escrita (lista da tela inicial)."""
    connection = _read_only(root)
    if connection is None:
        return None, None
    try:
        row = connection.execute("SELECT value FROM settings WHERE key = 'name'").fetchone()
        count = connection.execute("SELECT count(*) FROM base_hashes").fetchone()[0]
    except sqlite3.Error:
        return None, None
    finally:
        connection.close()
    try:
        name = json.loads(row[0]) if row else None
    except ValueError:
        name = None
    if not count:  # projeto sem as referências gravadas: conta o que está na pasta
        count = sum(len(names) for _folder, _dirs, names in os.walk(root / "ui"))
    return (str(name) if name else None), int(count)


def peek_preview_context(root: Path, relative: str) -> tuple[Path | None, str, dict[int, str]]:
    """Game directory, root mode and edited labels for a read-only preview."""
    from . import text_data

    connection = _read_only(root)
    if connection is None:
        return None, "auto", {}
    try:
        connection.execute("BEGIN")
        directory = connection.execute("SELECT value FROM settings WHERE key = 'game_dir'").fetchone()
        mode = connection.execute("SELECT mode FROM root_modes WHERE path = ?", (relative,)).fetchone()
        directory = json.loads(directory[0]) if directory else None
        game_dir = Path(directory) if directory else None
        language = text_data.current_language(game_dir)
        if connection.execute("PRAGMA user_version").fetchone()[0] >= 2:
            rows = connection.execute(
                "SELECT record_id, fields FROM text_edits WHERE file = 'T_TextIndex.ini' AND language = ?",
                (language,),
            ).fetchall()
        else:
            legacy = connection.execute("SELECT fields FROM text_edits").fetchall()
            texts = [value for (encoded,) in legacy for value in json.loads(encoded)]
            rows = connection.execute("SELECT record_id, fields FROM text_edits WHERE file = 'T_TextIndex.ini'").fetchall()
            if language != text_data.legacy_edits_language(root, game_dir, texts):
                rows = []
    finally:
        connection.close()
    overrides = {}
    for record_id, encoded in rows:
        fields = json.loads(encoded)
        if record_id.isdigit() and fields:
            overrides[int(record_id)] = fields[0]
    return game_dir, mode[0] if mode else "auto", overrides


# ---- projeto ------------------------------------------------------------------
class ProjectStore:
    def __init__(self, root: Path):
        self.db = project_database(root)

    def settings(self) -> dict[str, object]:
        return {key: json.loads(value) for key, value in self.db.query("SELECT key, value FROM settings")}

    def save_settings(self, values: dict[str, object], root_modes: dict[str, str], layers: list[str]) -> None:
        with self.db.transaction() as connection:
            connection.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(key, json.dumps(value, ensure_ascii=False)) for key, value in values.items()],
            )
            connection.execute("DELETE FROM root_modes")
            connection.executemany("INSERT INTO root_modes (path, mode) VALUES (?, ?)", root_modes.items())
            connection.execute("DELETE FROM reference_layers")
            connection.executemany(
                "INSERT INTO reference_layers (position, path) VALUES (?, ?)", list(enumerate(layers))
            )

    def save_settings_values(self, values: dict[str, object]) -> None:
        """Grava só estas chaves (as outras configurações ficam como estão)."""
        with self.db.transaction() as connection:
            connection.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(key, json.dumps(value, ensure_ascii=False)) for key, value in values.items()],
            )

    def root_modes(self) -> dict[str, str]:
        return dict(self.db.query("SELECT path, mode FROM root_modes"))

    def reference_layers(self) -> list[str]:
        return [path for (path,) in self.db.query("SELECT path FROM reference_layers ORDER BY position")]

    def base_hashes(self) -> dict[str, str]:
        return dict(self.db.query("SELECT path, digest FROM base_hashes"))

    def save_base_hashes(self, hashes: dict[str, str]) -> None:
        with self.db.transaction() as connection:
            connection.execute("DELETE FROM base_hashes")
            connection.executemany("INSERT INTO base_hashes (path, digest) VALUES (?, ?)", hashes.items())

    def file_hashes(self) -> dict[str, tuple[int, int, str]]:
        return {
            path: (size, mtime_ns, digest)
            for path, size, mtime_ns, digest in self.db.query("SELECT path, size, mtime_ns, digest FROM file_hashes")
        }

    def save_file_hashes(self, changed: dict[str, tuple[int, int, str]], removed: Iterable[str] = ()) -> None:
        """Grava só as linhas que mudaram (antes o JSON inteiro era reescrito)."""
        with self.db.transaction() as connection:
            connection.executemany(
                "INSERT INTO file_hashes (path, size, mtime_ns, digest) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(path) DO UPDATE SET size = excluded.size, mtime_ns = excluded.mtime_ns, digest = excluded.digest",
                [(path, *value) for path, value in changed.items()],
            )
            connection.executemany("DELETE FROM file_hashes WHERE path = ?", [(path,) for path in removed])

    def text_edit_counts(self) -> dict[str, int]:
        return dict(self.db.query("SELECT language, COUNT(*) FROM text_edits GROUP BY language"))

    def text_edits(self, language: str = "pt") -> dict[str, dict[str, tuple[list[str], list[str]]]]:
        edits: dict[str, dict[str, tuple[list[str], list[str]]]] = {}
        for file, record_id, fields, original in self.db.query(
            "SELECT file, record_id, fields, original FROM text_edits WHERE language = ? ORDER BY file, record_id",
            (language,),
        ):
            edits.setdefault(file, {})[record_id] = (json.loads(fields), json.loads(original))
        return edits

    def replace_text_edits(
        self, edits: dict[str, dict[str, tuple[list[str], list[str]]]], language: str = "pt",
    ) -> None:
        self.replace_text_edits_by_language({language: edits})

    def replace_text_edits_by_language(
        self, groups: dict[str, dict[str, dict[str, tuple[list[str], list[str]]]]],
    ) -> None:
        with self.db.transaction() as connection:
            placeholders = ", ".join("?" for _ in groups)
            existing = {
                (file, record_id, language): (fields, original)
                for file, record_id, language, fields, original in connection.execute(
                    f"SELECT file, record_id, language, fields, original FROM text_edits WHERE language IN ({placeholders})",
                    tuple(groups),
                )
            }
            wanted = {
                (file, record_id, language): (json.dumps(fields, ensure_ascii=False), json.dumps(original, ensure_ascii=False))
                for language, edits in groups.items() for file, records in edits.items()
                for record_id, (fields, original) in records.items()
            }
            connection.executemany(
                "DELETE FROM text_edits WHERE file = ? AND record_id = ? AND language = ?",
                [key for key in existing if key not in wanted],
            )
            # Só as edições novas ou alteradas ganham uma nova data em updated_at.
            connection.executemany(
                "INSERT INTO text_edits (file, record_id, language, fields, original) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(file, record_id, language) DO UPDATE SET fields = excluded.fields, original = excluded.original, "
                "updated_at = datetime('now')",
                [(*key, *value) for key, value in wanted.items() if existing.get(key) != value],
            )


def migrate_project_json(root: Path) -> bool:
    """Importa project.json, .hash-cache.json e data/text-edits.json para project.db.

    Os JSON ficam com o sufixo .migrated (nada é apagado). Devolve True se importou.
    """
    manifest = root / "project.json"
    if (root / PROJECT_DB).is_file() or not manifest.is_file():
        return False
    data = json.loads(manifest.read_text(encoding="utf-8"))
    store = ProjectStore(root)
    store.save_settings(
        {
            "name": data.get("name", root.name),
            "game_dir": data.get("game_dir"),
            "include_assets": bool(data.get("include_assets", False)),
            "publish_folder": str(data.get("publish_folder", "")),
        },
        {str(key): str(value) for key, value in data.get("root_modes", {}).items()},
        [str(name) for name in data.get("reference_layers", [])],
    )
    store.save_base_hashes({str(key): str(value) for key, value in data.get("base_hashes", {}).items()})
    hash_cache = root / ".hash-cache.json"
    if hash_cache.is_file():
        try:
            cached = json.loads(hash_cache.read_text(encoding="utf-8"))
            store.save_file_hashes({key: (int(size), int(mtime), str(digest)) for key, (size, mtime, digest) in cached.items()})
        except (ValueError, TypeError):
            pass  # cache: se estiver estragado, os hashes são recalculados
    edits_file = root / "data" / "text-edits.json"
    if edits_file.is_file():
        from . import text_data

        edits = json.loads(edits_file.read_text(encoding="utf-8"))
        directory = data.get("game_dir")
        store.replace_text_edits({
            name: {record_id: (list(entry["fields"]), list(entry.get("original", []))) for record_id, entry in records.items()}
            for name, records in edits.items()
        }, text_data.legacy_edits_language(
            root, Path(directory) if directory else None,
            [value for records in edits.values() for entry in records.values() for value in entry.get("fields", [])],
        ))
    for path in (manifest, hash_cache, edits_file):
        if path.is_file():
            path.replace(path.with_name(path.name + ".migrated"))
    return True


# ---- compartilhado --------------------------------------------------------------
class SharedStore:
    def __init__(self, projects_root: Path):
        self.db = shared_database(projects_root)

    def official_versions(self) -> dict[str, list[str]]:
        versions: dict[str, list[str]] = {}
        for relative, crc in self.db.query("SELECT relative, crc FROM official_versions ORDER BY relative, position"):
            versions.setdefault(relative, []).append(crc)
        return versions

    def add_official_version(self, relative: str, crc: str) -> None:
        with self.db.transaction() as connection:
            position = connection.execute(
                "SELECT COALESCE(MAX(position) + 1, 0) FROM official_versions WHERE relative = ?", (relative,)
            ).fetchone()[0]
            connection.execute(
                "INSERT OR IGNORE INTO official_versions (relative, crc, position) VALUES (?, ?, ?)",
                (relative, crc, position),
            )

    def import_official_versions(self, versions: dict[str, list[str]]) -> None:
        with self.db.transaction() as connection:
            for relative, crcs in versions.items():
                connection.executemany(
                    "INSERT OR IGNORE INTO official_versions (relative, crc, position) VALUES (?, ?, ?)",
                    [(relative.lower(), crc, position) for position, crc in enumerate(crcs)],
                )


# ---- índice de textos (cache) -----------------------------------------------------
class TextIndexStore:
    """Índice FTS5 dos textos do jogo; campos de um registro = body separado por " | "
    (o jogo não aceita "|" dentro do texto, então a separação é exata)."""

    def __init__(self, projects_root: Path):
        self.db = text_index_database(projects_root)

    def indexed_files(self, game_dir: Path) -> dict[str, tuple[int, int]]:
        """Arquivos já indexados deste jogo: nome -> (mtime_ns, tamanho)."""
        return {
            file: (mtime_ns, size)
            for file, mtime_ns, size in self.db.query(
                "SELECT file, mtime_ns, size FROM indexed_files WHERE game_dir = ?", (str(game_dir),)
            )
        }

    def replace_file(
        self, game_dir: Path, file: str, signature: tuple[int, int] | None, rows: Iterable[tuple[str, list[str]]]
    ) -> None:
        """Troca os registros indexados de um arquivo (signature None = arquivo sumiu)."""
        key = str(game_dir)
        with self.db.transaction() as connection:
            connection.execute("DELETE FROM texts WHERE game_dir = ? AND file = ?", (key, file))
            connection.execute("DELETE FROM indexed_files WHERE game_dir = ? AND file = ?", (key, file))
            if signature is None:
                return
            connection.executemany(
                "INSERT INTO texts (game_dir, file, record_id, body) VALUES (?, ?, ?, ?)",
                [(key, file, record_id, " | ".join(fields)) for record_id, fields in rows],
            )
            connection.execute(
                "INSERT INTO indexed_files (game_dir, file, mtime_ns, size) VALUES (?, ?, ?, ?)",
                (key, file, *signature),
            )

    def search(self, game_dir: Path, needle: str, limit: int) -> tuple[list[tuple[str, str, list[str]]], int]:
        """Registros cujo texto contém `needle` (sem diferenciar maiúsculas): (até `limit`
        resultados, total). Precisa de 3+ letras, o mínimo que o trigram indexa."""
        phrase = '"' + needle.replace('"', '""') + '"'  # frase literal: sem operadores do FTS5
        where = "texts MATCH ? AND game_dir = ?"
        total = self.db.query(f"SELECT count(*) FROM texts WHERE {where}", (phrase, str(game_dir)))[0][0]
        rows = self.db.query(
            f"SELECT file, record_id, body FROM texts WHERE {where} ORDER BY file, rowid LIMIT ?",
            (phrase, str(game_dir), limit),
        )
        return [(file, record_id, body.split(" | ")) for file, record_id, body in rows], total

