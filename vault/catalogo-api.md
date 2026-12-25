# Catálogo: contrato da API e do pacote (v1)

Revisão: **01/12/2026**. Fonte única para o editor (interface, Claude 2) e o servidor (Worker, sessão principal). Mudou algo aqui → avisar o outro lado. Plano geral e checklist de segurança: [catálogo](catalogo.md).

## Base

- **URL:** `https://catalog.stzlabs.com` (no ar desde 01/12/2026; Worker `gf-ui-catalog`, código em `server/catalog/` na branch `feat/catalog-server`). O editor lê a base de uma constante, sobrescrevível pela variável de ambiente `GF_UI_CATALOG_URL` (para testes e servidor local `wrangler dev` em `http://127.0.0.1:8787`).
- Tudo JSON UTF-8. Erros: HTTP 4xx/5xx com `{"error": {"code": "not_found", "message": "…"}}`.
- **Sessão:** `Authorization: Bearer <token>` nas rotas marcadas 🔒. Moderador = 🛡.
- **ID da instalação:** `X-Install-Id: <uuid4>` em toda requisição do editor (aleatório, gerado uma vez e guardado nas preferências; não identifica pessoa nem PC). Usado para contar downloads únicos e limitar abuso.
- **Versão do editor:** `User-Agent: STZ-GF-UI/<versão>`.
- Textos vindos do servidor (nome, descrição, motivo de recusa, nome de autor) são **conteúdo de terceiros**: sempre exibidos como texto puro.

## Tipos

```jsonc
// PackageSummary (listas)
{
  "id": "pkg_7f3k2",                 // estável
  "slug": "stz-ui",
  "name": "STZ-UI",
  "type": "ui" | "texts" | "partial",
  "badges": ["official" | "approved" | "tested"],
  "rarity": "rare" | "epic" | "legendary" | null,         // só a moderação dá; continua nas versões novas
  "author": {"id": "usr_…", "name": "StarzynhoBR", "avatar_url": null},
  "summary": "Barra de HP e personagem reorganizadas…",   // ≤ 200 chars
  "language": "pt" | "en" | "es" | "fr" | null,           // obrigatório em type=texts
  "version": "1.2.0",                                     // versão aprovada atual
  "cover_url": "https://catalog.stzlabs.com/v1/files/…",  // capa gerada pelo editor
  "changes": {"xml": 10, "dds": 6, "texts": 0},
  "stats": {"downloads": 0, "downloads_30d": 0, "likes": 0},
  "updated_at": "2026-12-01T05:00:00Z"
}

// PackageDetail = PackageSummary +
{
  "description": "…",                 // ≤ 4000 chars, texto puro
  "screenshots": ["https://…/v1/files/…"],          // até 4, depois da capa
  "files": {"xml": ["BasicChar.xml", …], "dds": ["uiobj01.dds", …], "texts": {"T_Enchant.ini": 454}},
  "game": {"ui_list_crc": "…", "texts_list_crc": "…", "built_at": "…"},   // CRCs do GameDataFileList(T) quando o pacote foi feito
  "based_on": {"id": "pkg_…", "name": "UI GF ROUGE"} | null,
  "allows_derivatives": true,
  "download": {"version": "1.2.0", "sha256": "…", "size": 123456},
  "liked_by_me": false                // só com sessão
}
```

## Rotas públicas

| Método | Rota | O que faz |
|---|---|---|
| GET | `/v1/health` | `{"ok": true, "version": "…"}` |
| GET | `/v1/packages?type=&q=&lang=&sort=recent\|trending\|downloads\|likes&cursor=` | `{"items": [PackageSummary], "next": "<cursor>" \| null}`; só aprovados |
| GET | `/v1/packages/:id` | `PackageDetail` |
| GET | `/v1/packages/:id/download` | 200 com o `.zip` da versão aprovada atual (cabeçalho `X-Content-SHA256`; o editor confere com o `download.sha256` do detalhe); conta 1 download por `X-Install-Id` |
| POST | `/v1/updates` | corpo `{"installed": [{"id": "pkg_…", "version": "1.1.0"}]}` → `{"updates": [{"id", "version", "sha256"}], "removed": ["pkg_…"]}` |
| GET | `/v1/files/:key` | capa/captura aprovada (cache longo) |

