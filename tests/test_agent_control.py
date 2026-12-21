"""Controle por agentes (MCP): canal local com token, descoberta, ferramentas e o processo stdio."""
from __future__ import annotations

import io
import json
import os
from multiprocessing.connection import Client
from pathlib import Path
import subprocess
import sys
import threading

import pytest

from gf_ui_editor import agent_control, game_db, mcp, project as project_module, text_data
from gf_ui_editor.agent_control import ControlError, ControlServer, EditorUnavailable
from gf_ui_editor.preferences import MemoryStore, Preferences
from gf_ui_editor.project import Project
from gf_ui_editor.text_data import TextEdit
from gf_ui_editor.web_api.agent import AgentApi, mcp_config
from gf_ui_editor.web_api.projects import ProjectsApi
from gf_ui_editor.web_api.text_updates import TextUpdatesApi
from gf_ui_editor.web_api.texts import TextsApi

ITEMS = "538|Pedra|Uma pedra.|\r\n539|Runa|Uma runa.|\r\n540|Osso|Linha 1\nLinha 2|\r\n"
ENCHANT = "".join(f"{11000 + n}|Nome {n}|Azul {n}|Extra {n}|\r\n" for n in range(20))
XML = """<?xml version="1.0" ?>\r
<Root_Node UI_File_Name="Panel.xml">\r
  <Style Style="65536" />\r
  <BaseWndProperty WindowID="1" WindowHeight="300" WindowWidth="120">\r
    <BackGroundMap BGmap="Panel.dds" />\r
    <Container_Node Child_Cnt="1">\r
      <Style ParentNode="1" CtrlType="33554432" />\r
      <BaseWndProperty WindowID="2" WindowText="Fechar" WindowLeft="10" WindowTop="20" WindowHeight="80" WindowWidth="16">\r
        <BackGroundMap BGmap="Panel.dds"><NorUV NorUVLeft="1" NorUVTop="2" NorUVWidth="80" NorUVHeight="16" /></BackGroundMap>\r
        <BaseCtrlProperty FontColor="16777215" FontStyle="1" />\r
        <TextNode TextAlign="0" MultiLine="0" />\r
      </BaseWndProperty>\r
    </Container_Node>\r
  </BaseWndProperty>\r
</Root_Node>\r
"""
MONSTER = "|V.12|12|\r\n47258|M026040||105|5||1||3500000|350000|||\r\n47263|M184013||110|5||1||600000000|0|||\r\n"


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(project_module, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setenv("GF_UI_AGENT_DIR", str(tmp_path / "agent"))


class Api(ProjectsApi, TextsApi, TextUpdatesApi, AgentApi):
    def __init__(self) -> None:
        self.events: list = []
        self.prefs = Preferences(MemoryStore())
        self._setup_projects(self.prefs, Path("missing/UI"), None, lambda *args: None)

    def _emit(self, event, payload=None):
        self.events.append((event, payload))


@pytest.fixture
def game(tmp_path: Path) -> Path:
    game = tmp_path / "game"
    translate = game / "data" / "Translate"
    translate.mkdir(parents=True)
    (translate / "T_Item.ini").write_bytes(ITEMS.encode("cp1252"))
    (translate / "T_Enchant.ini").write_bytes(ENCHANT.encode("cp1252"))
    (game / "data" / "db").mkdir()
    (game / "data" / "db" / "C_Monster.ini").write_bytes(MONSTER.encode("cp950"))
    (game / "UI").mkdir()
    (game / "UI" / "Panel.xml").write_bytes(XML.encode("big5"))
    return game


@pytest.fixture
def api(game: Path, tmp_path: Path) -> Api:
    project = Project.create("Agente", game / "UI", game, projects_root=tmp_path / "projects")
    api = Api()
    api.open_project(str(project.root))
    yield api
    api._agent_stop()


# ---- canal e descoberta ------------------------------------------------------------------------
def test_server_writes_discovery_answers_with_token_and_cleans_up(tmp_path: Path) -> None:
    calls = []
    server = ControlServer(lambda method, params: calls.append((method, params)) or {"ok": method}, "9.9")
    try:
        info = agent_control.read_discovery()
        assert info is not None and info["pid"] == os.getpid() and info["version"] == "9.9"
        assert info["address"] == server.address and len(bytes.fromhex(info["token"])) == 32
        if sys.platform == "win32":
            assert info["address"].startswith("\\\\.\\pipe\\stz-gf-ui-editor-agent-")  # sem porta TCP
        assert agent_control.call("ping", {"x": 1}) == {"ok": "ping"}
        assert calls == [("ping", {"x": 1})]
    finally:
        server.close()
    assert not agent_control.discovery_path().exists()
    with pytest.raises(EditorUnavailable):
        agent_control.call("ping")


def test_connection_without_the_token_is_refused(tmp_path: Path) -> None:
    calls = []
    server = ControlServer(lambda method, params: calls.append(method), "1")
    try:
        info = agent_control.read_discovery()
        family = agent_control._family(info["address"])
        # Sem authkey: o servidor manda o desafio HMAC e recusa o que vier no lugar da resposta.
        with Client(info["address"], family=family) as connection:
            connection.send_bytes(json.dumps({"method": "ping", "token": info["token"]}).encode())
            assert connection.recv_bytes().startswith(b"#CHALLENGE#")
        # Chave errada: recusada no aperto de mão.
        with pytest.raises(EditorUnavailable):
            agent_control.call("ping", info={**info, "token": "00" * 32})
        # Chave certa no canal, mas sem o token no pedido.
        with Client(info["address"], family=family, authkey=bytes.fromhex(info["token"])) as connection:
            connection.send_bytes(json.dumps({"method": "ping"}).encode())
            reply = json.loads(connection.recv_bytes())
        assert reply["error"]["code"] == "unauthorized"
        assert calls == []
        assert agent_control.call("ping") is None and calls == ["ping"]  # o servidor segue de pé
    finally:
        server.close()


def test_stale_discovery_of_a_closed_editor_is_ignored(tmp_path: Path) -> None:
    process = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
    dead = int(process.stdout)
    agent_control.write_discovery({"address": "x", "token": "00", "pid": dead, "version": "1"})
    assert not agent_control.pid_alive(dead)
    assert agent_control.read_discovery() is None
    with pytest.raises(EditorUnavailable, match="abra o projeto|Abra o editor"):
        agent_control.call("texts_search")
    assert not any(path.name.endswith(".tmp") for path in agent_control.discovery_dir().iterdir())


def test_errors_of_the_handler_reach_the_agent(tmp_path: Path) -> None:
    def handler(method, params):
        if method == "boom":
            raise ControlError("Sem projeto.", "no_project")
        raise RuntimeError("quebrou")

    server = ControlServer(handler, "1")
    try:
        with pytest.raises(ControlError) as error:
            agent_control.call("boom")
        assert error.value.code == "no_project" and str(error.value) == "Sem projeto."
        with pytest.raises(ControlError, match="RuntimeError: quebrou"):
            agent_control.call("other")
    finally:
        server.close()


# ---- ferramentas de texto (na sessão da tela) ------------------------------------------------------
def test_toggle_follows_the_preference_and_offers_the_config(api: Api) -> None:
    state = api.agent_control_state()
    assert state == {**state, "enabled": False, "running": False}
    assert agent_control.read_discovery() is None
    state = api.agent_control_set(True)
    assert state["enabled"] and state["running"] and api.prefs.get("agent_control") is True
    assert agent_control.read_discovery() is not None
    config = state["config"]
    assert config["args"][-1] in ("gf_ui_editor.mcp", "--mcp")
    assert json.loads(config["json"])["mcpServers"]["stz-gf-ui-editor"]["args"] == config["args"]
    assert config["claude"].startswith("claude mcp add --scope user stz-gf-ui-editor -- ")
    assert "[mcp_servers.stz-gf-ui-editor]" in config["codex"]
    assert not api.agent_control_set(False)["running"]
    assert agent_control.read_discovery() is None
    with pytest.raises(ValueError):
        api.agent_control_set("sim")


def test_get_set_and_restore_go_through_the_open_session(api: Api, tmp_path: Path) -> None:
    api.agent_control_set(True)
    record = agent_control.call("texts_get", {"file": "T_Item.ini", "id": "539"})
    assert record["fields"] == ["Runa", "Uma runa."] and not record["edited"] and record["original"] is None

    reply = agent_control.call("texts_set", {"file": "T_Item.ini", "id": "539", "columns": {"1": "Runa Celeste"}})
    assert reply["saved"] and reply["changed"] == 1 and reply["diff"][0]["columns"] == [1]
    # A tela vê a mudança: mesma sessão em memória, evento para a interface atualizar.
    assert api._texts().edits["T_Item.ini"]["539"].fields == ["Runa Celeste", "Uma runa."]
    assert ("text_edits_changed", {"project": str(api._project.root), "files": ["T_Item.ini"]}) in api.events
    assert api.texts_open("T_Item.ini", "539")["fields"] == ["Runa Celeste", "Uma runa."]
    assert text_data.load_edits(api._project.root)["T_Item.ini"]["539"] == TextEdit(["Runa Celeste", "Uma runa."], ["Runa", "Uma runa."])

    record = agent_control.call("texts_get", {"file": "T_Item.ini", "id": "539"})
    assert record["edited"] and record["game_fields"] == ["Runa", "Uma runa."]
    edits = agent_control.call("texts_list_edits", {})
    assert edits["total"] == 1 and edits["edits"][0]["id"] == "539"
    found = agent_control.call("texts_search", {"query": "celeste", "edited_only": False})
    assert [row["id"] for row in found["rows"]] == ["539"] and found["rows"][0]["state"] == "edited"

    agent_control.call("texts_restore", {"file": "T_Item.ini", "id": "539"})
    assert api.texts_open("T_Item.ini", "539")["fields"] == ["Runa", "Uma runa."]


def test_set_many_dry_run_shows_the_diff_without_writing(api: Api) -> None:
    api.agent_control_set(True)
    # O caso que motivou o MCP: juntar a Coluna 3 na Coluna 2 de todos os registros.
    page = agent_control.call("texts_list", {"file": "T_Enchant.ini", "limit": 500})
    assert page["total"] == 20 and page["rows"][0] == {"id": "11000", "fields": ["Nome 0", "Azul 0", "Extra 0"], "state": ""}
    items = [
        {"file": "T_Enchant.ini", "id": row["id"], "columns": {"2": row["fields"][1] + "\n" + row["fields"][2]}}
        for row in page["rows"]
    ]
    preview = agent_control.call("texts_set_many", {"items": items, "dry_run": True})
    assert preview["dry_run"] and not preview["saved"] and preview["changed"] == 20 and preview["errors"] == []
    assert preview["diff"][0] == {
        "file": "T_Enchant.ini", "id": "11000", "columns": [2],
        "before": ["Nome 0", "Azul 0", "Extra 0"], "after": ["Nome 0", "Azul 0\nExtra 0", "Extra 0"],
    }
    assert api._texts().edits == {} and text_data.load_edits(api._project.root) == {}
    assert not [event for event in api.events if event[0] == "text_edits_changed"]

    done = agent_control.call("texts_set_many", {"items": items})
    assert done["saved"] and done["changed"] == 20
    saved = text_data.load_edits(api._project.root)["T_Enchant.ini"]
    # O arquivo usa CRLF: a quebra de linha vira a do registro, como na importação.
    assert len(saved) == 20 and saved["11005"].fields == ["Nome 5", "Azul 5\r\nExtra 5", "Extra 5"]
    again = agent_control.call("texts_set_many", {"items": items, "dry_run": True})
    assert again["changed"] == 0 and again["unchanged"] == 20


def test_set_many_validates_like_the_editor_and_writes_nothing_on_error(api: Api) -> None:
    api.agent_control_set(True)
    items = [
        {"file": "T_Item.ini", "id": "538", "columns": {"1": "Pedra boa"}},
        {"file": "T_Item.ini", "id": "539", "columns": {"1": "Runa|Azul"}},
        {"file": "T_Item.ini", "id": "540", "fields": ["魔法", "x"]},
        {"file": "T_Item.ini", "id": "540", "fields": ["a"]},
        {"file": "T_Item.ini", "id": "999", "fields": ["a", "b"]},
        {"file": "T_Item.ini", "id": "538", "columns": {"3": "x"}},
        {"file": "T_Nada.ini", "id": "1", "fields": ["a"]},
    ]
    reply = agent_control.call("texts_set_many", {"items": items})
    assert not reply["saved"]
    assert [(error["id"], error["error"]) for error in reply["errors"]] == [
        ("539", "pipe"), ("540", "encoding"), ("540", "duplicate"), ("999", "missing_record"),
        ("538", "duplicate"), ("1", "missing_record"),
    ]
    assert api._texts().edits == {} and text_data.load_edits(api._project.root) == {}
    reply = agent_control.call("texts_set", {"file": "T_Item.ini", "id": "540", "fields": ["a"]})
    assert reply["errors"] == [{"file": "T_Item.ini", "id": "540", "error": "columns", "detail": "2"}]
    reply = agent_control.call("texts_set", {"file": "T_Item.ini", "id": "540", "columns": {"3": "x"}})
    assert reply["errors"][0]["error"] == "bad_column"
    # Registro que quebra linha com LF segue em LF.
    agent_control.call("texts_set", {"file": "T_Item.ini", "id": "540", "columns": {"2": "A\nB\r\nC"}})
    assert api._texts().edits["T_Item.ini"]["540"].fields == ["Osso", "A\nB\nC"]
    with pytest.raises(ControlError, match="Parâmetros inválidos"):
        agent_control.call("texts_set", {"file": "T_Item.ini", "id": "540", "bogus": 1})
    with pytest.raises(ControlError, match="Ferramenta desconhecida"):
        agent_control.call("publish", {})


def test_concurrent_writes_from_screen_and_agent_keep_every_edit(api: Api) -> None:
    """A tela e o agente gravando ao mesmo tempo: o lock da sessão não deixa nenhuma edição sumir."""
    api.agent_control_set(True)
    errors: list = []

    def screen() -> None:
        try:
            for round_ in range(15):
                api.texts_save("T_Item.ini", "538", [f"Pedra {round_}", "Uma pedra."])
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    def agent(start: int) -> None:
        try:
            for n in range(start, 20, 2):
                agent_control.call("texts_set", {"file": "T_Enchant.ini", "id": str(11000 + n), "columns": {"1": f"Novo {n}"}})
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=screen), threading.Thread(target=agent, args=(0,)), threading.Thread(target=agent, args=(1,))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert errors == []
    saved = text_data.load_edits(api._project.root)
    assert saved["T_Item.ini"]["538"].fields == ["Pedra 14", "Uma pedra."]
    assert sorted(saved["T_Enchant.ini"], key=int) == [str(11000 + n) for n in range(20)]
    assert saved.keys() == api._texts().edits.keys()


