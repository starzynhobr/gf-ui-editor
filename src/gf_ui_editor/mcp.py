"""Servidor MCP (stdio) do STZ GF UI Editor para agentes de código (Claude Code, Codex…).

O agente inicia este processo (``python -m gf_ui_editor.mcp`` ou ``GF-UI-Editor.exe --mcp``)
e conversa por stdin/stdout em JSON-RPC 2.0, uma mensagem por linha (transporte stdio do
MCP). Cada ferramenta é repassada ao editor aberto pelo canal local de
``agent_control``: as edições entram na sessão da tela, nunca direto no project.db.

Sem dependência nova (o app é empacotado com PyInstaller): só o mínimo do protocolo
(initialize, ping, tools/list, tools/call). Nada além do JSON-RPC sai no stdout.
"""

from __future__ import annotations

import io
import json
import os
import sys
from typing import Any, BinaryIO

from . import __version__, agent_control

SERVER_NAME = "stz-gf-ui-editor"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = (
    "Ferramentas do STZ GF UI Editor (editor de UI do Grand Fantasia). Trabalham no projeto "
    "aberto no editor: o editor precisa estar aberto (interface nova) com Configurações → Editor → "
    "Controle por agentes de código ligado. Edições de texto aparecem na tela e só vão para o jogo "
    "quando o usuário usar F5 no editor (não há ferramenta de envio). Para mudar muitos registros, "
    "use texts_set_many com dry_run=true primeiro, mostre o diff ao usuário e depois grave. "
    "Colunas dos textos contam como no editor: fields[0] é a 'Coluna 1' (o ID não conta). "
    "Nas tabelas de gamedata_query o ID é a coluna 1."
)

_TEXT_ID = {
    "file": {"type": "string", "description": "Arquivo de data/Translate, ex.: T_Enchant.ini"},
    "id": {"type": "string", "description": "ID do registro (primeira coluna do arquivo)"},
}
_FIELDS = {
    "type": "array", "items": {"type": "string"},
    "description": "Todas as colunas do registro, na ordem (fields[0] = 'Coluna 1' do editor). "
    "Mesmo número de colunas do registro; sem '|'; quebra de linha como \\n.",
}
_COLUMNS = {
    "type": "object", "additionalProperties": {"type": "string"},
    "description": "Só as colunas que mudam: {\"2\": \"texto\"} (numeração do editor, 'Coluna 1' = fields[0]).",
}


def _tool(name: str, description: str, properties: dict, required: tuple[str, ...] = (), *, read_only: bool = True) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False},
        "annotations": {"readOnlyHint": read_only, "destructiveHint": False, "openWorldHint": False},
    }


TOOLS = [
    _tool("editor_status", "Editor aberto? Versão, projeto aberto (nome, pastas) e XML aberto.", {}),
    _tool(
        "texts_search",
        "Busca nos textos do jogo (data/Translate) com o estado de cada resultado: edited (edição do "
        "projeto), updated (o jogo mudou depois da edição), changed (jogo difere do original). Sem "
        "query ou com edited_only, lista o que o projeto já mudou. Até 500 resultados.",
        {"query": {"type": "string"}, "edited_only": {"type": "boolean", "default": False}},
    ),
    _tool(
        "texts_get",
        "Um registro: campos atuais (com a edição do projeto), os do jogo, o original e se está editado.",
        _TEXT_ID, ("file", "id"),
    ),
    _tool(
        "texts_list",
        "Registros de um arquivo de texto em ordem, paginados (limit até 500), com o texto atual e o estado.",
        {"file": _TEXT_ID["file"], "offset": {"type": "integer", "default": 0}, "limit": {"type": "integer", "default": 100}},
        ("file",),
    ),
    _tool(
        "texts_set",
        "Edita um registro (fields com todas as colunas OU columns com só as que mudam). Valida como o "
        "editor (sem '|', página de código do jogo, mesmo número de colunas). dry_run devolve o diff sem gravar.",
        {**_TEXT_ID, "fields": _FIELDS, "columns": _COLUMNS, "dry_run": {"type": "boolean", "default": False}},
        ("file", "id"), read_only=False,
    ),
    _tool(
        "texts_set_many",
        "Edita vários registros de uma vez, tudo ou nada: com qualquer erro, nada é gravado. Cada item: "
        "{file, id, fields} ou {file, id, columns}. dry_run=true devolve o diff (before/after e colunas "
        "que mudam) sem gravar. Grava o projeto uma vez só e a tela do editor atualiza.",
        {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {**_TEXT_ID, "fields": _FIELDS, "columns": _COLUMNS},
                    "required": ["file", "id"],
                },
            },
            "dry_run": {"type": "boolean", "default": False},
        },
        ("items",), read_only=False,
    ),
    _tool(
        "texts_restore",
        "Volta um registro ao texto original (a edição fica guardada para o próximo F5 regravar o original no jogo).",
        _TEXT_ID, ("file", "id"), read_only=False,
    ),
    _tool(
        "texts_list_edits",
        "Todas as edições de texto guardadas no projeto (campos e original), opcionalmente de um arquivo.",
        {"file": {"type": "string"}},
    ),
    _tool(
        "texts_update_report",
        "Aviso de atualização dos textos do jogo: IDs novos, textos oficiais alterados e edições do "
        "projeto desfeitas pelo launcher (reverted) ou que mudaram por baixo (official_changed).",
        {},
    ),
    _tool(
        "gamedata_query",
        "Lê as tabelas de data/db do jogo (C_Monster.ini, C_Enchant.ini, C_Item.ini), só leitura. "
        "ID = coluna 1. Colunas com nome só onde confirmado (C_Monster v12: level=col_4, hp_max=col_9, "
        "mp_max=col_10); as outras são col_N. filter: {\"level\": \">=100\", \"col_2\": \"~M026\"} "
        "(operadores >, >=, <, <=, !=, ~ contém; sem operador = igual).",
        {
            "table": {"type": "string", "description": "C_Monster.ini, C_Enchant.ini ou C_Item.ini (ou monster/enchant/item)"},
            "id": {"type": "string"},
            "filter": {"type": "object", "additionalProperties": {"type": "string"}},
            "columns": {"type": "array", "items": {"type": "string"}, "description": "Só estas colunas (col_N ou nome)"},
            "offset": {"type": "integer", "default": 0},
            "limit": {"type": "integer", "default": 50},
            "skip_empty": {"type": "boolean", "default": True, "description": "Omite colunas vazias"},
        },
        ("table",),
    ),
    _tool("ui_list_xmls", "XMLs da UI do projeto aberto (caminho relativo) e se diferem do oficial.", {}),
    _tool(
        "ui_list_elements",
        "Elementos de um XML do projeto (como salvo no disco): índice, WindowID, pai, tipo, posição, tamanho e texto.",
        {"xml": {"type": "string", "description": "Caminho relativo à pasta da UI, ex.: Bank.xml"}},
        ("xml",),
    ),
    _tool(
        "ui_get_element",
        "Todas as propriedades de um elemento de um XML do projeto (pelo window_id ou pelo index).",
        {"xml": {"type": "string"}, "window_id": {"type": "string"}, "index": {"type": "integer"}},
        ("xml",),
    ),
]
_TOOL_NAMES = {tool["name"] for tool in TOOLS}


