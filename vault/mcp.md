# Controle por agentes de código (MCP)

Revisão: **01/12/2026**. Primeira versão (Claude 2, branch `feat/mcp-server`).

**Para quê:** um agente de código (Claude Code, Codex…) ajuda o usuário a mudar o projeto aberto no editor. Caso que motivou: juntar a Coluna 3 na Coluna 2 de 454 registros do `T_Enchant.ini` (texto azul da Mesa de Encantamentos), que antes só dava com script no `project.db` e o editor fechado.

## Desenho

```
agente ──stdio (JSON-RPC)──► python -m gf_ui_editor.mcp ──named pipe + token──► editor aberto (WebApi)
                             (ou GF-UI-Editor.exe --mcp)                          └─ TextsSession da tela
```

- **Por que não gravar direto no `project.db`:** a sessão da tela guarda as edições de texto em memória (`TextsSession.edits`) e cada gravação regrava a lista inteira (`replace_text_edits`), apagando o que não estiver na memória dela. Então o agente passa pela mesma sessão, sob o mesmo lock (`TextsApi._lock_texts`), e a tela recebe `text_edits_changed` (a lista de Textos e o canvas atualizam como numa edição à mão).
- **Editor:** `web_api/agent.py` (`AgentApi`) liga/desliga o canal pela preferência `agent_control` (padrão: desligado) e despacha só os métodos da tabela `_METHODS`. Regras ficam nos serviços: `texts_session.plan_changes/apply_changes/records_page`, `game_db.py`, `ui_inspect.py`.
- **Canal:** `agent_control.py` (`ControlServer` no editor, `call()` no processo MCP). Uma conexão = um pedido, só JSON.
- **Processo MCP:** `mcp.py`, JSON-RPC 2.0 mínimo por linhas no stdio (`initialize`, `ping`, `tools/list`, `tools/call`), **sem dependência nova** (o SDK `mcp` puxaria pydantic/anyio/starlette para o PyInstaller). Entrada: `python -m gf_ui_editor.mcp`, `gf-ui-editor-mcp` (pyproject) ou `GF-UI-Editor.exe --mcp` (`packaging/launcher.py` e `__main__.py` desviam antes de carregar Qt/WebView). No .exe sem console, `_stdio()` abre os handles que o agente passou.
- **Só a interface nova** serve o canal (a clássica tem a sua própria `TextsSession` no `TextsPanel`, na thread do Qt).

## Porta / pipe e segurança

- **Named pipe, não TCP** (decisão D13): `\\.\pipe\stz-gf-ui-editor-agent-<hash do usuário>-<aleatório>`. Não ocupa porta nenhuma, então não conflita com outros programas (3000, 5000, 8080…), e não existe como socket de rede. Nome novo a cada execução: ninguém consegue criá-lo antes do editor. Fora do Windows: socket Unix na pasta temporária.
- Não colide com o `single_instance.py` (pipe fixo `stz-gf-ui-editor-web-<hash>`, outro nome e outra chave).
- **Token:** 32 bytes aleatórios por execução. Cada conexão passa pelo desafio HMAC do `multiprocessing.connection` nos dois sentidos (`deliver_challenge`/`answer_challenge`, `hmac.compare_digest`), na thread da conexão (um cliente parado no meio não trava o `accept()`), e cada pedido também leva o token, conferido em tempo constante. Sem o token: o handler nunca roda.
- **Descoberta:** `%LOCALAPPDATA%\stz-gf-ui-editor\agent-control.json` (`GF_UI_AGENT_DIR` troca a pasta, usado nos testes) com `address`, `token`, `pid`, `version`. Escrita atômica (temporário + `os.replace`), apagada ao desligar ou fechar a janela (só se ainda for do mesmo PID). PID que não existe mais (`OpenProcess`/`GetExitCodeProcess`) = editor fechado, arquivo ignorado.
- Sem editor: toda ferramenta responde erro `[editor_closed]` com "abra o editor… ligue Configurações → Editor → Controle por agentes de código". Sem projeto aberto: `[no_project]` "abra o projeto no STZ GF UI Editor".

