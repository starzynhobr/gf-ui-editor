// Teste de ponta a ponta contra o Worker local (wrangler dev) ou outro, sem Discord:
//   node scripts/smoke.mjs http://127.0.0.1:8787 <token_autor> <token_moderador> <token_outro>
// Os tokens vêm de scripts/seed-local.mjs (só banco local).
import { createHash, randomUUID } from "node:crypto";

const [base, author, moderator, other] = process.argv.slice(2);
const install = randomUUID();
let failures = 0;

function sha(buf) { return createHash("sha256").update(buf).digest("hex"); }
async function call(method, path, { token, body, headers = {}, raw } = {}) {
  const res = await fetch(base + path, {
    method,
    headers: { "x-install-id": install, ...(token ? { authorization: `Bearer ${token}` } : {}), ...(body ? { "content-type": "application/json" } : {}), ...headers },
    body: raw ?? (body ? JSON.stringify(body) : undefined),
    redirect: "manual",
  });
  const type = res.headers.get("content-type") || "";
  return { status: res.status, data: type.includes("json") ? await res.json() : await res.arrayBuffer(), headers: res.headers };
}
function check(name, ok, extra = "") {
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${extra ? " — " + extra : ""}`);
  if (!ok) failures++;
}

const zip = Buffer.from("PK\u0003\u0004 fake zip for smoke test " + Date.now());
const cover = Buffer.from("RIFF0000WEBPVP8 fake cover");
const manifest = {
  format: 1, name: "Teste Smoke", folder: "Teste-Smoke", type: "ui", version: "1.0.0", summary: "Pacote de teste do smoke.", description: "", language: null,
  based_on: null, allows_derivatives: true, game: { ui_list_crc: "ABCDEF01", texts_list_crc: "12345678" },
  samples: [{ file: "T_Enchant.ini", id: "15270", before: "Antes", after: "Depois" }],
  files: [{ path: "manifest.json", sha256: "0".repeat(64), size: 10 }, { path: "ui/BasicChar.xml", sha256: "a".repeat(64), size: 100 },
    { path: "ui/1600x900/BasicChar.xml", sha256: "d".repeat(64), size: 1200 },
    { path: "extras/effect/texture/miss.dds", sha256: "e".repeat(64), size: 65664 }],
};

check("health", (await call("GET", "/v1/health")).status === 200);
check("sem login não envia", (await call("POST", "/v1/submissions", { body: { manifest } })).status === 401);
check("caminho malicioso recusado", (await call("POST", "/v1/submissions", { token: author, body: { terms_accepted: true, manifest: { ...manifest, files: [{ path: "ui/../x.dll", sha256: "a".repeat(64), size: 1 }] } } })).status === 400);
check("nome reservado recusado", (await call("POST", "/v1/submissions", { token: author, body: { terms_accepted: true, manifest: { ...manifest, name: "UI Oficial" } } })).status === 400);

check("pacote de ícones com XML recusado", (await call("POST", "/v1/submissions", { token: author, body: { terms_accepted: true, manifest: { ...manifest, type: "icons" } } })).status === 400);
check("ícone fora de pacote de ícones recusado", (await call("POST", "/v1/submissions", { token: author, body: { terms_accepted: true, manifest: { ...manifest, files: [{ path: "ui/skillicon/E00001.dds", sha256: "c".repeat(64), size: 4224 }] } } })).status === 400);
const extra = (path, size = 65664) => ({ path, sha256: "d".repeat(64), size });
const refusesExtra = async (files, type = "ui") => (await call("POST", "/v1/submissions", { token: author, body: { terms_accepted: true, manifest: { ...manifest, type, files } } })).status === 400;
check("textura em pasta de resolução recusada", await refusesExtra([...manifest.files, extra("ui/1600x900/Main.dds")]));
check("outra subpasta recusada", await refusesExtra([...manifest.files, extra("ui/telas/BasicChar.xml")]));
check("imagem de fora desconhecida recusada", await refusesExtra([...manifest.files, extra("extras/effect/texture/outra.dds")]));
check("imagem de fora em outra pasta recusada", await refusesExtra([...manifest.files, extra("extras/monster/texture/M90702.dds")]));
check("imagem de fora grande demais recusada", await refusesExtra([...manifest.files, extra("extras/effect/texture/miss.dds", 3 * 1024 * 1024)]));
check("imagem de fora em pacote de ícones recusada", await refusesExtra([extra("extras/effect/texture/miss.dds")], "icons"));
check("sem aceitar os termos recusado", (await call("POST", "/v1/submissions", { token: author, body: { manifest, package_id: null } })).status === 400);
// Formato do editor: manifesto espalhado no corpo + "upload" com tamanho/sha256.
const created = await call("POST", "/v1/submissions", { token: author, body: {
  ...manifest, package_id: null, terms_accepted: true,
  upload: { package: { size: zip.length, sha256: sha(zip) }, cover: { size: cover.length, sha256: sha(cover), type: "image/webp" }, screenshots: [] },
} });
check("cria submissão", created.status === 201, JSON.stringify(created.data).slice(0, 200));
const { submission_id: sub, package_id: pkg, uploads } = created.data;
const rel = (u) => u.replace(/^https?:\/\/[^/]+/, "");

check("upload com hash errado recusado", (await call("PUT", rel(uploads.package.url), { raw: zip, headers: { "x-content-sha256": "b".repeat(64), "content-type": "application/zip" } })).status === 400);
check("link traz o sha256 esperado", uploads.package.headers["X-Content-SHA256"] === sha(zip));
check("upload do pacote (só com os headers do link)", (await call("PUT", rel(uploads.package.url), { raw: zip, headers: { ...uploads.package.headers, "content-type": "application/zip" } })).status === 200);
check("upload repetido recusado", (await call("PUT", rel(uploads.package.url), { raw: zip, headers: { "x-content-sha256": sha(zip) } })).status === 409);
check("link adulterado recusado", (await call("PUT", rel(uploads.cover.url).replace(/t=[^&]+/, "t=xxxx"), { raw: cover, headers: { "x-content-sha256": sha(cover) } })).status === 403);
check("concluir sem capa recusado", (await call("POST", `/v1/submissions/${sub}/complete`, { token: author })).status === 409);
check("upload da capa", (await call("PUT", rel(uploads.cover.url), { raw: cover, headers: { "x-content-sha256": sha(cover) } })).status === 200);
check("outro usuário não conclui", (await call("POST", `/v1/submissions/${sub}/complete`, { token: other })).status === 404);
check("concluir", (await call("POST", `/v1/submissions/${sub}/complete`, { token: author })).data.status === "queued");

check("na fila não aparece no catálogo", !(await call("GET", "/v1/packages")).data.items.some((p) => p.id === pkg));
check("capa da fila não é pública", (await call("GET", `/v1/files/pkg/${pkg}/${sub}/cover.webp`)).status === 404);
check("usuário comum não modera", (await call("GET", "/v1/mod/queue", { token: other })).status === 403);
const queue = await call("GET", "/v1/mod/queue", { token: moderator });
check("moderador vê a fila", queue.data.items?.some((i) => i.id === sub));
const detail = await call("GET", `/v1/mod/submissions/${sub}`, { token: moderator });
check("moderador baixa pelo link assinado", (await call("GET", rel(detail.data.links.package))).status === 200);
check("aprovar", (await call("POST", `/v1/mod/submissions/${sub}/approve`, { token: moderator, body: { badges: ["approved"] } })).status === 200);

// Variante em inglês do mesmo pacote (família).
const textsZip = Buffer.from("PK fake texts en " + Date.now());
const variantManifest = { ...manifest, type: "ui", language: "en", name: "Teste Smoke EN" };
const v = await call("POST", "/v1/submissions", { token: author, body: { ...variantManifest, package_id: null, variant_of: pkg, terms_accepted: true,
  upload: { package: { size: textsZip.length, sha256: sha(textsZip) }, cover: { size: cover.length, sha256: sha(cover), type: "image/webp" }, screenshots: [] } } });
check("cria variante", v.status === 201, JSON.stringify(v.data).slice(0, 160));
await call("PUT", rel(v.data.uploads.package.url), { raw: textsZip, headers: { ...v.data.uploads.package.headers } });
await call("PUT", rel(v.data.uploads.cover.url), { raw: cover, headers: { ...v.data.uploads.cover.headers } });
await call("POST", `/v1/submissions/${v.data.submission_id}/complete`, { token: author });
await call("POST", `/v1/mod/submissions/${v.data.submission_id}/approve`, { token: moderator, body: { badges: ["approved"] } });
check("variante repetida no mesmo idioma recusada", (await call("POST", "/v1/submissions", { token: author, body: { ...variantManifest, package_id: null, variant_of: pkg, terms_accepted: true } })).status === 409);

// Outra disposição da mesma UI (HP e MP embaixo): pacote da família, fora da lista, escolhido no detalhe.
const low = { ...manifest, layout: "bottom", folder: "Teste-Smoke-embaixo" };
const lowBody = (extraBody = {}) => ({ ...low, package_id: null, variant_of: pkg, terms_accepted: true, upload: { package: { size: zip.length, sha256: sha(zip) }, cover: { size: cover.length, sha256: sha(cover), type: "image/webp" }, screenshots: [{ size: cover.length, sha256: sha(cover), type: "image/webp" }] }, ...extraBody });
check("disposição sem a UI principal recusada", (await call("POST", "/v1/submissions", { token: author, body: lowBody({ variant_of: undefined }) })).status === 400);
check("disposição desconhecida recusada", (await call("POST", "/v1/submissions", { token: author, body: lowBody({ layout: "lado" }) })).status === 400);
check("disposição de UI alheia recusada", (await call("POST", "/v1/submissions", { token: other, body: lowBody() })).status === 403);
const lo = await call("POST", "/v1/submissions", { token: author, body: lowBody() });
check("cria a disposição embaixo", lo.status === 201, JSON.stringify(lo.data).slice(0, 160));
await call("PUT", rel(lo.data.uploads.package.url), { raw: zip, headers: { ...lo.data.uploads.package.headers } });
await call("PUT", rel(lo.data.uploads.cover.url), { raw: cover, headers: { ...lo.data.uploads.cover.headers } });
await call("PUT", rel(lo.data.uploads.screenshots[0].url), { raw: cover, headers: { ...lo.data.uploads.screenshots[0].headers } });
await call("POST", `/v1/submissions/${lo.data.submission_id}/complete`, { token: author });
check("sem aprovação não aparece no detalhe", (await call("GET", `/v1/packages/${pkg}`)).data.layouts.length === 0);
await call("POST", `/v1/mod/submissions/${lo.data.submission_id}/approve`, { token: moderator, body: { badges: ["approved"] } });
check("disposição repetida recusada", (await call("POST", "/v1/submissions", { token: author, body: lowBody() })).status === 409);
const both = (await call("GET", `/v1/packages/${pkg}`)).data;
check("detalhe mostra as duas", both.layouts.map((x) => x.layout).join() === "top,bottom" && both.layouts[1].id === lo.data.package_id && both.layout === "top", JSON.stringify(both.layouts));
check("cada disposição com a sua fotinha", /shot0\.webp$/.test(both.layouts[0].cover_url) && /cover\.webp$/.test(both.layouts[1].cover_url), JSON.stringify(both.layouts));
check("a disposição não entra na lista", !(await call("GET", "/v1/packages")).data.items.some((x) => x.id === lo.data.package_id) && !(await call("GET", "/v1/packages?lang=en")).data.items.some((x) => x.id === lo.data.package_id));
const lowBefore = both.stats.downloads;
check("a disposição tem .zip próprio", (await call("GET", `/v1/packages/${lo.data.package_id}/download`, { headers: { "x-package-features": "extras, folder, screens" } })).status === 200);
check("o download dela conta na UI principal", (await call("GET", `/v1/packages/${pkg}`)).data.stats.downloads === lowBefore + 1);
const plain = (await call("GET", "/v1/packages")).data.items.filter((p) => p.family === pkg);
check("sem idioma: uma linha por família", plain.length === 1 && plain[0].id === pkg && plain[0].variant_count === 2);
const en = (await call("GET", "/v1/packages?lang=en")).data.items.filter((p) => p.family === pkg);
check("lang=en mostra a variante em inglês", en.length === 1 && en[0].id === v.data.package_id);
const es = (await call("GET", "/v1/packages?lang=es")).data.items.filter((p) => p.family === pkg);
check("lang sem variante mostra o principal", es.length === 1 && es[0].id === pkg);
check("detalhe lista as variantes", (await call("GET", `/v1/packages/${pkg}`)).data.variants?.length === 2);
const list = await call("GET", "/v1/packages?sort=trending");
check("aprovado aparece", list.data.items.some((p) => p.id === pkg));
const pd = await call("GET", `/v1/packages/${pkg}`);
check("detalhe", pd.status === 200 && pd.data.text_samples?.[0]?.after === "Depois" && pd.data.download.sha256 === sha(zip), JSON.stringify(pd.data.changes));
check("capa pública", (await call("GET", `/v1/files/pkg/${pkg}/${sub}/cover.webp`)).status === 200);
check("autor não curte o próprio", (await call("POST", `/v1/packages/${pkg}/like`, { token: author })).status === 403);
check("curtir sem instalar recusado", (await call("POST", `/v1/packages/${pkg}/like`, { token: other })).status === 403);
const old = await call("GET", `/v1/packages/${pkg}/download`);
check("editor antigo é avisado para atualizar", old.status === 426 && old.data.error?.code === "update_editor", JSON.stringify(old.data));
check("detalhe lista as imagens de fora", pd.data.files.extras?.[0] === "extras/effect/texture/miss.dds" && pd.data.changes.extras === 1 && pd.data.changes.dds === 0);
check("editor sem as pastas de resolução também", (await call("GET", `/v1/packages/${pkg}/download`, { headers: { "x-package-features": "extras, folder" } })).status === 426);
check("editor sem o formato do launcher também", (await call("GET", `/v1/packages/${pkg}/download`, { headers: { "x-package-features": "extras" } })).status === 426);
const site = await call("GET", `/v1/packages/${pkg}/download?launcher=1`, { headers: { "x-install-id": "" } });
check("site baixa o .zip do launcher com o nome da UI", site.status === 200 && sha(Buffer.from(site.data)) === sha(zip) && site.headers.get("content-disposition") === 'attachment; filename="Teste-Smoke.zip"');
check("lista diz que tem .zip do launcher", pd.data.launcher_zip === true);
const badFolder = async (folder, type = "ui") => (await call("POST", "/v1/submissions", { token: author, body: { terms_accepted: true, manifest: { ...manifest, type, folder } } })).status === 400;
check("pasta perigosa recusada", (await badFolder("..")) && (await badFolder("a/b")) && (await badFolder("NUL")) && (await badFolder("x.")));
const dl = await call("GET", `/v1/packages/${pkg}/download`, { headers: { "x-package-features": "extras, folder, screens" } });
check("download confere hash", dl.status === 200 && sha(Buffer.from(dl.data)) === sha(zip));
const liked = (await call("POST", `/v1/packages/${pkg}/like`, { token: other })).data;
check("curtir depois de instalar", liked.likes === 1 && liked.liked_by_me === true);
check("me/packages traz submission_id", (await call("GET", "/v1/me/packages", { token: author })).data.items?.some((i) => i.submission_id === sub));
check("conta 1 download", (await call("GET", `/v1/packages/${pkg}`)).data.stats.downloads === 1);
const up = await call("POST", "/v1/updates", { body: { installed: [{ id: pkg, version: "0.9.0" }, { id: "pkg_naoexiste", version: "1.0.0" }] } });
check("updates", up.data.updates?.[0]?.version === "1.0.0" && up.data.removed?.includes("pkg_naoexiste"));
check("denúncia imprópria esconde", (await call("POST", `/v1/packages/${pkg}/report`, { token: other, body: { category: "inappropriate", text: "teste" } })).status === 200
  && (await call("GET", `/v1/packages/${pkg}`)).status === 404);
check("moderador devolve", (await call("POST", `/v1/mod/packages/${pkg}/unhide`, { token: moderator })).status === 200
  && (await call("GET", `/v1/packages/${pkg}`)).status === 200);
// Raridade: só a moderação dá, sai num campo próprio e sobrevive a uma versão nova.
const rarity = (value, token = moderator) => call("POST", `/v1/mod/packages/${pkg}/rarity`, { token, body: { rarity: value } });
const listed = async () => (await call("GET", "/v1/packages")).data.items.find((p) => p.id === pkg);
const before = await listed();
check("sem raridade no começo", before.rarity === null);
check("usuário comum não dá raridade", (await rarity("epic", author)).status === 403);
check("raridade desconhecida recusada", (await rarity("mythic")).status === 400);
check("moderador dá raridade", (await rarity("epic")).status === 200 && (await rarity("legendary")).status === 200);
const rare = await listed();
check("raridade fora dos selos e sem mexer na data", rare.rarity === "legendary" && rare.badges.join() === "approved" && rare.updated_at === before.updated_at);
const zip2 = Buffer.from("PK fake v2 " + Date.now());
const next = await call("POST", "/v1/submissions", { token: moderator, body: { ...manifest, version: "1.0.1", package_id: pkg, terms_accepted: true,
  upload: { package: { size: zip2.length, sha256: sha(zip2) }, cover: { size: cover.length, sha256: sha(cover), type: "image/webp" }, screenshots: [] } } });
await call("PUT", rel(next.data.uploads.package.url), { raw: zip2, headers: { ...next.data.uploads.package.headers } });
await call("PUT", rel(next.data.uploads.cover.url), { raw: cover, headers: { ...next.data.uploads.cover.headers } });
await call("POST", `/v1/submissions/${next.data.submission_id}/complete`, { token: moderator });
await call("POST", `/v1/mod/submissions/${next.data.submission_id}/approve`, { token: moderator, body: { badges: ["approved"] } });
const kept = await listed();
check("versão nova mantém a raridade", kept.version === "1.0.1" && kept.rarity === "legendary");
check("tirar a raridade", (await rarity(null)).status === 200 && (await listed()).rarity === null);

// Componente: uma peça só, escondida dos editores que não conhecem o tipo.
const knows = { "x-package-features": "extras, folder, screens, large, components" };
const file = (path) => ({ path, sha256: "b".repeat(64), size: 500 });
const { folder: _folder, samples: _samples, ...bare } = manifest;
const piece = { ...bare, name: "Peca Smoke", type: "component", component: "plate", files: [file("ui/BasicChar.xml"), file("ui/comp-basicchar-x.dds")] };
const sendPiece = (body) => call("POST", "/v1/submissions", { token: moderator, body: { ...body, terms_accepted: true,
  upload: { package: { size: zip.length, sha256: sha(zip) }, cover: { size: cover.length, sha256: sha(cover), type: "image/webp" }, screenshots: [] } } });
check("peça desconhecida recusada", (await sendPiece({ ...piece, component: "mochila" })).status === 400 && (await sendPiece({ ...piece, component: undefined })).status === 400);
check("peça com outra janela recusada", (await sendPiece({ ...piece, files: [file("ui/Target.xml")] })).status === 400
  && (await sendPiece({ ...piece, files: [...piece.files, file("ui/Target.xml")] })).status === 400
  && (await sendPiece({ ...piece, files: [...piece.files, file("extras/effect/texture/miss.dds")] })).status === 400);
check("component só no tipo dele", (await sendPiece({ ...piece, type: "ui" })).status === 400);
const sentPiece = await sendPiece(piece);
check("envia a peça", sentPiece.status === 201, JSON.stringify(sentPiece.data).slice(0, 160));
const { submission_id: pieceSub, package_id: pieceId, uploads: pieceUp } = sentPiece.data;
await call("PUT", rel(pieceUp.package.url), { raw: zip, headers: { ...pieceUp.package.headers } });
await call("PUT", rel(pieceUp.cover.url), { raw: cover, headers: { ...pieceUp.cover.headers } });
await call("POST", `/v1/submissions/${pieceSub}/complete`, { token: moderator });
check("aprova a peça", (await call("POST", `/v1/mod/submissions/${pieceSub}/approve`, { token: moderator, body: { badges: ["approved"] } })).status === 200);
const seen = async (query, headers) => (await call("GET", `/v1/packages${query}`, { headers })).data.items;
check("editor antigo não vê a peça", !(await seen("", {})).some((p) => p.id === pieceId) && !(await seen("?type=component", {})).length);
const shown = (await seen("", knows)).find((p) => p.id === pieceId);
check("editor novo vê a peça", shown?.component === "plate" && shown.pieces.join() === "plate");
check("filtro por peça", (await seen("?type=component&component=plate", knows)).length === 1 && (await seen("?type=component&component=target", knows)).length === 0
  && (await call("GET", "/v1/packages?component=x", { headers: knows })).status === 400);
check("UI diz que peças empresta", (await seen("", knows)).find((p) => p.id === pkg)?.pieces.join() === "plate");
check("editor antigo não baixa a peça", (await call("GET", `/v1/packages/${pieceId}/download`, { headers: { "x-package-features": "extras, folder, screens, large" } })).status === 426);
check("prévia da peça não conta", (await call("GET", `/v1/packages/${pieceId}/download?preview=1`, { headers: knows })).status === 200
  && (await call("GET", `/v1/packages/${pieceId}`)).data.stats.downloads === 0);
check("usar a peça conta uma vez", (await call("POST", `/v1/packages/${pieceId}/use`, { body: {} })).status === 200 && (await call("POST", `/v1/packages/${pieceId}/use`, { body: {} })).status === 200
  && (await call("GET", `/v1/packages/${pieceId}`)).data.stats.downloads === 1);
check("peça não troca numa versão nova", (await sendPiece({ ...piece, version: "1.0.1", package_id: pieceId, component: "target", files: [file("ui/Target.xml")] })).status === 400);
check("meus envios: editor antigo não vê a peça", !(await call("GET", "/v1/me/packages", { token: moderator })).data.items.some((i) => i.id === pieceId)
  && (await call("GET", "/v1/me/packages", { token: moderator, headers: knows })).data.items.some((i) => i.id === pieceId));

check("remover", (await call("POST", `/v1/mod/packages/${pkg}/remove`, { token: moderator })).status === 200
  && (await call("GET", `/v1/packages/${pkg}`)).status === 404);
const up2 = await call("POST", "/v1/updates", { body: { installed: [{ id: pkg, version: "1.0.0" }] } });
check("removido avisado em updates", up2.data.removed?.includes(pkg));

console.log(failures ? `\n${failures} falha(s)` : "\ntudo ok");
process.exit(failures ? 1 : 0);