class StdioServer:
    """JSON-RPC 2.0 por linhas. ``forward(method, params)`` chama o editor (trocável nos testes)."""

    def __init__(self, reader: BinaryIO, writer: BinaryIO, forward=None) -> None:
        self._reader = reader
        self._writer = writer
        self._forward = forward or agent_control.call

    def serve(self) -> None:
        for line in self._reader:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                self._send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
                continue
            for item in message if isinstance(message, list) else [message]:
                reply = self.handle(item)
                if reply is not None:
                    self._send(reply)

    def _send(self, message: dict) -> None:
        self._writer.write(json.dumps(message).encode("utf-8") + b"\n")
        self._writer.flush()

    def handle(self, message: Any) -> dict | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            if isinstance(message, dict) and "method" not in message:
                return None  # resposta do cliente a algo que não pedimos
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
        method = message["method"]
        if "id" not in message:
            return None  # notificação (notifications/initialized, cancelled…)
        request_id = message["id"]
        params = message.get("params") or {}
        try:
            result = self._dispatch(method, params)
        except _RpcError as exc:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": exc.code, "message": str(exc)}}
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _dispatch(self, method: str, params: dict) -> dict:
        if method == "initialize":
            asked = params.get("protocolVersion")
            return {
                "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "title": "STZ GF UI Editor", "version": __version__},
                "instructions": INSTRUCTIONS,
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            name = params.get("name")
            if name not in _TOOL_NAMES:
                raise _RpcError(-32602, f"Ferramenta desconhecida: {name}")
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                raise _RpcError(-32602, "arguments precisa ser um objeto")
            return self._call_tool(name, arguments)
        raise _RpcError(-32601, f"Método não suportado: {method}")

    def _call_tool(self, name: str, arguments: dict) -> dict:
        try:
            result = self._forward(name, arguments)
        except agent_control.ControlError as exc:
            return {"content": [{"type": "text", "text": f"[{exc.code}] {exc}"}], "isError": True}
        except Exception as exc:  # noqa: BLE001 - o agente lê o erro em vez de o servidor cair
            return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True}
        text = json.dumps(result, ensure_ascii=False)
        # Texto do jogo com byte fora da página de código vira caractere substituto (surrogate):
        # sai escapado para o UTF-8 do stdout não falhar.
        try:
            text.encode("utf-8")
        except UnicodeEncodeError:
            text = json.dumps(result)
        return {"content": [{"type": "text", "text": text}], "isError": False}


class _RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _stdio() -> tuple[BinaryIO, BinaryIO]:
    """stdin/stdout binários. No .exe sem console (--windowed) sys.stdin pode ser None, mas os
    handles que o agente passou existem: abre pelos descritores do Windows."""
    if sys.stdin is not None and sys.stdout is not None:
        return sys.stdin.buffer, sys.stdout.buffer
    if sys.platform == "win32":
        import ctypes
        import msvcrt

        kernel32 = ctypes.windll.kernel32
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        handles = [kernel32.GetStdHandle(code) for code in (-10, -11)]  # STD_INPUT_HANDLE, STD_OUTPUT_HANDLE
        files = [
            io.open(msvcrt.open_osfhandle(handle, os.O_RDONLY if number == 0 else os.O_WRONLY), "rb" if number == 0 else "wb", buffering=0 if number else -1)
            for number, handle in enumerate(handles)
        ]
        return files[0], files[1]
    return io.open(0, "rb"), io.open(1, "wb", buffering=0)


def main(argv: list[str] | None = None) -> int:
    reader, writer = _stdio()
    # Nada além do protocolo no stdout: avisos de bibliotecas vão para o stderr.
    if sys.stdout is not None:
        sys.stdout = sys.stderr
    try:
        StdioServer(reader, writer).serve()
    except (KeyboardInterrupt, BrokenPipeError):
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
