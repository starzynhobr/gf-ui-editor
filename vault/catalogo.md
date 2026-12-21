# Catálogo de UIs e kits de textos

Revisão: **01/12/2026**. Lado do editor das fases 2, 3 e 4 implementado na branch `feat/catalog-ui` (sem o modo moderador); servidor em paralelo. Ver [Estado no editor](#estado-no-editor).

Inspiração: o catálogo de mods do DRH Launcher (Dungeon Rampage), com mods oficiais, da comunidade e instalados à mão marcados como "not reviewed". Aqui o conteúdo é **dado** (XML, DDS, textos), não código, e o público não mexe com GitHub: tudo passa pelo editor, com login do Discord para enviar.

Esboço das telas: [artifact "Catálogo de UIs – STZ GF UI"](https://claude.ai/artifact/A16PtLuxWG61PTmtgDeFir) (privado). Escolhido: **B (flutuante, como o visualizador de .dds) para navegar** e **C para o detalhe de um pacote**, com o botão "Enviar UI" no topo, ao lado de Explorar / Instalados.

## Ideia

- **Ícone novo na barra da esquerda** (abaixo de Textos) abre o catálogo flutuante sobre o editor.
- **Explorar / Instalados / Enviar UI** no topo; busca por nome, autor ou janela (ex.: BasicChar); filtros por tipo e revisão; ordenar por Mais recentes, Em alta, Mais baixados, Mais curtidos.
- **Tipos de pacote:** UI completa · kit de textos · ajuste parcial.
- **Instalar** = baixar + conferir hash + criar projeto + **restaurar a UI oficial** + aplicar o pacote + F5 (UICustom, pasta UI, `Launcher.ini`). Restaurar antes é obrigatório: o launcher copia por cima sem restaurar ([teste de 25/11/2026](launcher.md)), e sem isso o pacote se mistura com a UI anterior.
- **Abrir para editar** = cria o projeto sem enviar ao jogo; o projeto guarda de onde veio (para avisar de versão nova).
- **Atualizar** = igual ao "Update available" do DRH; se a pessoa mexeu no projeto, avisa antes de sobrescrever.
- **"Já igual ao jogo"** para kits cujo conteúdo a Violet incorporou (ex.: os 16 textos de ranque da guilda em 01/12/2026).

## Formato do pacote

- `.zip` com `manifest.json` (id, nome, autor = conta do Discord, versão, tipo, o que muda, versão do jogo pelos CRCs do `GameDataFileList`/`GameDataFileListT`, licença, "baseada em", "permite derivados") + `ui/` e/ou `texts.json`.
- **Só o que difere do oficial** (mesma regra do F5 e das versões, [D10](decisions.md)): pacotes pequenos, e texturas que o autor não mexeu continuam vindo do jogo da pessoa (inclusive atualizações da Violet).
- **Kit de textos** = o formato das edições do projeto: arquivo → ID → campos + original. Sobrevive às atualizações do launcher e permite avisar "N textos deste kit mudaram no jogo desde que ele foi feito".
- **Idioma é obrigatório em kit de textos** (ver [Idiomas](#idiomas)).

## Capa e capturas

- **Capa gerada pelo editor (ou imagem escolhida pelo autor):** por padrão, a UI montada sobre o fundo do jogo (1280×768), exportada do canvas na hora de enviar (ou exemplo do texto num kit). O autor também pode escolher um print próprio como capa principal; ele é reduzido para caber em 1280×768, regravado sem EXIF e passa pela moderação.
- **Capturas do autor opcionais (até 3–4)**, depois da capa, nunca no lugar dela. Também passam pela moderação. O editor reduz para tamanho padrão e regrava (WebP/JPG), o que tira EXIF e dados escondidos.

## Contas, moderação e créditos

- **Baixar e instalar não exige login.** **Enviar, curtir e denunciar exigem login do Discord.**
- Anti-spam no envio: conta precisa estar no servidor da Violet (escopo `guilds` do OAuth) e ter alguns dias de idade; limite de envios por conta/dia; banir a conta do Discord de quem abusar.
- **Nada fica público sem moderação.** Estados: Na fila (só o autor e o moderador veem) → Aprovado (todos) / Recusado (só o autor, com motivo) / Removido (ninguém).
- **Selos:** Oficial (StarzynhoBR) · Aprovado · Testado (moderador instalou e testou no jogo). "Comunidade / não revisado" não existe no catálogo, só para pacote instalado de fora.
- **Atualização também passa pela fila**; a versão aprovada anterior continua no ar enquanto isso. O selo fica preso ao hash da versão.
- **Cópia de UI alheia:**
  - detecção automática: hashes dos arquivos alterados comparados com os pacotes existentes; ≥80% iguais a um pacote de outro autor → entra na fila marcado "parece derivado de X";
  - indícios de autoria: quem publicou primeiro (catálogo, Discord da Violet), arquivos de trabalho (`.versions`, `.history`, DDS em tamanho maior, arquivo do Paint.NET), campo "baseada em";
  - denúncia "isto é meu" → esconder primeiro, investigar depois → devolver, corrigir crédito ou remover; o autor do envio é avisado.
- **Remoção:** estado "removido" no D1 + apagar do R2; some em minutos (tempo do cache da lista). Quem já instalou fica com a cópia local; o editor só avisa "removido do catálogo".

## Downloads e curtidas

- **Downloads = instalações únicas:** ID aleatório por instalação do editor (não ligado à pessoa nem ao PC), um por ID por pacote. Mostrar total e últimos 30 dias.
- **"Em uso agora"** (opcional, com aviso): pela verificação de atualizações, quais pacotes estão instalados.
- **Curtidas:** login do Discord, uma por conta, só quem instalou, autor não curte o próprio. Like em vez de estrelas (nota 1–5 vira briga numa comunidade pequena; reclamação vai pelo Denunciar).
- Limite diário de linhas gravadas do D1 no gratuito: gravar em lote ou usar o Workers Analytics Engine se crescer.

## Conteúdo permitido

**Regra: só entra o que poderia aparecer no próprio jogo.** Proibido, nos termos aceitos no envio:

- nudez e conteúdo sexual (sem categoria +18: não há como verificar idade, o GF tem muitos menores, risco pelo ECA, relação com a Violet);
- violência gráfica, ódio, ofensa, discriminação;
- conteúdo de terceiros sem permissão (inclusive arte copiada);
- golpes e propaganda ("visite site-x.com", janela imitando login);
- dados pessoais de alguém;
- qualquer arquivo que não seja XML, DDS ou texto.

Material envolvendo menores: remover na hora, guardar o registro de quem enviou e quando, e denunciar (SaferNet / Polícia Federal). O que alguém faz no próprio PC com a UI que montou para si não é assunto do catálogo.

## Revisão no editor (modo moderador)

- Só aparece para a conta do Discord do moderador. A lista da fila e as denúncias podem ficar numa página do painel; a revisão dos arquivos fica no editor, que já decodifica DDS e tem o oficial.
- **Galeria dos DDS com ← / →**, só os que mudaram ou são novos (novos primeiro). Modos: **novo**, **lado a lado** (oficial × novo, zoom e posição sincronizados) e **diferenças** (atlas escurecido, só as áreas alteradas acesas).
- **Áreas alteradas que nenhum XML usa** em outra cor (o editor sabe quais áreas cada XML usa; são as caixas verdes do visualizador). Sem motivo legítimo: recusar.
- Resumo ("3 de 7 · 2 novas · 1 em área não usada"), capturas do autor na mesma galeria, lista do que muda (XMLs, texturas, textos) e aviso de cópia.
- Atalhos para aprovar, recusar com motivo e "voltar depois".
- Filtro automático de nudez (ex.: modelos de imagem do Workers AI; conferir qual) só para marcar "conferir com atenção", nunca para aprovar sozinho.

## Infraestrutura (Cloudflare)

Conta Cloudflare `9d7d85986735ff6498c47c951911c37c` (a do site). R2 ativado em 01/12/2026; `wrangler` 4.169 logada; conector MCP "Cloudflare Developer Platform" conectado (cria/consulta R2, D1, KV; lê Workers, **não publica**: publicar é com `wrangler deploy`).

| Peça | Serviço |
|---|---|
| Arquivos dos pacotes, capas e capturas | **R2** (sem cobrança de download; 10 GB/mês grátis) |
| Pacotes, versões, autores, selos, fila, denúncias, downloads, curtidas | **D1** (SQLite, 500 MB por banco no gratuito) |
| API do editor, upload, login, moderação | **Workers** (100 mil req/dia e **10 ms de CPU por requisição** no gratuito) |
| Painel de moderação | Pages ou o site + **Cloudflare Access** |
| Login | OAuth do Discord implementado no Worker |

- Upload direto do editor para o R2 por **link temporário** assinado pelo Worker.
- Os 10 ms de CPU não dão para abrir e validar um zip no servidor: **o editor valida antes de enviar** e o servidor faz checagens leves; ou plano pago do Workers (conferir preço).
- Por que não Supabase: projeto gratuito pausa após 7 dias sem uso, 5 GB de tráfego, e o limite de 2 projetos conta em todas as orgs. Supabase continua bom para outros apps pequenos (vários apps num projeto, um schema e um bucket por app).

## Idiomas

O launcher tem 4 idiomas (pt, en, es, fr) e **baixa todos os `T_*.ini` do idioma novo por cima** ao trocar; não há pastas por idioma. Os IDs são os mesmos nos 4 idiomas, só o texto muda. O idioma atual está em `Launcher.ini` (`[Config] Language=pt`); o editor já lê isso (`text_data.game_language`) e sabe detectar o idioma de um arquivo pelo conteúdo (`detect_language`).

**Problema identificado em 01/12/2026 (corrigido na fase 1, [D13](decisions.md)):** as edições de texto do projeto **não guardam o idioma**. Se a pessoa troca o launcher para inglês, o launcher baixa os `.ini` em inglês, o aviso de atualização marca todas as edições como "desfeitas" e oferece "Reenviar edições"; o F5 (`publishing.publish_texts` → `text_data.publish_edits`) então **grava os textos em português por cima do jogo em inglês**, registro por registro. Nada impede isso hoje.

Correção (antes do catálogo, porque kits de textos dependem dela):

- Cada edição guarda o idioma em que foi feita (o do jogo no momento; projetos atuais = idioma detectado do backup mais antigo em `.history/data`, senão o atual).
- O F5 só aplica as edições do idioma atual do jogo; as de outro idioma ficam guardadas e voltam a valer quando o launcher voltar para aquele idioma.
- O aviso de atualização distingue "o launcher trocou de idioma" de "o jogo atualizou": "Suas 969 edições são em português; o jogo está em inglês. Elas voltam a valer quando você voltar o launcher para português."
- Na lista de Textos, mostrar o idioma das edições e permitir filtrar.

No catálogo:

- **Kit de textos tem idioma**; um mesmo kit pode ter **variantes por idioma** (ex.: "Descrições da Mesa" em pt e en), cada uma revisada à parte.
- O catálogo mostra por padrão os kits do idioma do jogo; os de outros idiomas aparecem com aviso e **não instalam por cima de outro idioma** (ou instalam só como edição guardada, que vale quando o launcher estiver naquele idioma).
- UIs completas não dependem de idioma, a não ser que tragam textos dentro dos XMLs (`WindowText`) ou DDS com texto desenhado. Marcar no envio "tem texto no XML/DDS em: pt".

## Segurança e vulnerabilidades (checklist)

Não fechar nenhuma fase com item aberto da sua área.

### No PC de quem instala (prioridade máxima)

- [x] **Extração segura do zip:** recusar caminhos absolutos, `..`, links simbólicos, nomes reservados do Windows (`CON`, `NUL`, `COM1`…), fluxos alternativos (`arquivo.xml:stream`), caminhos longos demais; recalcular cada destino e conferir que ficou dentro da pasta.
- [x] **Nome do pacote vira pasta** (`UICustom/<nome>`): limpar o nome; nunca usar o nome do manifesto direto como caminho.
- [x] **Só extensões permitidas:** `.xml`, `.dds`, `.json` (e `.ini` só dentro de `texts.json`, nunca solto). Nunca `.exe`, `.dll`, scripts; os EXEs de QoL não passam pelo catálogo.
- [x] **Zip bomb:** limite de tamanho total descompactado, de quantidade de arquivos e de razão de compressão.
- [x] **DDS:** limite de dimensões; conferir que o cabeçalho bate com o tamanho do arquivo; Pillow atualizado.
- [x] **XML:** a biblioteca padrão do Python é vulnerável a "billion laughs": usar `defusedxml` ou recusar `<!DOCTYPE>`/`<!ENTITY>`.
- [x] **Cliente do GF (engine C++ antiga, não dá para corrigir):** regravar o conteúdo em vez de copiar como veio (salvar o XML pelo escritor do editor, validar DDS), limitar tamanho de atributos e textos, para só chegar ao jogo o que o editor entende.
- [x] **Injeção de registro nos kits de textos:** recusar valor com linha começando com `dígitos|` (criaria ou sobrescreveria outro ID nos `T_*.ini`), além do `|` já recusado; cp1252; mesmo número de colunas.
- [x] **Kit em outro idioma** não grava por cima do idioma atual (ver [Idiomas](#idiomas)).
- [x] **XSS na interface web = execução no PC:** o pywebview expõe funções Python que gravam arquivos. Nome, descrição e textos de pacote sempre como texto puro (sem Markdown/HTML renderizado, sem `dangerouslySetInnerHTML`); imagens só do R2 próprio; links de pacote nunca abertos dentro do editor.
- [x] **Hash conferido** antes de instalar (o do índice, não o que veio junto do arquivo).
- [x] **Atualização só com confirmação**; versão nova não revisada não substitui a aprovada.

### Confiança e engenharia social

- [ ] **Conta de autor invadida:** atualização passa pela fila; selo preso ao hash; sem atualização automática silenciosa.
- [ ] **Golpe pela própria UI:** textos do sistema mudados para links/promessas, janela imitando login, nome "Oficial" falso. Moderação, nomes e selos oficiais reservados.
- [ ] **Imagem escondida em área do atlas que nenhum XML usa:** destacar na revisão e recusar.

### Backend (Cloudflare)

- [ ] **OAuth do Discord:** parâmetro `state` contra CSRF, URL de retorno fixa, sessão assinada e com validade.
- [x] **Sessão no editor** guardada no cofre de credenciais do Windows, não em texto no disco.
- [ ] **IDOR:** toda rota de editar/apagar/enviar versão confere que quem pede é o dono (ou moderador).
- [ ] **SQL injection no D1:** só consultas com parâmetros (`prepare().bind()`).
- [ ] **Link de upload do R2:** chave definida pelo servidor, tamanho máximo, validade curta, um uso.
- [ ] **Bucket sem listagem pública**; downloads só pelo Worker ou por URL de objeto aprovado.
- [ ] **R2 como depósito grátis** (pirataria, malware): só pacotes no formato esperado, conferidos no editor e no servidor; limite por conta/dia.
- [ ] **Custo por abuso:** cache na frente do R2, limite por IP, **alerta de orçamento** no painel do R2.
- [ ] **Segredos** (Discord, R2) via `wrangler secret`, nunca no repositório.
- [ ] **Painel de moderação** atrás do Cloudflare Access.
- [ ] **Contagem de downloads e curtidas** à prova de inflação (ID por instalação, uma curtida por conta, filtros de conta nova/fora do servidor).
- [ ] **Limites diários do D1** monitorados.

### Moderação, legal e privacidade

- [ ] Termos de envio com a lista de conteúdo proibido, aceitos antes do primeiro envio.
- [ ] Denúncia com categorias (impróprio, é meu, golpe); "impróprio" esconde na hora até revisão.
- [ ] Processo de crédito/remoção documentado; autor do envio avisado do resultado.
- [ ] Registro de quem enviou o quê e quando (necessário para denúncia de material envolvendo menores).
- [ ] **LGPD:** guardar só ID e nome do Discord (sem e-mail); página curta de privacidade; apagar conta e dados a pedido.

### MCP do editor (branch `feat/mcp-server`)

- [ ] Textos e descrições de pacotes que chegam ao agente pelo MCP podem conter **prompt injection**: marcar como dado nas respostas; manter envio ao jogo fora do MCP.
- [ ] Token no `%LOCALAPPDATA%` do usuário (aceitável: outro processo do mesmo usuário já tem acesso aos arquivos).

## Estado no editor

**Dormente (02/12/2026):** o catálogo já vem nas versões, mas fica escondido. O ícone da barra lateral (e qualquer atalho para ele) só aparece se:

- o manifesto remoto (`app-manifest.json`, ver [release](release.md)) tiver `"enabled_features": ["catalog"]` — é assim que se **lança** para todo mundo, sem versão nova; **ou**
- a pessoa ligar a prévia em **Configurações → Atualizações → Recursos em teste → "Catálogo de UIs (prévia)"** (preferência `catalog_preview`, desligada por padrão) — para testar antes do lançamento.

`"disabled_features": ["catalog"]` no manifesto esconde de novo mesmo com a prévia ligada (botão de emergência). Escondido, o editor **não faz nenhuma requisição** ao servidor do catálogo: toda rota da ponte que usa a rede responde `catalog_disabled` sem chamar o cliente (`web_api/catalog.py`, `_requires_catalog`). Regra em `remote_manifest.catalog_visible`; a tela lê `catalog_visibility` ao abrir (espera o manifesto até 10 s) e de novo quando a prévia muda.

**Variantes por idioma (02/12/2026, rodada 4):** Explorar pede `lang=<idioma do jogo>` por padrão (`text_data.current_language`), então cada família aparece uma vez já no idioma certo; "Todos os idiomas" tira o filtro (aí vem o principal de cada família). O card mostra "+N idiomas" quando `variant_count > 1`. O detalhe mostra os idiomas da família (atual destacado, o do jogo com um ponto) e trocar abre aquela variante; kit de outro idioma continua sem instalar, mas oferece "Instalar a versão em …" quando a família tem o idioma do launcher. Em Instalados, kit de outro idioma (o launcher trocou depois) avisa que as edições antigas ficam guardadas (D13) e oferece a variante do idioma atual. Em Enviar UI, kit de textos pode ir como "Variante de outro pacote meu" (`variant_of`).

Feito na `feat/catalog-ui` (01/12/2026), com testes para cada item do checklist "No PC de quem instala":

| Peça | Onde | O que faz |
|---|---|---|
| Pacote | `catalog_package.py` | exportar (só o que difere do oficial, `shipped_files`; manifesto com sha256; `texts.json` das edições) e validar/extrair (nomes, extensões, limites, DDS, XML sem DTD pelo `UIDocument`, textos sem `|`/`dígitos|`, hash do índice e de cada arquivo). Sem `extractall`. |
| Instalar | `catalog_install.py` | projeto **leve** com a UI oficial inteira fixada pelo CRC (`.official-ui`) + pacote em `ui/` + F5 normal; origem em `project.db` (`catalog`); kit de textos só no idioma do jogo (`check_texts_language`/`remember_texts_language`, isoladas para a `feat/text-language`); atualizar com versão guardada antes e aviso de mudanças locais; volta ao oficial o que a versão nova não traz. |
| Cliente | `catalog_client.py`, `credentials.py` | `urllib`; HTTPS (ou `127.0.0.1`/`localhost`); `X-Install-Id` + `User-Agent`; 302 do download seguido à mão sem os nossos cabeçalhos; token no Credential Manager (ctypes, sem `keyring`), só memória se o cofre falhar. |
| Envio | `catalog_submit.py` | capa 1280×768 gerada no canvas e regravada (WebP/JPEG ≤ 1 MB), capturas reduzidas e regravadas (sem EXIF), pacote revalidado antes de subir, PUT direto nos links. |
| Ponte | `web_api/catalog.py` | erros como `{"error": código}`; imagens só de `<base>/v1/files/`; links externos só `https://` no navegador do sistema. |
| Telas | `web/src/catalog/` | ícone na barra lateral (abaixo de Textos), flutuante com Explorar (B), detalhe (C), Instalados, Enviar UI e **Moderação** (só `role === "moderator"`, fila, denúncias, revisão com galeria de DDS sincronizada/diff de áreas fora dos UVs usados, ícones, XMLs, textos, aprovar com selos/recusar/banir e barra rápida no detalhe). Texto do servidor sempre texto puro. |
| Revisão (moderação) | `catalog_mod.py` | extrai o pacote em pasta temporária isolada, compara cada DDS com a cópia oficial (`.official-ui` / `UI/`), cruza pixels alterados com os UVs (`NorUV`, botões, `ThumbUV`, `SOffset-0`) dos XMLs do pacote + oficiais e gera `new`, `official` e `diff` (vermelho em área não usada). |
| Servidor falso | `harness/catalog_fake.py` | o contrato inteiro (incluindo `/v1/mod/*`, `?preview=1` e `type`/`language`/`family` em `/v1/me/packages`) com dados de exemplo; usado pelos testes e por `GF_UI_CATALOG_URL`. |

Fica para depois: "Já igual ao jogo"; aviso "N textos do kit mudaram no jogo"; filtro por revisão na listagem.

Testar com o servidor falso:

```powershell
python harness/catalog_fake.py --port 8787 [--packages <pasta com .zip exportados>] [--auto-login]
$env:GF_UI_CATALOG_URL = "http://127.0.0.1:8787"; python -m gf_ui_editor --ui web
```

## Fases

1. ✅ **Idiomas nas edições de texto** (Codex, 01/12/2026; migração decide pelo texto das edições). Pré-requisito dos kits.
2. **Formato do pacote** + validação no editor (todo o checklist "No PC de quem instala") + exportar pacote de um projeto.
3. **Catálogo só para instalar:** índice no D1 ou JSON, arquivos no R2 publicados à mão, Worker de leitura, tela B/C no editor, instalar com restauração do oficial, Instalados e Atualizar. Sem login.
4. **Envio:** login do Discord, "Enviar UI" com capa gerada e capturas, upload por link temporário, fila, modo moderador com a galeria dos DDS, termos e denúncia.
5. **Comunidade:** curtidas, downloads únicos, ordenação Em alta, detecção de cópia, "baseada em", estatísticas do autor.
6. **Depois, se crescer:** moderadores extras, "em uso agora", variantes por idioma com tradução colaborativa.