## Ferramentas (v1)

| Ferramenta | O que faz |
|---|---|
| `editor_status` | versão, projeto aberto (nome, pastas), XML aberto |
| `texts_search(query, edited_only)` | a mesma busca da tela (estado edited/updated/changed, até 500) |
| `texts_get(file, id)` | campos atuais, os do jogo, original, `edited`, `updated_by_game` |
| `texts_list(file, offset, limit)` | registros de um arquivo em ordem (para lotes como o do T_Enchant) |
| `texts_set(file, id, fields \| columns, dry_run)` | um registro |
| `texts_set_many(items, dry_run)` | lote **tudo ou nada**; `dry_run` devolve o diff (before/after, colunas); grava o `project.db` uma vez |
| `texts_restore(file, id)` | volta ao original (como o botão da tela) |
| `texts_list_edits(file?)` | edições guardadas no projeto |
| `texts_update_report()` | o aviso de atualização dos textos (`game_text_updates`: desfeitas, mudaram por baixo, IDs novos) |
| `gamedata_query(table, id \| filter, columns, offset, limit)` | `C_Monster.ini`, `C_Enchant.ini`, `C_Item.ini` (Big5), só leitura |
| `ui_list_xmls`, `ui_list_elements(xml)`, `ui_get_element(xml, window_id \| index)` | UI do projeto, só leitura, do arquivo salvo |

- **Colunas dos textos** contam como na tela: `fields[0]` = "Coluna 1" (o ID não conta). `columns: {"2": "…"}` muda só essa coluna.
- **Validações** (as da tela e mais): sem `|`, texto codificável em cp1252 (só nas colunas que mudam: uma coluna intocada pode ter byte que a página de código não tem), mesmo número de colunas do registro, `\n` vira a quebra do registro (`text_data.record_newline`, a mesma regra da importação), item repetido no lote, registro inexistente.
- **Dados do jogo:** ID = coluna 1. Nomes só onde confirmados em jogo e só para a versão do arquivo conferida: `C_Monster.ini` v12 → `level` (col 4), `hp_max` (col 9), `mp_max` (col 10). O resto é `col_N`. Filtro: `{"level": ">=100", "col_2": "~M026"}` (`>`, `>=`, `<`, `<=`, `!=`, `~` contém; sem operador = igual).

## Como ligar e configurar

1. Interface nova → engrenagem → Configurações → **Editor** → "Agentes de código (MCP)" → ligar **Controle por agentes de código**.
2. "Copiar configuração do MCP": **Claude Code** copia `claude mcp add --scope user stz-gf-ui-editor -- <exe> --mcp` (ou `<python> -m gf_ui_editor.mcp` rodando pelo código-fonte); **Codex** copia o bloco `[mcp_servers.stz-gf-ui-editor]` do `config.toml`; **JSON** copia `{"mcpServers": {...}}` (`.mcp.json` e outros clientes).
3. Com o projeto aberto no editor, pedir ao agente. Para lotes: `texts_list` → `texts_set_many(dry_run=true)` → conferir o diff → gravar. O texto só vai para o jogo no **F5** do editor.

## Pendências

- **F5 / exportar:** não expostos. Se um dia entrarem, só com confirmação explícita na janela do editor.
- **Edição de XML (propriedades de elementos):** não exposta; teria de passar pelo documento em memória da tela (`DocumentSession`/`doc/store.ts`) para não brigar com edições não salvas. As ferramentas de UI leem o arquivo salvo.
- **Interface clássica:** não serve o canal.
- **Editor flutuante aberto:** se o usuário está com o mesmo registro aberto no editor de texto da tela e o agente muda esse registro, salvar na tela grava os valores dela por cima (última gravação vence, só naquele registro; nenhuma outra edição se perde).
- **Sem editor aberto:** nenhuma ferramenta funciona offline (nem as de leitura).
- **Conferir no .exe empacotado:** `GF-UI-Editor.exe --mcp` com o stdio de um agente de verdade (testado só pelo código-fonte).
- Nomes de mais colunas de `C_Item`/`C_Enchant` conforme forem confirmados em jogo.