def test_tools_need_an_open_project(tmp_path: Path) -> None:
    api = Api()
    api.agent_control_set(True)
    try:
        with pytest.raises(ControlError) as error:
            agent_control.call("texts_get", {"file": "T_Item.ini", "id": "1"})
        assert error.value.code == "no_project" and "abra o projeto" in str(error.value)
        assert agent_control.call("editor_status")["project"] is None
    finally:
        api._agent_stop()


def test_update_report_status_gamedata_and_ui(api: Api) -> None:
    api.agent_control_set(True)
    assert agent_control.call("texts_update_report")["reverted"] == []
    status = agent_control.call("editor_status")
    assert status["project"]["name"] == "Agente"

    monster = agent_control.call("gamedata_query", {"table": "monster", "id": "47258"})
    assert monster["version"] == "12" and monster["column_names"] == {"id": "col_1", "level": "col_4", "hp_max": "col_9", "mp_max": "col_10"}
    assert monster["rows"] == [{"id": "47258", "col_2": "M026040", "level": "105", "col_5": "5", "col_7": "1", "hp_max": "3500000", "mp_max": "350000"}]
    strong = agent_control.call("gamedata_query", {"table": "C_Monster.ini", "filter": {"level": ">=110"}, "columns": ["id", "hp_max"]})
    assert strong["total"] == 1 and strong["rows"] == [{"id": "47263", "hp_max": "600000000"}]
    with pytest.raises(ControlError, match="Tabela desconhecida"):
        agent_control.call("gamedata_query", {"table": "C_Skill.ini"})

    xmls = agent_control.call("ui_list_xmls")
    assert xmls["files"] == [{"path": "Panel.xml", "modified": False}]
    elements = agent_control.call("ui_list_elements", {"xml": "Panel.xml"})["elements"]
    assert [(item["window_id"], item["text"]) for item in elements] == [("1", ""), ("2", "Fechar")]
    element = agent_control.call("ui_get_element", {"xml": "Panel.xml", "window_id": "2"})
    assert element["x"] == 10 and element["width"] == 80 and element["uv"] == {"left": 1, "top": 2, "width": 80, "height": 16}
    with pytest.raises(ControlError, match="relativo"):
        agent_control.call("ui_get_element", {"xml": "../x.xml", "index": 0})