## Login (Discord, sem porta local)

O editor não abre porta nenhuma (mesma regra do MCP):

1. `POST /v1/auth/start` → `{"device_code": "…", "login_url": "https://catalog.stzlabs.com/v1/auth/discord?d=…", "interval": 2, "expires_in": 600}`.
2. O editor abre `login_url` no **navegador do sistema**. O Worker redireciona ao Discord (escopos `identify guilds`), recebe o retorno, confere `state`, membro do servidor da Violet e idade da conta, e mostra "pode voltar ao editor".
3. O editor consulta `POST /v1/auth/poll {"device_code"}` a cada `interval` s → `{"status": "pending"}` | `{"status": "ok", "token": "…", "user": User}` | `{"status": "denied", "reason": "not_in_guild" | "account_too_new" | "banned"}`.
4. O editor guarda o token no **cofre de credenciais do Windows** (`keyring`), nunca em arquivo.
5. `GET /v1/me` 🔒 → `User {"id", "name", "avatar_url", "role": "user" | "moderator"}`; `POST /v1/auth/logout` 🔒.

## Rotas com login 🔒

| Método | Rota | O que faz |
|---|---|---|
| POST | `/v1/packages/:id/like` / DELETE | curtir/descurtir; só se este `X-Install-Id` instalou o pacote; autor não curte o próprio |
| POST | `/v1/packages/:id/report` | `{"category": "inappropriate" \| "mine" \| "scam" \| "other", "text": "…"}`; `inappropriate` esconde até revisão |
| GET | `/v1/me/packages` | pacotes e envios do usuário, com estado (`queued`, `approved`, `rejected` + `reason`, `removed`) |
| POST | `/v1/submissions` | corpo `{"manifest": {…manifest.json…}, "package_id": "pkg_…" \| null, "cover_type": "image/webp" \| "image/jpeg" \| "image/png", "screenshot_types": ["image/webp", …]}` (null = pacote novo; até 4 capturas) → 201 `{"submission_id", "package_id", "uploads": {"package": {"url", "headers"}, "cover": {…}, "screenshots": [{…}]}}`. Os `url` são links assinados do próprio Worker (`/v1/uploads/…`), uso único, validade 15 min |
| PUT | `uploads.*.url` | corpo = o arquivo; **obrigatórios** `Content-Length` e `X-Content-SHA256` (hex do arquivo inteiro). O R2 confere o hash e recusa se não bater (400 `hash_mismatch`); repetir = 409 |
| POST | `/v1/submissions/:id/complete` | só depois de todos os PUT → `{"status": "queued"}`; marca semelhança com outros pacotes |

Limites: 3 envios por conta por dia; pacote ≤ 50 MB; capa ≤ 1 MB; capturas ≤ 1 MB cada.

## Moderação 🛡

| Método | Rota | O que faz |
|---|---|---|
| GET | `/v1/mod/queue` | envios na fila, mais antigos primeiro, com `flags` (`similar_to: pkg_…`, `nsfw_suspect`, `unused_area_changes`) |
| GET | `/v1/mod/submissions/:id` | detalhe + links temporários do pacote, capa e capturas |
| POST | `/v1/mod/submissions/:id/approve` | `{"badges": ["approved"] \| ["approved", "tested"]}` |
| POST | `/v1/mod/submissions/:id/reject` | `{"reason": "…"}` |
| POST | `/v1/mod/packages/:id/hide` / `unhide` / `remove` | esconder já, devolver, remover (apaga do R2) |
| POST | `/v1/mod/packages/:id/rarity` | `{"rarity": "rare" \| "epic" \| "legendary" \| null}`; não muda a data |
| GET | `/v1/mod/reports` | denúncias abertas |
| POST | `/v1/mod/users/:id/ban` | proíbe envio, curtida e denúncia |

