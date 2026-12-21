"""Ponte: controle do editor por agentes de código (MCP).

Liga/desliga o canal local (``agent_control.ControlServer``) pela preferência
``agent_control`` (padrão: desligado) e responde aos pedidos do processo MCP
(``gf_ui_editor.mcp``) chamando a MESMA sessão de textos da tela (``TextsApi._texts()``),
sob o mesmo lock (``_lock_texts``). Edições do agente entram em ``TextsSession.edits`` e a
tela recebe ``text_edits_changed`` como numa edição feita à mão.

Envio para o jogo (F5), exportação e edição de XML não são expostos (vault/mcp.md).
"""

from __future__ import annotations

from pathlib import Path
import sys
import threading
from typing import Any

from .. import __version__, agent_control, game_db, texts_session, ui_inspect
from ..agent_control import ControlError

SERVER_NAME = "stz-gf-ui-editor"
NO_PROJECT = "Nenhum projeto aberto no editor: abra o projeto no STZ GF UI Editor e tente de novo."
NO_GAME = "O projeto aberto não tem a pasta do jogo configurada."


def mcp_command() -> tuple[str, list[str]]:
    """Como o agente inicia o processo MCP: o próprio .exe com --mcp, ou o Python do código-fonte."""
    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return str(executable), ["--mcp"]
    if executable.name.lower() == "pythonw.exe" and executable.with_name("python.exe").is_file():
        executable = executable.with_name("python.exe")  # o MCP fala por stdin/stdout
    return str(executable), ["-m", "gf_ui_editor.mcp"]


def _quote(value: str) -> str:
    return f'"{value}"' if any(char in value for char in ' "\t') else value


def mcp_config() -> dict:
    """Trechos prontos para colar na configuração do Claude Code, do Codex ou em JSON."""
    import json

    command, args = mcp_command()
    toml_args = ", ".join(json.dumps(arg) for arg in args)
    return {
        "command": command,
        "args": args,
        "json": json.dumps({"mcpServers": {SERVER_NAME: {"command": command, "args": args}}}, indent=2),
        "claude": " ".join(["claude", "mcp", "add", "--scope", "user", SERVER_NAME, "--", _quote(command), *map(_quote, args)]),
        "codex": f"[mcp_servers.{SERVER_NAME}]\ncommand = {json.dumps(command)}\nargs = [{toml_args}]\n",
    }