def test_game_db_names_only_confirmed_columns(game: Path) -> None:
    table = game_db.load_table(game, "C_Monster")
    assert table.names() == {1: "id", 4: "level", 9: "hp_max", 10: "mp_max"}
    table.version = "13"  # outra versão do arquivo: os nomes não valem
    assert table.names() == {1: "id"}
    assert game_db.query(game, "monster", filters={"col_2": "~m184"}, columns=["col_2"])["rows"] == [{"col_2": "M184013"}]


# ---- processo MCP (stdio) --------------------------------------------------------------------------
def _rpc(server: mcp.StdioServer, method: str, params: dict | None = None, request_id: int = 1) -> dict:
    return server.handle({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}})


def test_stdio_protocol_lists_and_calls_tools() -> None:
    forwarded = []

    def forward(name, arguments):
        forwarded.append((name, arguments))
        if name == "texts_get":
            raise EditorUnavailable(agent_control.NOT_RUNNING, "editor_closed")
        return {"ok": True, "text": "ação"}

    server = mcp.StdioServer(io.BytesIO(), io.BytesIO(), forward)
    init = _rpc(server, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})
    assert init["result"]["protocolVersion"] == "2025-06-18" and init["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert _rpc(server, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == mcp.PROTOCOL_VERSIONS[0]
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    names = [tool["name"] for tool in _rpc(server, "tools/list")["result"]["tools"]]
    assert {"texts_search", "texts_get", "texts_set", "texts_set_many", "texts_restore", "texts_list_edits",
            "texts_update_report", "gamedata_query", "ui_list_xmls", "ui_get_element"} <= set(names)
    assert not any("publish" in name or "export" in name for name in names)  # F5 e exportar ficam de fora

    ok = _rpc(server, "tools/call", {"name": "texts_search", "arguments": {"query": "x"}})["result"]
    assert not ok["isError"] and json.loads(ok["content"][0]["text"]) == {"ok": True, "text": "ação"}
    closed = _rpc(server, "tools/call", {"name": "texts_get", "arguments": {"file": "a", "id": "1"}})["result"]
    assert closed["isError"] and "editor_closed" in closed["content"][0]["text"]
    assert _rpc(server, "tools/call", {"name": "nope"})["error"]["code"] == -32602
    assert _rpc(server, "resources/list")["error"]["code"] == -32601
    assert forwarded == [("texts_search", {"query": "x"}), ("texts_get", {"file": "a", "id": "1"})]


def test_stdio_process_end_to_end_with_the_editor(api: Api) -> None:
    """O processo de verdade (python -m gf_ui_editor.mcp), como o agente o inicia."""
    api.agent_control_set(True)
    lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "texts_set", "arguments": {"file": "T_Item.ini", "id": "538", "columns": {"1": "Pedra Ç"}}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "texts_get", "arguments": {"file": "T_Item.ini", "id": "538"}}},
    ]
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
    process = subprocess.run(
        [sys.executable, "-m", "gf_ui_editor.mcp"], input="".join(json.dumps(line) + "\n" for line in lines).encode(),
        capture_output=True, env=env, timeout=60,
    )
    replies = [json.loads(line) for line in process.stdout.decode("utf-8").splitlines()]
    assert [reply["id"] for reply in replies] == [1, 2, 3], process.stderr.decode(errors="replace")
    assert replies[0]["result"]["serverInfo"]["name"] == "stz-gf-ui-editor"
    assert not replies[1]["result"]["isError"]
    assert json.loads(replies[2]["result"]["content"][0]["text"])["fields"] == ["Pedra Ç", "Uma pedra."]
    assert api._texts().edits["T_Item.ini"]["538"].fields == ["Pedra Ç", "Uma pedra."]


def test_mcp_config_points_at_this_python() -> None:
    config = mcp_config()
    assert config["args"] == ["-m", "gf_ui_editor.mcp"] and Path(config["command"]).name.lower().startswith("python")