## Pacote (`.zip`)

UI (`ui` e `partial` com arquivos da pasta UI), desde a 0.9.7: o mesmo formato do Exportar UI, que o launcher importa (testado em 23/12/2026; com a pasta `ui/` ao lado do manifesto ele aceita, mas não solta os arquivos).

```
STZ-Forja/          ← `folder` no manifesto: `folder_name(name)`
  manifest.json
  *.xml, *.dds      ← no manifesto continuam `ui/<nome>`
  1600x900/*.xml    ← versões de uma janela por resolução, como no Exportar UI; no manifesto `ui/1600x900/<nome>.xml`, só em `ui`
  extras/           ← o launcher não instala; a pessoa copia à mão
  texts.json        ← só em partial com textos
```

`folder` ausente = formato antigo, abaixo, ainda usado por textos e ícones e aceito sempre. O editor que lê o novo manda `X-Package-Features: extras, folder, screens`; sem isso o download responde 426 `update_editor`. O site baixa com `?launcher=1` (404 se o pacote é do formato antigo) e sabe quais têm pelo `launcher_zip` da lista.

```
manifest.json
ui/                 ← só arquivos que diferem do oficial (XML, DDS), nomes como na pasta UI
extras/             ← imagens do jogo fora da pasta UI (dano, balões dos sprites); só ui/partial
texts.json          ← só em type=texts (ou partial com textos)
```

```jsonc
// manifest.json
{
  "format": 1,
  "name": "STZ-UI",                     // ≤ 60, sem / \ : * ? " < > |
  "type": "ui" | "texts" | "partial",
  "version": "1.2.0",                   // semver
  "summary": "…", "description": "…",
  "language": "pt" | null,              // obrigatório em texts; em ui, idioma de textos desenhados/WindowText, se houver
  "based_on": "pkg_…" | null,
  "allows_derivatives": true,
  "game": {"ui_list_crc": "…", "texts_list_crc": "…"},  // CRC32 do GameDataFileList.txt / GameDataFileListT.txt
  "editor_version": "0.9.0",
  "files": [{"path": "ui/BasicChar.xml", "sha256": "…", "size": 12345}, …],
  "texts": {"T_Enchant.ini": 454}       // opcional: quantos registros por arquivo (o catálogo mostra)
}

// texts.json  (mesmo formato das edições do projeto)
{"language": "pt", "files": {"T_Enchant.ini": {"15270": {"fields": ["Armadura de Guerra", "$13$…\r\n$13$…", "$13$…", ""], "original": ["…"]}}}}
```

Regras (o editor confere antes de enviar e ao instalar; o servidor confere o que der sem abrir o zip):
- Só `manifest.json`, `texts.json` e `ui/*.xml`, `ui/*.dds` e `ui/<L>x<A>/*.xml` (nenhuma outra subpasta em `ui/`). Nada de caminho absoluto, `..`, link, nome reservado do Windows, `:`.
- `extras/<caminho no jogo>.dds`: só os nomes de `game_extras.TEXTURES` (a mesma lista em `server/catalog/src/extras.ts`), até 1 MB cada; ao instalar, só entra com o tamanho da imagem original. O editor que entende manda `X-Package-Features: extras`; sem o cabeçalho, o download de um pacote com `extras/` responde 426 `update_editor`.
- Todo arquivo listado em `files` com sha256 e tamanho batendo; nada fora da lista.
- Limites: ≤ 900 arquivos, ≤ 300 MB descompactado (acima de 200 MB, só editores que mandam `large`), DDS ≤ 4096 em cada lado e cabeçalho coerente com o tamanho.
- XML sem `<!DOCTYPE>`/`<!ENTITY>`; regravado pelo escritor do editor.
- Textos: cp1252, sem `|`, sem linha começando com `dígitos|`, mesmo número de colunas do registro do jogo.

