"""Tabelas de dados do jogo em data/db (C_Monster.ini, C_Enchant.ini, C_Item.ini), só leitura.

Formato: a primeira linha é ``|V.<versão>|<colunas>|`` e cada registro é ``ID|campo|…|``,
como os textos de data/Translate, mas em Big5. Colunas contadas a partir de 1, com o ID na
coluna 1 (diferente da tela de Textos, onde a "Coluna 1" é o primeiro campo depois do ID).

Só ganha nome a coluna confirmada no jogo; as outras ficam ``col_N``. Os nomes valem só
para a versão do arquivo em que foram conferidos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re

from .text_data import parse_records

DB_DIR = Path("data") / "db"
ENCODING = "cp950"  # Big5 do Windows; byte sem caractere vira "�" (só leitura)
TABLES = ("C_Monster.ini", "C_Enchant.ini", "C_Item.ini")
MAX_LIMIT = 500

# (tabela, versão) -> {coluna: nome}. Conferidos em jogo; não inventar.
KNOWN_COLUMNS: dict[tuple[str, str], dict[int, str]] = {
    ("C_Monster.ini", "12"): {1: "id", 4: "level", 9: "hp_max", 10: "mp_max"},
}
_HEADER = re.compile(r"^\|V\.([^|]*)\|(\d+)\|")
_OPERATORS = (">=", "<=", "!=", ">", "<", "~", "=")


@dataclass
class GameTable:
    name: str
    version: str
    columns: int
    rows: list[list[str]]  # cada linha com o ID na posição 0
    by_id: dict[str, list[str]] = field(default_factory=dict)

    def names(self) -> dict[int, str]:
        known = dict(KNOWN_COLUMNS.get((self.name, self.version), {}))
        known.setdefault(1, "id")
        return known

    def key(self, column: int) -> str:
        return self.names().get(column, f"col_{column}")


_cache: dict[str, tuple[tuple[int, int], GameTable]] = {}


def table_name(name: str) -> str:
    """Aceita "C_Monster.ini", "C_Monster" ou "monster" (sem diferenciar maiúsculas)."""
    wanted = name.strip().lower().removesuffix(".ini")
    for table in TABLES:
        stem = table.lower().removesuffix(".ini")
        if wanted in (stem, stem.removeprefix("c_")):
            return table
    raise ValueError(f"Tabela desconhecida: {name}. Disponíveis: {', '.join(TABLES)}.")


def load_table(game_dir: Path, name: str) -> GameTable:
    name = table_name(name)
    path = game_dir / DB_DIR / name
    try:
        stat = os.stat(path)
    except OSError as exc:
        raise FileNotFoundError(f"{name} não encontrado em {game_dir / DB_DIR}.") from exc
    signature = (stat.st_mtime_ns, stat.st_size)
    cached = _cache.get(str(path))
    if cached is not None and cached[0] == signature:
        return cached[1]
    text = path.read_bytes().decode(ENCODING, "replace")
    header = _HEADER.match(text)
    version, columns = (header.group(1), int(header.group(2))) if header else ("", 0)
    rows = []
    for record in parse_records(text):
        values = [record.record_id, *record.fields]
        if len(values) < columns:
            values += [""] * (columns - len(values))
        rows.append(values)
    table = GameTable(name, version, columns, rows)
    for row in rows:
        table.by_id.setdefault(row[0], row)
    _cache[str(path)] = (signature, table)
    return table


def _column(table: GameTable, key: str) -> int:
    key = str(key).strip()
    for number, name in table.names().items():
        if key == name:
            return number
    match = re.fullmatch(r"(?:col_)?(\d+)", key)
    if match and int(match.group(1)) >= 1:
        return int(match.group(1))
    raise ValueError(f"Coluna desconhecida: {key}. Use col_N (N a partir de 1) ou {', '.join(table.names().values())}.")


def _number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def _matches(value: str, condition: object) -> bool:
    text = str(condition)
    operator = next((op for op in _OPERATORS if text.startswith(op)), "")
    wanted = text[len(operator):].strip() if operator else text
    if operator == "~":
        return wanted.lower() in value.lower()
    if operator in ("", "="):
        return value == wanted
    if operator == "!=":
        return value != wanted
    left, right = _number(value), _number(wanted)
    if left is None or right is None:
        return False
    return {">": left > right, "<": left < right, ">=": left >= right, "<=": left <= right}[operator]


def query(
    game_dir: Path,
    name: str,
    record_id: str | None = None,
    filters: dict | None = None,
    columns: list[str] | None = None,
    offset: int = 0,
    limit: int = 50,
    skip_empty: bool = True,
) -> dict:
    """Registros por ID ou filtro (``{"level": ">=100", "col_2": "~M026"}``), só tipos JSON.

    Condições: valor exato, ou com operador na frente: ``>``, ``>=``, ``<``, ``<=`` (números),
    ``!=``, ``~`` (contém, sem diferenciar maiúsculas). Todas precisam valer.
    """
    table = load_table(game_dir, name)
    if record_id is not None:
        row = table.by_id.get(str(record_id).strip())
        found = [row] if row is not None else []
    else:
        conditions = [(_column(table, key) - 1, value) for key, value in (filters or {}).items()]
        found = [
            row for row in table.rows
            if all(index < len(row) and _matches(row[index], value) for index, value in conditions)
        ]
    chosen = [_column(table, key) for key in columns] if columns else None
    limit = max(1, min(int(limit), MAX_LIMIT))
    offset = max(0, int(offset))
    page = found[offset:offset + limit]

    def shape(row: list[str]) -> dict:
        numbers = chosen or range(1, len(row) + 1)
        return {
            table.key(number): row[number - 1] if number - 1 < len(row) else ""
            for number in numbers
            if chosen or number == 1 or not skip_empty or row[number - 1] != ""
        }

    names = table.names()
    return {
        "table": table.name,
        "version": table.version,
        "columns": table.columns,
        "column_names": {name: f"col_{number}" for number, name in sorted(names.items())},
        "total": len(found),
        "offset": offset,
        "rows": [shape(row) for row in page],
    }


__all__ = ["KNOWN_COLUMNS", "TABLES", "GameTable", "load_table", "query", "table_name"]