class AgentApi:
    """Métodos públicos viram window.pywebview.api.<nome>. Só tipos JSON."""

    # ---- liga e desliga -------------------------------------------------------------------
    def _agent_state(self) -> tuple[threading.Lock, Any]:
        if not hasattr(self, "_agent_lock"):
            self._agent_lock = threading.Lock()
            self._agent_server: agent_control.ControlServer | None = None
            self._agent_error: str | None = None
        return self._agent_lock, self._agent_server

    def _agent_start_if_enabled(self) -> None:
        if self._prefs.get("agent_control"):
            self._agent_switch(True)

    def _agent_switch(self, enabled: bool) -> None:
        lock, _server = self._agent_state()
        with lock:
            if enabled and self._agent_server is None:
                try:
                    self._agent_server = agent_control.ControlServer(self._agent_handle, __version__)
                    self._agent_error = None
                except OSError as exc:
                    self._agent_error = str(exc)
            elif not enabled and self._agent_server is not None:
                self._agent_server.close()
                self._agent_server = None

    def _agent_stop(self) -> None:
        """Ao fechar a janela: o arquivo de descoberta some e o canal fecha."""
        self._agent_switch(False)

    def agent_control_state(self) -> dict:
        _lock, server = self._agent_state()
        return {
            "enabled": bool(self._prefs.get("agent_control")),
            "running": server is not None,
            "error": self._agent_error,
            "config": mcp_config(),
        }

    def agent_control_set(self, enabled: bool) -> dict:
        if type(enabled) is not bool:
            raise ValueError("agent_control: esperado verdadeiro/falso")
        self._prefs.set("agent_control", enabled)
        self._agent_switch(enabled)
        return self.agent_control_state()

    # ---- pedidos do processo MCP (thread do canal) ---------------------------------------------
    def _agent_handle(self, method: str, params: dict) -> Any:
        handler = _METHODS.get(method)
        if handler is None:
            raise ControlError(f"Ferramenta desconhecida: {method}.", "unknown_method")
        try:
            return handler(self, **params)
        except TypeError as exc:  # parâmetro que a ferramenta não tem
            raise ControlError(f"Parâmetros inválidos para {method}: {exc}", "bad_request") from exc

    def _agent_project(self):
        project = getattr(self, "_project", None)
        if project is None:
            raise ControlError(NO_PROJECT, "no_project")
        return project

    def _agent_texts(self) -> texts_session.TextsSession:
        """A sessão da tela, já no projeto aberto (chamar com _lock_texts)."""
        self._agent_project()
        session = self._texts()
        if session.game_dir is None:
            raise ControlError(NO_GAME, "no_game")
        return session

    def _agent_status(self) -> dict:
        project = getattr(self, "_project", None)
        open_path = getattr(self, "_open_path", None)
        return {
            "version": __version__,
            "project": None if project is None else {
                "name": project.name,
                "root": str(project.root),
                "game_dir": str(project.game_dir) if project.game_dir is not None else None,
                "ui_dir": str(project.ui_dir),
            },
            "open_xml": str(open_path) if open_path is not None else None,
            "unsaved_xml": bool(getattr(self, "_unsaved", False)),
        }

    # ---- textos ------------------------------------------------------------------------------
    def _agent_texts_search(self, query: str = "", edited_only: bool = False) -> dict:
        with self._lock_texts():
            self._agent_texts()
            return self.texts_search(str(query), bool(edited_only))

    def _agent_texts_get(self, file: str, id: str) -> dict:
        with self._lock_texts():
            session = self._agent_texts()
            opened = session.open_record(str(file), str(id))
            if opened is None:
                raise ControlError(f"{file} · ID {id} não existe no jogo.", "missing_record")
            edit = session.edits.get(opened.text_file.name, {}).get(opened.record.record_id)
            return {
                "file": opened.text_file.name,
                "id": opened.record.record_id,
                "fields": _plain(opened.fields),
                "game_fields": _plain(opened.record.fields),
                "original": _plain(opened.original) if opened.original is not None else None,
                "edited": edit is not None,
                "updated_by_game": session.updated_by_game(opened.text_file.name, opened.record),
                "encoding": opened.text_file.encoding,
            }

    def _agent_texts_list(self, file: str, offset: int = 0, limit: int = 100) -> dict:
        limit = max(1, min(int(limit), texts_session.RESULT_LIMIT))
        with self._lock_texts():
            page = self._agent_texts().records_page(str(file), int(offset), limit)
        if page is None:
            raise ControlError(f"{file} não existe em data/Translate.", "missing_file")
        rows, total = page
        return {
            "file": str(file),
            "total": total,
            "offset": int(offset),
            "rows": [{"id": row.record_id, "fields": _plain(row.fields), "state": row.state} for row in rows],
        }

    def _agent_texts_set_many(self, items: list, dry_run: bool = False) -> dict:
        if not isinstance(items, list):
            raise ControlError("items: esperada uma lista.", "bad_request")
        with self._lock_texts():
            session = self._agent_texts()
            plan = session.plan_changes(items)
            written = False
            files: list[str] = []
            if not dry_run and not plan.errors and plan.changes:
                files = session.apply_changes(plan)
                written = True
        if written:
            self._texts_changed(files)
        return {
            "dry_run": bool(dry_run),
            "saved": written,
            "changed": len(plan.changes),
            "unchanged": plan.unchanged,
            "errors": [
                {"file": error.name, "id": error.record_id, "error": error.error, "detail": error.detail}
                for error in plan.errors
            ],
            "diff": [
                {
                    "file": change.opened.text_file.name,
                    "id": change.opened.record.record_id,
                    "columns": change.changed_columns,
                    "before": _plain(change.before),
                    "after": _plain(change.after),
                }
                for change in plan.changes
            ],
        }

    def _agent_texts_set(self, file: str, id: str, fields: list | None = None, columns: dict | None = None,
                         dry_run: bool = False) -> dict:
        item: dict = {"file": file, "id": id}
        if fields is not None:
            item["fields"] = fields
        if columns is not None:
            item["columns"] = columns
        return self._agent_texts_set_many([item], dry_run)

    def _agent_texts_restore(self, file: str, id: str) -> dict:
        with self._lock_texts():
            self._agent_texts()
        return self.texts_restore(str(file), str(id))

    def _agent_texts_list_edits(self, file: str | None = None) -> dict:
        with self._lock_texts():
            session = self._agent_texts()
            edits = [
                {"file": name, "id": record_id, "fields": _plain(edit.fields), "original": _plain(edit.original)}
                for name, records in sorted(session.edits.items())
                if file is None or name == file
                for record_id, edit in records.items()
            ]
        return {"total": len(edits), "edits": edits}

    def _agent_texts_update_report(self) -> dict:
        self._agent_texts()
        report = self.text_updates_check()
        return report if report is not None else {"update": None, "reverted": [], "official_changed": [], "missing": []}

    # ---- dados do jogo e UI (só leitura) ---------------------------------------------------------
    def _agent_gamedata_query(self, table: str, id: str | None = None, filter: dict | None = None,
                              columns: list | None = None, offset: int = 0, limit: int = 50,
                              skip_empty: bool = True) -> dict:
        project = self._agent_project()
        if project.game_dir is None:
            raise ControlError(NO_GAME, "no_game")
        try:
            return game_db.query(project.game_dir, table, id, filter, columns, offset, limit, skip_empty)
        except (ValueError, FileNotFoundError) as exc:
            raise ControlError(str(exc), "bad_request") from exc

    def _agent_ui_list_xmls(self) -> dict:
        files = ui_inspect.xml_files(self._agent_project())
        return {"total": len(files), "files": files}

    def _agent_ui_list_elements(self, xml: str) -> dict:
        try:
            return {"xml": xml, "elements": ui_inspect.elements(self._agent_project(), xml)}
        except (ValueError, FileNotFoundError) as exc:
            raise ControlError(str(exc), "bad_request") from exc

    def _agent_ui_get_element(self, xml: str, window_id: str | None = None, index: int | None = None) -> dict:
        try:
            return ui_inspect.element(self._agent_project(), xml, window_id, index)
        except (ValueError, FileNotFoundError) as exc:
            raise ControlError(str(exc), "bad_request") from exc


def _plain(values: list[str]) -> list[str]:
    return [value.replace("\r\n", "\n") for value in values]


# Pedido do MCP -> método. Só o que está aqui é chamável pelo canal.
_METHODS = {
    "editor_status": AgentApi._agent_status,
    "texts_search": AgentApi._agent_texts_search,
    "texts_get": AgentApi._agent_texts_get,
    "texts_list": AgentApi._agent_texts_list,
    "texts_set": AgentApi._agent_texts_set,
    "texts_set_many": AgentApi._agent_texts_set_many,
    "texts_restore": AgentApi._agent_texts_restore,
    "texts_list_edits": AgentApi._agent_texts_list_edits,
    "texts_update_report": AgentApi._agent_texts_update_report,
    "gamedata_query": AgentApi._agent_gamedata_query,
    "ui_list_xmls": AgentApi._agent_ui_list_xmls,
    "ui_list_elements": AgentApi._agent_ui_list_elements,
    "ui_get_element": AgentApi._agent_ui_get_element,
}

__all__ = ["AgentApi", "mcp_command", "mcp_config"]