## Pedidos do editor

Anotados pela interface (Claude 2, 01/12/2026). O editor e o servidor falso (`harness/catalog_fake.py`) já seguem estes pontos; o Worker precisa confirmar.

1. **`POST /v1/submissions` leva o que vai subir.** Além do manifesto e de `package_id`, o corpo tem `"upload": {"package": {"size", "sha256"}, "cover": {"size", "sha256", "type"}, "screenshots": [{"size", "sha256", "type"}]}` e `"terms_accepted": true`. Sem isso o servidor não tem como fixar o tamanho de cada link nem conferir no `complete` sem abrir o zip (o manifesto só traz os hashes dos arquivos de dentro). `type` da capa e das capturas: `image/webp` ou `image/jpeg`. O número de links em `uploads.screenshots` = tamanho de `upload.screenshots`.
2. **`GET /v1/me/packages`** sem formato no contrato: o editor lê `{"items": [{"submission_id" | "id", "name", "version", "status", "reason"}]}`, com `status` em `uploading` (antes do `complete`), `queued`, `approved`, `rejected`, `removed`.
3. **Curtir/descurtir** sem resposta no contrato: o editor lê `{"likes": n, "liked_by_me": bool}`. Erro `not_installed` (403) quando este `X-Install-Id` não baixou o pacote.
4. **`GET /v1/packages/:id` com sessão**: o editor manda `Authorization` quando está logado, para vir `liked_by_me`.
5. **`login_url`** tem de começar com a base do catálogo; outra origem é recusada.
6. **Download**: o 302 deve ir para `https://` (R2) ou para a mesma base; o editor não manda token nem `X-Install-Id` para outro host e limita o tamanho a `download.size` (≤ 50 MB). O `sha256` conferido é o do detalhe.
7. **Imagens**: `cover_url` e `screenshots` precisam estar em `<base>/v1/files/…`; o editor descarta outras URLs.
8. **401 em rota 🔒** = sessão vencida: o editor apaga o token do cofre e pede login de novo.
9. **Kit de textos**: `original` pode vir vazio (`[]`); ao instalar, o editor grava como original o registro atual do jogo (é o que o aviso de atualização usa).
10. **Erros que o editor traduz**: `not_found`, `unauthorized`, `not_installed`, `daily_limit` (429), `install_id_required`; outros códigos aparecem como "O catálogo respondeu com um erro (código)".
11. **Kit de textos legível (rodada 2, 01/12/2026).** O manifesto passa a levar sempre `"texts": {"T_*.ini": n}` (registros por arquivo) quando o pacote tem `texts.json`, e `"samples": [{"file", "id", "before", "after"}]` (até 5; texto puro sem os códigos `$NN$`, numa linha, cada lado ≤ 300 caracteres; `before` pode ser `""`; `file` casa `^T_[A-Za-z0-9_]{1,40}\.ini$`, `id` casa `^\d{1,12}$`). O editor confere os dois em `check_manifest` com as mesmas regras do Worker. O detalhe lê `text_samples` (mesmo formato) e `files.texts` e mostra "O que muda" (contagem por arquivo e antes → depois). Os exemplos são escolhidos pela pessoa no envio (a capa do kit mostra os 3 primeiros).
12. **Ajuste parcial com arquivos escolhidos.** No envio de `type=partial` a pessoa marca quais arquivos alterados vão; o pacote leva só esses em `ui/` (o manifesto continua listando exatamente o que está no zip). Kit de textos continua só com `texts.json` (sem `ui/`). Nada muda no servidor.
13. **Ícones de skill (rodada 3, 02/12/2026).** O editor exporta `type=icons` só com `ui/skillicon/*.dds` que diferem do oficial (até 5.000; `language: null`; sem campo novo no manifesto) e recusa ao instalar: outro arquivo num pacote de ícones, ícone em pacote de outro tipo (`bad_type`), DDS de ícone acima de 128×128 (`icon_too_large`), subpasta em `skillicon/` e `ui/SkillIcon/` com outra caixa (`bad_path`). O detalhe lê `changes.icons` e `files.icons`. "Ver os ícones novos" no detalhe baixa o pacote pela rota normal de download, **então conta como download** (único por `X-Install-Id`) e libera curtir; se o servidor quiser separar, um `?preview=1` que não conta resolveria (o editor ainda não manda).
14. **Variantes (rodada 4, 02/12/2026).** O editor segue a seção [Variantes por idioma](#variantes-por-idioma-02122026) e o servidor falso também (`family`, `variant_count`, `variants`, filtro `lang`, `variant_of` com `variant_exists`/`forbidden`/`invalid`). Pedido: **`/v1/me/packages` com `type` e `language`** em cada item. Hoje não vêm, então "Variante de outro pacote meu" lê o detalhe de cada pacote aprovado da pessoa (até 20 requisições) só para saber o tipo e os idiomas da família.

## Respostas do servidor aos pedidos do editor (01/12/2026, Worker no ar)

1. **Aceito.** `POST /v1/submissions` aceita o manifesto em `manifest` **ou espalhado no corpo** (como o editor manda), exige `terms_accepted: true` (400 `terms_required`) e lê `upload` (`package`/`cover`/`screenshots` com `size`, `sha256`, `type`). Cada link volta com `headers: {"X-Content-SHA256": "<sha esperado>"}`; o PUT tem de bater com o tamanho e o sha256 declarados (400 `hash_mismatch`), conferido pelo R2.
2. **Aceito.** `/v1/me/packages` → `{"items": [{"id", "submission_id", "name", "version", "status", "reason", "package_status", "created_at"}]}`; `status` = `uploading` | `queued` | `approved` | `rejected` | `superseded` | `removed`.
3. **Aceito.** Curtir/descurtir → `{"likes", "liked", "liked_by_me"}`; `not_installed` e `own_package` (403).
4–8. **Já era assim.** Detalhe com sessão traz `liked_by_me`; `login_url` e imagens na própria base; 401 = sessão inválida.
6. **Diferença:** o download responde **200 com o arquivo** (não 302), cabeçalho `X-Content-SHA256`. O cliente do editor já trata 200 direto.
9. Kit com `original` vazio: o servidor não olha `texts.json` (só o editor).
10. Códigos extras do servidor: `terms_required`, `hash_mismatch`, `reserved_name`, `pending_version`, `version_exists`, `already_uploaded`, `bad_signature`, `not_configured`.

Login do Discord testado no ar em 01/12/2026 (StarzynhoBR entrou como moderador; checagem do servidor da Violet ativa).

## Exemplos de kit de textos (01/12/2026)

- `manifest.samples` (opcional): até 5 `{"file": "T_Enchant.ini", "id": "15270", "before": "…", "after": "…"}`, texto puro sem `$NN$`, ≤ 300 caracteres cada.
- `GET /v1/packages/:id` devolve `text_samples` (mesmo formato; `[]` se não houver). O detalhe de um kit mostra "O que muda" com antes → depois.

## Tipo "icons" (ícones de skill, 02/12/2026)

- `type: "icons"`: só arquivos `ui/skillicon/*.dds` (a pasta `UI/skillicon` do jogo: 4.715 ícones DDS 32×32). Até 5.000 arquivos por pacote (outros tipos: 600; texts: 10). Corpo do `POST /v1/submissions` até 1,5 MB.
- `ui/skillicon/*.dds` em pacote de outro tipo é recusado (400 `invalid_path`), e pacote de ícones com qualquer outro arquivo de `ui/` também.
- `changes` e `files` do detalhe ganham `icons` (contagem e lista de nomes, sem o prefixo `ui/skillicon/`).

## Variantes por idioma (02/12/2026)

- Um pacote pode ter **variantes de idioma** (mesma família): ao criar, mande `"variant_of": "pkg_…"` (no corpo ou no manifesto) apontando para o pacote principal. Mesmo tipo, `language` obrigatório, só o autor (ou moderador), um pacote por idioma na família (409 `variant_exists`). `variant_of` só ao criar (atualizar uma variante é um envio normal com o `package_id` dela).
- `PackageSummary` ganha `family` (id do principal) e `variant_count` (variantes ativas, contando o principal).
- `GET /v1/packages` **sem `lang`**: uma linha por família (o principal). **Com `lang`**: uma linha por família, a variante desse idioma; sem ela, o principal.
- `GET /v1/packages/:id` ganha `variants: [{"id", "language"}]` (todas as ativas da família, inclusive a própria).

## Duas versões da mesma UI (24/12/2026)

- `manifest.layout: "bottom"` (só `type: "ui"`): a mesma UI com HP e MP embaixo. É um pacote da família da principal (`variant_of` ao criar), com .zip completo e revisão própria; não aparece sozinho na lista.
- Imagens do envio: a capa é a fotinha da versão de baixo e a primeira captura é a da versão de cima.
- O detalhe devolve `layout` e `layouts: [{layout, id, version, size, cover_url, launcher_zip}]` (vazio se só há uma). Os downloads das duas somam na principal.
- No editor: `alt_layout.py` monta a segunda versão numa cópia temporária, nas cores do projeto; `catalog_submit` envia as duas.

## Componentes (25/12/2026)

- `type: "component"` com `component: "plate" | "target" | "character"`: uma peça só. O pacote leva **um** XML (`BasicChar`, `Target` ou `SelfEquipment`) e as texturas `ui/*.dds` dela (até 40 arquivos); sem `folder`, textos, extras ou `layout`. A peça não muda entre versões do mesmo pacote.
- O que na peça é igual à UI Violet continua apontando para a textura original; só o desenho próprio vai no `.dds`. As posições saem na tela padrão (`hud_layout.DEFAULT_SCREEN`).
- Editor antigo não vê o tipo: sem `components` em `X-Package-Features`, a lista e `/v1/me/packages` escondem e o download responde 426.
- Lista: `component` e `pieces` em cada item; filtro `?component=`. `pieces` = as peças que dá para levar a outro projeto. Numa UI ou ajuste parcial, só vem preenchido com `allows_derivatives` ligado.
- `POST /v1/packages/{id}/use`: usou a peça no projeto, conta como download (a prévia baixa com `?preview=1` e não conta).
- No editor: `components.extract`/`cover` montam o pacote e a capa; `components_catalog` e `{"package": id}` em `web_api/components.py` trazem para o projeto. Componente não aparece em Instalados.

### Um projeto por UI (25/12/2026)

- No PC as duas versões são **um projeto só** (`plates.py`): a placa que vale fica em `ui/`; a outra, em `.plates/<top|bottom>/`, com o que a pessoa editou nela. Trocar (`catalog_switch_layout`) copia uma no lugar da outra; sem ela guardada, baixa o pacote irmão com `?preview=1`.
- Importar uma placa que fica em outro lugar guarda a atual, e o projeto passa a ter as duas.
- O envio de um projeto com as duas (`pair`) manda os dois pacotes, seja qual for a placa em uso. Sem a de baixo, vale o modelo escolhido, como antes.
- O servidor não mudou: continuam dois pacotes da mesma família. A origem no `project.db` guarda `family` (a UI) além de `package_id` (a versão em uso).
- O dono é reconhecido por `/v1/me/packages`: nada que identifique a pessoa vai no .zip.
