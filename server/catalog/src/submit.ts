// Envio de pacotes: criação da submissão, upload direto para o R2 pelo Worker, conclusão.

import { requireUser } from "./auth";
import { EXTRA_PATHS, MAX_EXTRA_SIZE } from "./extras";
import { COMPONENTS, Env, HttpError, json, LANGUAGES, LAYOUTS, newId, nowIso, parseJsonColumn, publicUrl, readJson, sign, str, TYPES, User, verifySignature } from "./util";

const DAILY_LIMIT = 3;
const UPLOAD_TTL = 15 * 60;
const LIMITS = { package: 50 * 1024 * 1024, cover: 1024 * 1024, shot: 1024 * 1024 };
const MAX_SCREENSHOTS = 4;
const SHA = /^[0-9a-f]{64}$/;
const FILE_PATH = /^(manifest\.json|texts\.json|ui\/[^/\\:*?"<>|\u0000-\u001f]+\.(xml|dds)|ui\/\d{3,5}x\d{3,5}\/[^/\\:*?"<>|\u0000-\u001f]+\.xml|ui\/skillicon\/[^/\\:*?"<>|\u0000-\u001f]+\.dds)$/i;
const SCREEN_PATH = /^ui\/\d{3,5}x\d{3,5}\//i;
const ICON_PATH = /^ui\/skillicon\/[^/]+\.dds$/i;
// Pacote de ícones pode trocar muitos (são 4.715 ícones de 32×32 no jogo).
const MAX_FILES: Record<string, number> = { ui: 900, partial: 900, texts: 10, icons: 5000, component: 40 };
const RESERVED = /^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i;
const IMAGE_TYPES: Record<string, string> = { "image/webp": "webp", "image/jpeg": "jpg", "image/png": "png" };

interface Uploads {
  package: string | null;           // sha256 depois de subir
  cover: string | null;
  shots: Array<string | null>;
  cover_ext: string;
  shot_exts: string[];
  // Tamanho e sha256 declarados no POST (campo "upload"); o PUT tem de bater com eles.
  expected?: { package?: Expected; cover?: Expected; shots?: Array<Expected | undefined> };
}

interface Expected { sha256: string; size: number }

const TOP_LEVEL_EXTRAS = new Set(["package_id", "upload", "terms_accepted", "cover_type", "screenshot_types", "variant_of"]);

function expectedFile(raw: unknown, field: string, limit: number): Expected & { type?: string } {
  if (!raw || typeof raw !== "object") throw new HttpError(400, "invalid", `upload.${field} inválido.`);
  const { sha256, size, type } = raw as Record<string, unknown>;
  if (typeof sha256 !== "string" || !SHA.test(sha256.toLowerCase())) throw new HttpError(400, "invalid", `upload.${field}.sha256 inválido.`);
  if (typeof size !== "number" || !Number.isInteger(size) || size <= 0) throw new HttpError(400, "invalid", `upload.${field}.size inválido.`);
  if (size > limit) throw new HttpError(413, "too_large", `upload.${field} maior que ${Math.round(limit / 1024 / 1024)} MB.`);
  return { sha256: sha256.toLowerCase(), size, type: typeof type === "string" ? type : undefined };
}

function validateManifest(raw: unknown, user: User) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new HttpError(400, "invalid", "manifest inválido.");
  const m = raw as Record<string, unknown>;
  if (m.format !== 1) throw new HttpError(400, "invalid", "manifest.format deve ser 1.");
  const name = str(m.name, "name", 60, { min: 2 });
  if (/[/\\:*?"<>|]/.test(name)) throw new HttpError(400, "invalid", "Nome com caracteres proibidos.");
  if (user.role !== "moderator" && /\b(oficial|official|stz)\b/i.test(name)) throw new HttpError(400, "reserved_name", "Nome reservado.");
  const type = m.type;
  if (typeof type !== "string" || !(TYPES as readonly string[]).includes(type)) throw new HttpError(400, "invalid", "type inválido.");
  const version = str(m.version, "version", 32);
  if (!/^\d{1,4}\.\d{1,4}\.\d{1,4}(-[0-9a-z.-]{1,20})?$/i.test(version)) throw new HttpError(400, "invalid", "version deve ser semver (1.2.0).");
  const summary = str(m.summary, "summary", 200, { required: false });
  const description = str(m.description, "description", 4000, { required: false });
  let language: string | null = null;
  if (m.language !== null && m.language !== undefined) {
    if (typeof m.language !== "string" || !(LANGUAGES as readonly string[]).includes(m.language)) throw new HttpError(400, "invalid", "language inválido.");
    language = m.language;
  }
  if (type === "texts" && !language) throw new HttpError(400, "invalid", "Kit de textos precisa de language.");
  if (m.folder !== undefined && m.folder !== null) {
    const folder = str(m.folder, "folder", 60);
    if ((type !== "ui" && type !== "partial") || /[/\\:*?"<>|\u0000-\u001f]/.test(folder) || /^\.|[. ]$/.test(folder) || RESERVED.test(folder)) {
      throw new HttpError(400, "invalid", "folder inválido.");
    }
  }
  let layout: string | null = null;
  if (m.layout !== undefined && m.layout !== null) {
    if (type !== "ui" || !(LAYOUTS as readonly unknown[]).includes(m.layout)) throw new HttpError(400, "invalid", "layout inválido.");
    layout = m.layout as string;
  }
  const component = type === "component" ? m.component : null;
  if (type === "component" ? typeof component !== "string" || !Object.hasOwn(COMPONENTS, component) : m.component !== undefined && m.component !== null) {
    throw new HttpError(400, "invalid", "component inválido.");
  }
  const maxFiles = MAX_FILES[type] ?? 600;
  if (!Array.isArray(m.files) || m.files.length === 0 || m.files.length > maxFiles) throw new HttpError(400, "invalid", `files deve ter de 1 a ${maxFiles} itens.`);
  let total = 0;
  const seen = new Set<string>();
  for (const file of m.files) {
    if (!file || typeof file !== "object") throw new HttpError(400, "invalid", "Item de files inválido.");
    const { path, sha256, size } = file as Record<string, unknown>;
    if (typeof path !== "string" || !(FILE_PATH.test(path) || EXTRA_PATHS.has(path)) || path.includes("..")) throw new HttpError(400, "invalid_path", `Caminho não permitido: ${String(path).slice(0, 80)}`);
    const base = path.split("/").pop()!;
    if (RESERVED.test(base) || /[. ]$/.test(base)) throw new HttpError(400, "invalid_path", `Nome reservado: ${base}`);
    const lower = path.toLowerCase();
    if (seen.has(lower)) throw new HttpError(400, "invalid_path", `Arquivo repetido: ${path}`);
    seen.add(lower);
    if (typeof sha256 !== "string" || !SHA.test(sha256)) throw new HttpError(400, "invalid", `sha256 inválido em ${path}`);
    if (typeof size !== "number" || !Number.isInteger(size) || size < 0) throw new HttpError(400, "invalid", `size inválido em ${path}`);
    // Ícones só em pacote de ícones, e pacote de ícones só com ícones.
    if (ICON_PATH.test(path) && type !== "icons") throw new HttpError(400, "invalid_path", "Ícones de skill só vão em pacote do tipo icons.");
    // Versões de uma janela por resolução (ui/1600x900/BasicChar.xml): só numa UI completa.
    if (SCREEN_PATH.test(path) && type !== "ui") throw new HttpError(400, "invalid_path", `Pastas de resolução só numa UI completa: ${path}`);
    if (type === "icons" && path.startsWith("ui/") && !ICON_PATH.test(path)) throw new HttpError(400, "invalid_path", `Pacote de ícones só leva ui/skillicon/*.dds: ${path}`);
    // Imagens de fora da pasta UI: só as da lista, pequenas, e só junto de uma UI.
    if (EXTRA_PATHS.has(path)) {
      if (type !== "ui" && type !== "partial") throw new HttpError(400, "invalid_path", `Só uma UI leva imagens de fora da pasta UI: ${path}`);
      if (size > MAX_EXTRA_SIZE) throw new HttpError(400, "too_large", `Imagem grande demais: ${path}`);
    }
    total += size;
  }
  if (total > 300 * 1024 * 1024) throw new HttpError(400, "too_large", "Pacote passa de 300 MB descompactado.");
  if (type === "component") {
    // Uma peça: só a janela dela e as texturas.
    const others = [...seen].filter((path) => path !== "manifest.json" && !/^ui\/[^/]+\.dds$/.test(path));
    if (others.length !== 1 || others[0] !== `ui/${COMPONENTS[component as string]}`) throw new HttpError(400, "invalid_path", "Um componente leva só o XML da janela dele e as texturas.");
  }
  if (type === "texts" && !seen.has("texts.json")) throw new HttpError(400, "invalid", "Kit de textos precisa de texts.json.");
  if (m.texts !== undefined) {
    if (!m.texts || typeof m.texts !== "object" || Array.isArray(m.texts)) throw new HttpError(400, "invalid", "texts inválido.");
    for (const [file, count] of Object.entries(m.texts as Record<string, unknown>)) {
      if (!/^T_[A-Za-z0-9_]{1,40}\.ini$/.test(file) || typeof count !== "number" || count < 0 || count > 100000) throw new HttpError(400, "invalid", "texts inválido.");
    }
  }
  if (m.based_on !== undefined && m.based_on !== null && (typeof m.based_on !== "string" || !/^pkg_[a-z0-9]{6,20}$/.test(m.based_on))) {
    throw new HttpError(400, "invalid", "based_on inválido.");
  }
  // Exemplos "antes → depois" de um kit de textos (o catálogo mostra no detalhe).
  if (m.samples !== undefined) {
    if (!Array.isArray(m.samples) || m.samples.length > 5) throw new HttpError(400, "invalid", "samples: até 5 itens.");
    for (const sample of m.samples) {
      if (!sample || typeof sample !== "object") throw new HttpError(400, "invalid", "samples inválido.");
      const { file, id, before, after } = sample as Record<string, unknown>;
      if (typeof file !== "string" || !/^T_[A-Za-z0-9_]{1,40}\.ini$/.test(file)) throw new HttpError(400, "invalid", "samples.file inválido.");
      if (typeof id !== "string" || !/^\d{1,12}$/.test(id)) throw new HttpError(400, "invalid", "samples.id inválido.");
      str(before, "samples.before", 300, { required: false });
      str(after, "samples.after", 300);
    }
  }
  return { name, type, version, summary, description, language, layout, component };
}

function slugify(name: string): string {
  const base = name.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return (base || "pacote").slice(0, 40);
}

async function uploadUrl(env: Env, base: string, versionId: string, slot: string, expected?: Expected): Promise<{ url: string; headers: Record<string, string> }> {
  const expires = Math.floor(Date.now() / 1000) + UPLOAD_TTL;
  const signature = await sign(env, `upload:${versionId}:${slot}`, expires);
  return {
    url: `${base}/v1/uploads/${versionId}/${slot}?e=${expires}&t=${signature}`,
    headers: expected ? { "X-Content-SHA256": expected.sha256 } : {},
  };
}

export async function createSubmission(request: Request, env: Env): Promise<Response> {
  const user = await requireUser(request, env);
  const body = await readJson<Record<string, unknown>>(request, 1536 * 1024);
  if (body.terms_accepted !== true) throw new HttpError(400, "terms_required", "Aceite os termos do catálogo para enviar.");
  // O manifesto pode vir em "manifest" ou espalhado no corpo (como o editor manda).
  const manifestRaw = body.manifest !== undefined
    ? body.manifest
    : Object.fromEntries(Object.entries(body).filter(([key]) => !TOP_LEVEL_EXTRAS.has(key)));
  const manifest = validateManifest(manifestRaw, user);

  // "upload": tamanho, sha256 e tipo do que vai subir (contrato, "Pedidos do editor" 1).
  let declared: { package?: Expected; cover?: Expected & { type?: string }; shots: Array<Expected & { type?: string }> } = { shots: [] };
  if (body.upload !== undefined) {
    const upload = body.upload as Record<string, unknown>;
    if (!upload || typeof upload !== "object") throw new HttpError(400, "invalid", "upload inválido.");
    const shots = Array.isArray(upload.screenshots) ? upload.screenshots : [];
    if (shots.length > MAX_SCREENSHOTS) throw new HttpError(400, "invalid", `Até ${MAX_SCREENSHOTS} capturas.`);
    declared = {
      package: expectedFile(upload.package, "package", LIMITS.package),
      cover: expectedFile(upload.cover, "cover", LIMITS.cover),
      shots: shots.map((s, i) => expectedFile(s, `screenshots[${i}]`, LIMITS.shot)),
    };
    body.cover_type = declared.cover?.type ?? body.cover_type;
    body.screenshot_types = declared.shots.map((s) => s.type ?? "image/webp");
  }

  const today = new Date(); today.setUTCHours(0, 0, 0, 0);
  // A outra disposição vai junto da UI: não conta como mais um envio, mas tem o próprio teto.
  const sent = await env.DB.prepare(`SELECT COUNT(*) AS n FROM versions v JOIN packages p ON p.id = v.package_id
     WHERE v.submitted_by = ? AND v.created_at >= ? AND p.layout IS ${manifest.layout ? "NOT " : ""}NULL`)
    .bind(user.id, today.toISOString()).first<{ n: number }>();
  if ((sent?.n ?? 0) >= DAILY_LIMIT && user.role !== "moderator") throw new HttpError(429, "daily_limit", `Limite de ${DAILY_LIMIT} envios por dia.`);

  const coverType = typeof body.cover_type === "string" ? body.cover_type : "image/webp";
  const coverExt = IMAGE_TYPES[coverType];
  if (!coverExt) throw new HttpError(400, "invalid", "cover_type deve ser image/webp, image/jpeg ou image/png.");
  const shotTypes = Array.isArray(body.screenshot_types) ? body.screenshot_types : [];
  if (shotTypes.length > MAX_SCREENSHOTS) throw new HttpError(400, "invalid", `Até ${MAX_SCREENSHOTS} capturas.`);
  const shotExts = shotTypes.map((t) => {
    const ext = typeof t === "string" ? IMAGE_TYPES[t] : undefined;
    if (!ext) throw new HttpError(400, "invalid", "screenshot_types inválido.");
    return ext;
  });

  const now = nowIso();
  let packageId = body.package_id;
  const statements: D1PreparedStatement[] = [];
  // Variante de idioma de outro pacote (mesma família): "variant_of" no corpo ou no manifesto.
  const variantOf = (body.variant_of ?? (manifestRaw as Record<string, unknown>)?.variant_of) as unknown;
  let family: string | null = null;
  if (variantOf !== undefined && variantOf !== null) {
    if (packageId !== null && packageId !== undefined) throw new HttpError(400, "invalid", "variant_of só ao criar um pacote novo.");
    if (typeof variantOf !== "string" || !/^pkg_[a-z0-9]{6,20}$/.test(variantOf)) throw new HttpError(400, "invalid", "variant_of inválido.");
    const parent = await env.DB.prepare("SELECT author_id, status, type, family, layout FROM packages WHERE id = ?").bind(variantOf)
      .first<{ author_id: string; status: string; type: string; family: string | null; layout: string | null }>();
    if (!parent || parent.status === "removed") throw new HttpError(404, "not_found", "Pacote de origem não encontrado.");
    if (parent.author_id !== user.id && user.role !== "moderator") throw new HttpError(403, "forbidden", "Só o autor cria variantes do próprio pacote.");
    if (parent.type !== manifest.type || parent.layout || (!manifest.language && !manifest.layout)) throw new HttpError(400, "invalid", "Variante precisa ser do mesmo tipo e ter idioma.");
    family = parent.family || variantOf;
    if (manifest.layout) {
      const twin = await env.DB.prepare("SELECT 1 FROM packages WHERE family = ? AND layout = ? AND status != 'removed'").bind(family, manifest.layout).first();
      if (twin) throw new HttpError(409, "variant_exists", "Esta UI já tem essa versão.");
    }
    const same = manifest.layout ? null
      : await env.DB.prepare("SELECT 1 FROM packages WHERE family = ? AND language = ? AND layout IS NULL AND status != 'removed'").bind(family, manifest.language).first();
    if (same) throw new HttpError(409, "variant_exists", "Já existe uma variante neste idioma.");
  }
  if (manifest.layout && !family && (packageId === null || packageId === undefined)) {
    throw new HttpError(400, "invalid", "layout só junto de outro pacote (variant_of).");
  }
  if (packageId === null || packageId === undefined) {
    packageId = newId("pkg");
    let slug = slugify(manifest.name);
    const taken = await env.DB.prepare("SELECT slug FROM packages WHERE slug = ? OR slug LIKE ?").bind(slug, `${slug}-%`).all<{ slug: string }>();
    if (taken.results.length) slug = `${slug}-${taken.results.length + 1}`;
    statements.push(env.DB.prepare(
      "INSERT INTO packages (id, slug, name, type, author_id, language, family, layout, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
    ).bind(packageId, slug, manifest.name, manifest.type, user.id, manifest.language, family ?? packageId, manifest.layout, now, now));
  } else {
    if (typeof packageId !== "string") throw new HttpError(400, "invalid", "package_id inválido.");
    const owner = await env.DB.prepare("SELECT author_id, status, type, layout FROM packages WHERE id = ?").bind(packageId)
      .first<{ author_id: string; status: string; type: string; layout: string | null }>();
    if (!owner || owner.status === "removed") throw new HttpError(404, "not_found", "Pacote não encontrado.");
    if (owner.author_id !== user.id && user.role !== "moderator") throw new HttpError(403, "forbidden", "Este pacote é de outra pessoa.");
    if ((owner.layout ?? null) !== manifest.layout) throw new HttpError(400, "invalid", "A disposição do pacote não pode mudar.");
    if (owner.type !== manifest.type) throw new HttpError(400, "invalid", "O tipo do pacote não pode mudar.");
    if (manifest.component) {
      const current = await env.DB.prepare("SELECT json_extract(manifest, '$.component') AS component FROM versions WHERE package_id = ? ORDER BY created_at DESC LIMIT 1")
        .bind(packageId).first<{ component: string | null }>();
      if (current && current.component !== manifest.component) throw new HttpError(400, "invalid", "A peça do pacote não pode mudar.");
    }
    const pending = await env.DB.prepare("SELECT 1 FROM versions WHERE package_id = ? AND status IN ('uploading', 'queued')").bind(packageId).first();
    if (pending) throw new HttpError(409, "pending_version", "Já existe uma versão aguardando revisão.");
    const dup = await env.DB.prepare("SELECT 1 FROM versions WHERE package_id = ? AND version = ?").bind(packageId, manifest.version).first();
    if (dup) throw new HttpError(409, "version_exists", "Essa versão já foi enviada.");
  }

  const versionId = newId("ver");
  const prefix = `pkg/${packageId}/${versionId}`;
  const uploads: Uploads = {
    package: null, cover: null, shots: shotExts.map(() => null), cover_ext: coverExt, shot_exts: shotExts,
    expected: {
      package: declared.package && { sha256: declared.package.sha256, size: declared.package.size },
      cover: declared.cover && { sha256: declared.cover.sha256, size: declared.cover.size },
      shots: declared.shots.map((s) => ({ sha256: s.sha256, size: s.size })),
    },
  };
  statements.push(env.DB.prepare(
    `INSERT INTO versions (id, package_id, version, manifest, name, summary, description, sha256, size, package_key, cover_key, screenshot_keys, uploads, submitted_by, created_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, '', 0, ?, ?, ?, ?, ?, ?)`,
  ).bind(
    versionId, packageId, manifest.version, JSON.stringify(manifestRaw), manifest.name, manifest.summary, manifest.description,
    `${prefix}/package.zip`, `${prefix}/cover.${coverExt}`, JSON.stringify(shotExts.map((ext, i) => `${prefix}/shot${i}.${ext}`)),
    JSON.stringify(uploads), user.id, now,
  ));
  await env.DB.batch(statements);

  const base = publicUrl(env, request);
  return json({
    submission_id: versionId,
    package_id: packageId,
    uploads: {
      package: await uploadUrl(env, base, versionId, "package", uploads.expected?.package),
      cover: await uploadUrl(env, base, versionId, "cover", uploads.expected?.cover),
      screenshots: await Promise.all(shotExts.map((_, i) => uploadUrl(env, base, versionId, `shot${i}`, uploads.expected?.shots?.[i]))),
    },
    notes: "PUT com o corpo do arquivo e o cabeçalho X-Content-SHA256 (hex do arquivo inteiro); Content-Length obrigatório.",
  }, 201);
}

/** PUT /v1/uploads/:version/:slot — link assinado, uso único; o R2 confere o sha256. */
export async function receiveUpload(request: Request, env: Env, versionId: string, slot: string): Promise<Response> {
  const url = new URL(request.url);
  if (!(await verifySignature(env, `upload:${versionId}:${slot}`, url.searchParams.get("e"), url.searchParams.get("t")))) {
    throw new HttpError(403, "bad_signature", "Link de envio inválido ou expirado.");
  }
  const row = await env.DB.prepare("SELECT status, uploads, package_key, cover_key, screenshot_keys FROM versions WHERE id = ?").bind(versionId)
    .first<{ status: string; uploads: string; package_key: string; cover_key: string; screenshot_keys: string }>();
  if (!row || row.status !== "uploading") throw new HttpError(409, "closed", "Esta submissão não aceita mais arquivos.");
  const uploads = parseJsonColumn<Uploads>(row.uploads, { package: null, cover: null, shots: [], cover_ext: "webp", shot_exts: [] });

  let key: string; let limit: number; let contentType: string;
  const shot = /^shot(\d)$/.exec(slot);
  if (slot === "package") {
    if (uploads.package) throw new HttpError(409, "already_uploaded", "Já enviado.");
    key = row.package_key; limit = LIMITS.package; contentType = "application/zip";
  } else if (slot === "cover") {
    if (uploads.cover) throw new HttpError(409, "already_uploaded", "Já enviado.");
    key = row.cover_key; limit = LIMITS.cover; contentType = Object.keys(IMAGE_TYPES).find((t) => IMAGE_TYPES[t] === uploads.cover_ext)!;
  } else if (shot && Number(shot[1]) < uploads.shots.length) {
    const index = Number(shot[1]);
    if (uploads.shots[index]) throw new HttpError(409, "already_uploaded", "Já enviado.");
    key = parseJsonColumn<string[]>(row.screenshot_keys, [])[index]; limit = LIMITS.shot;
    contentType = Object.keys(IMAGE_TYPES).find((t) => IMAGE_TYPES[t] === uploads.shot_exts[index])!;
  } else {
    throw new HttpError(404, "not_found", "Destino de envio desconhecido.");
  }

  const length = Number(request.headers.get("content-length") || "");
  if (!Number.isInteger(length) || length <= 0) throw new HttpError(411, "length_required", "Content-Length obrigatório.");
  if (length > limit) throw new HttpError(413, "too_large", `Arquivo maior que ${Math.round(limit / 1024 / 1024)} MB.`);
  const expected = slot === "package" ? uploads.expected?.package : slot === "cover" ? uploads.expected?.cover : uploads.expected?.shots?.[Number(shot?.[1])];
  const sha = (request.headers.get("x-content-sha256") || expected?.sha256 || "").toLowerCase();
  if (!SHA.test(sha)) throw new HttpError(400, "invalid", "Cabeçalho X-Content-SHA256 obrigatório.");
  if (expected && (sha !== expected.sha256 || length !== expected.size)) {
    throw new HttpError(400, "hash_mismatch", "O arquivo não bate com o tamanho/sha256 declarados no envio.");
  }
  if (!request.body) throw new HttpError(400, "invalid", "Corpo vazio.");

  try {
    await env.BUCKET.put(key, request.body, { sha256: sha, httpMetadata: { contentType } });
  } catch {
    throw new HttpError(400, "hash_mismatch", "O arquivo não bate com o X-Content-SHA256 informado.");
  }
  if (slot === "package") uploads.package = sha;
  else if (slot === "cover") uploads.cover = sha;
  else uploads.shots[Number(shot![1])] = sha;
  const updates = [env.DB.prepare("UPDATE versions SET uploads = ? WHERE id = ?").bind(JSON.stringify(uploads), versionId)];
  if (slot === "package") updates.push(env.DB.prepare("UPDATE versions SET sha256 = ?, size = ? WHERE id = ?").bind(sha, length, versionId));
  await env.DB.batch(updates);
  return json({ ok: true });
}

export async function completeSubmission(request: Request, env: Env, versionId: string): Promise<Response> {
  const user = await requireUser(request, env);
  const row = await env.DB.prepare("SELECT package_id, submitted_by, status, uploads, manifest FROM versions WHERE id = ?").bind(versionId)
    .first<{ package_id: string; submitted_by: string; status: string; uploads: string; manifest: string }>();
  if (!row || row.submitted_by !== user.id) throw new HttpError(404, "not_found", "Submissão não encontrada.");
  if (row.status !== "uploading") return json({ status: row.status });
  const uploads = parseJsonColumn<Uploads>(row.uploads, { package: null, cover: null, shots: [], cover_ext: "webp", shot_exts: [] });
  if (!uploads.package || !uploads.cover || uploads.shots.some((s) => !s)) throw new HttpError(409, "missing_uploads", "Ainda falta enviar arquivos.");

  const flags = await similarityFlags(env, row.package_id, user.id, row.manifest);
  await env.DB.prepare("UPDATE versions SET status = 'queued', flags = ? WHERE id = ?").bind(JSON.stringify(flags), versionId).run();
  return json({ status: "queued" });
}

/** Marca o envio se ≥80% dos arquivos da UI forem iguais aos de um pacote de outro autor. */
async function similarityFlags(env: Env, packageId: string, authorId: string, manifestText: string): Promise<string[]> {
  const mine = new Set(
    (parseJsonColumn<{ files?: Array<{ path: string; sha256: string }> }>(manifestText, {}).files ?? [])
      .filter((f) => f.path.toLowerCase().startsWith("ui/")).map((f) => f.sha256),
  );
  if (mine.size === 0) return [];
  const others = await env.DB.prepare(
    `SELECT p.id, v.manifest FROM packages p JOIN versions v ON v.id = p.current_version_id
      WHERE p.status IN ('active', 'hidden') AND p.author_id != ? AND p.id != ?`,
  ).bind(authorId, packageId).all<{ id: string; manifest: string }>();
  const flags: string[] = [];
  for (const other of others.results) {
    const files = parseJsonColumn<{ files?: Array<{ path: string; sha256: string }> }>(other.manifest, {}).files ?? [];
    let same = 0;
    for (const f of files) if (f.path.toLowerCase().startsWith("ui/") && mine.has(f.sha256)) same++;
    if (same / mine.size >= 0.8) flags.push(`similar_to:${other.id}`);
  }
  return flags;
}
