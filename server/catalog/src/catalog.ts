// Rotas públicas e de usuário do catálogo (contrato: vault/catalogo-api.md).

import { currentUser, requireUser } from "./auth";
import { extraPaths, understands } from "./extras";
import { COMPONENTS, Env, HttpError, installId, json, LANGUAGES, newId, nowIso, parseJsonColumn, publicUrl, RARITIES, readJson, str, TYPES, verifySignature } from "./util";

const PAGE_SIZE = 24;

interface Row {
  id: string; slug: string; name: string; type: string; language: string | null; badges: string; status: string;
  family: string; layout: string | null; variant_count: number;
  author_id: string; author_name: string;
  version_id: string; version: string; summary: string; description: string; manifest: string;
  sha256: string; size: number; cover_key: string; screenshot_keys: string; updated_at: string;
  downloads: number; downloads_30d: number; likes: number;
}

// Quem baixou a UI ou uma outra disposição dela (HP e MP embaixo) conta uma vez, na UI.
const OWN = "(i.package_id = p.id OR i.package_id IN (SELECT o.id FROM packages o WHERE o.family = p.id AND o.layout IS NOT NULL))";

const SELECT = `
  SELECT p.id, p.slug, p.type, p.language, p.badges, p.status, p.author_id, p.updated_at, COALESCE(p.family, p.id) AS family, p.layout,
         (SELECT COUNT(*) FROM packages f WHERE COALESCE(f.family, f.id) = COALESCE(p.family, p.id) AND f.layout IS NULL AND f.status = 'active') AS variant_count,
         u.name AS author_name,
         v.id AS version_id, v.version, v.name, v.summary, v.description, v.manifest, v.sha256, v.size,
         v.cover_key, v.screenshot_keys,
         (SELECT COUNT(DISTINCT i.install_id) FROM installs i WHERE ${OWN}) AS downloads,
         (SELECT COUNT(DISTINCT i.install_id) FROM installs i WHERE ${OWN} AND i.created_at > ?) AS downloads_30d,
         (SELECT COUNT(*) FROM likes l WHERE l.package_id = p.id) AS likes
    FROM packages p
    JOIN users u ON u.id = p.author_id
    JOIN versions v ON v.id = p.current_version_id`;

function thirtyDaysAgo(): string {
  return new Date(Date.now() - 30 * 86400_000).toISOString();
}

function fileUrl(base: string, key: string): string {
  return `${base}/v1/files/${key.split("/").map(encodeURIComponent).join("/")}`;
}

interface Manifest {
  files?: Array<{ path: string; size?: number }>;
  /** Pasta que embrulha a UI no zip: o formato que o launcher importa. */
  folder?: string;
  texts?: Record<string, number>;
  game?: { ui_list_crc?: string; texts_list_crc?: string };
  based_on?: string | null;
  allows_derivatives?: boolean;
  component?: string;
  built_at?: string;
  samples?: Array<{ file: string; id: string; before?: string; after: string }>;
}

function changes(manifest: Manifest) {
  const files = manifest.files ?? [];
  const xml = files.filter((f) => /^ui\/.+\.xml$/i.test(f.path)).map((f) => f.path.slice(3));
  const icons = files.filter((f) => /^ui\/skillicon\/.+\.dds$/i.test(f.path)).map((f) => f.path.slice(13));
  const dds = files.filter((f) => /^ui\/[^/]+\.dds$/i.test(f.path)).map((f) => f.path.slice(3));
  const extras = extraPaths(files);
  const texts = manifest.texts ?? {};
  const textCount = Object.values(texts).reduce((sum, n) => sum + (Number.isFinite(n) ? n : 0), 0);
  return { xml, dds, icons, extras, texts, counts: { xml: xml.length, dds: dds.length, icons: icons.length, extras: extras.length, texts: textCount } };
}

/** As peças que dá para levar a outro projeto: a do componente, ou as de uma UI que o autor deixou usar. */
function pieces(type: string, manifest: Manifest): string[] {
  if (type === "component") return manifest.component ? [manifest.component] : [];
  if ((type !== "ui" && type !== "partial") || manifest.allows_derivatives === false) return [];
  const names = new Set((manifest.files ?? []).map((f) => f.path.toLowerCase()));
  return Object.keys(COMPONENTS).filter((key) => names.has(`ui/${COMPONENTS[key]}`));
}

function summary(row: Row, base: string) {
  const manifest = parseJsonColumn<Manifest>(row.manifest, {});
  const badges = parseJsonColumn<string[]>(row.badges, []);
  const rarities: readonly string[] = RARITIES;
  return {
    id: row.id,
    slug: row.slug,
    name: row.name,
    type: row.type,
    badges: badges.filter((b) => !rarities.includes(b)),
    rarity: badges.find((b) => rarities.includes(b)) ?? null,
    author: { id: row.author_id, name: row.author_name, avatar_url: null },
    summary: row.summary,
    language: row.language,
    version: row.version,
    cover_url: fileUrl(base, row.cover_key),
    changes: changes(manifest).counts,
    launcher_zip: !!manifest.folder,
    component: manifest.component ?? null,
    pieces: pieces(row.type, manifest),
    stats: { downloads: row.downloads, downloads_30d: row.downloads_30d, likes: row.likes },
    updated_at: row.updated_at,
    family: row.family,
    variant_count: row.variant_count,
  };
}

export async function listPackages(request: Request, env: Env): Promise<Response> {
  const params = new URL(request.url).searchParams;
  const where = ["p.status = 'active'", "p.layout IS NULL"];
  const binds: unknown[] = [thirtyDaysAgo()];
  const type = params.get("type");
  if (type) {
    if (!(TYPES as readonly string[]).includes(type)) throw new HttpError(400, "invalid", "type inválido.");
    where.push("p.type = ?"); binds.push(type);
  }
  // Editor antigo não conhece o tipo: para ele, componente não existe.
  if (!understands(request, "components")) where.push("p.type != 'component'");
  const component = params.get("component");
  if (component) {
    if (!Object.hasOwn(COMPONENTS, component)) throw new HttpError(400, "invalid", "component inválido.");
    where.push("json_extract(v.manifest, '$.component') = ?"); binds.push(component);
  }
  const lang = params.get("lang");
  if (lang) {
    if (!(LANGUAGES as readonly string[]).includes(lang)) throw new HttpError(400, "invalid", "lang inválido.");
    // Uma linha por família: a variante do idioma pedido; sem ela, o principal.
    where.push(`(p.language = ? OR ((p.language IS NULL OR p.id = COALESCE(p.family, p.id)) AND NOT EXISTS (
      SELECT 1 FROM packages s WHERE COALESCE(s.family, s.id) = COALESCE(p.family, p.id) AND s.id != p.id AND s.language = ? AND s.layout IS NULL AND s.status = 'active')))`);
    binds.push(lang, lang);
  } else {
    where.push("p.id = COALESCE(p.family, p.id)"); // sem idioma: só o principal de cada família
  }
  const q = (params.get("q") || "").trim().slice(0, 80);
  if (q) {
    const like = `%${q.replace(/[\\%_]/g, (c) => `\\${c}`)}%`;
    where.push("(v.name LIKE ? ESCAPE '\\' OR v.summary LIKE ? ESCAPE '\\' OR u.name LIKE ? ESCAPE '\\' OR v.manifest LIKE ? ESCAPE '\\')");
    binds.push(like, like, like, like);
  }
  const order = {
    recent: "p.updated_at DESC",
    downloads: "downloads DESC, p.updated_at DESC",
    likes: "likes DESC, p.updated_at DESC",
    trending: "(downloads_30d + likes * 3) DESC, p.updated_at DESC",
  }[params.get("sort") || "recent"];
  if (!order) throw new HttpError(400, "invalid", "sort inválido.");
  const offset = Math.max(0, Math.min(10_000, Number.parseInt(params.get("cursor") || "0", 10) || 0));
  const rows = await env.DB.prepare(`${SELECT} WHERE ${where.join(" AND ")} ORDER BY ${order} LIMIT ? OFFSET ?`)
    .bind(...binds, PAGE_SIZE + 1, offset).all<Row>();
  const base = publicUrl(env, request);
  const items = rows.results.slice(0, PAGE_SIZE).map((row) => summary(row, base));
  return json({ items, next: rows.results.length > PAGE_SIZE ? String(offset + PAGE_SIZE) : null }, 200, { "cache-control": "public, max-age=60", vary: "x-package-features" });
}

async function activePackage(env: Env, id: string): Promise<Row> {
  const row = await env.DB.prepare(`${SELECT} WHERE p.id = ? AND p.status = 'active'`).bind(thirtyDaysAgo(), id).first<Row>();
  if (!row) throw new HttpError(404, "not_found", "Pacote não encontrado.");
  return row;
}

export async function packageDetail(request: Request, env: Env, id: string): Promise<Response> {
  const row = await activePackage(env, id);
  const base = publicUrl(env, request);
  const manifest = parseJsonColumn<Manifest>(row.manifest, {});
  const change = changes(manifest);
  let basedOn = null;
  if (manifest.based_on) {
    const parent = await env.DB.prepare(
      "SELECT p.id, v.name FROM packages p JOIN versions v ON v.id = p.current_version_id WHERE p.id = ? AND p.status = 'active'",
    ).bind(manifest.based_on).first<{ id: string; name: string }>();
    basedOn = parent ?? null;
  }
  // Principal primeiro. Só existe com mais de uma disposição; cada uma é um pacote com .zip próprio.
  const layoutRows = (await env.DB.prepare(
    `SELECT p.id, p.layout, v.version, v.cover_key, v.screenshot_keys, v.size, v.sha256, v.manifest FROM packages p JOIN versions v ON v.id = p.current_version_id
      WHERE (p.id = ?1 OR (p.family = ?1 AND p.layout IS NOT NULL)) AND p.status = 'active' ORDER BY p.layout IS NOT NULL, p.layout`,
  ).bind(row.layout ? row.family : row.id).all<{ id: string; layout: string | null; version: string; cover_key: string; screenshot_keys: string; size: number; sha256: string; manifest: string }>()).results;
  // A outra disposição traz as duas fotinhas da escolha: a dela na capa, a da principal na 1ª captura.
  const topPhoto = parseJsonColumn<string[]>(layoutRows.find((item) => item.layout)?.screenshot_keys ?? null, [])[0];
  const user = await currentUser(request, env);
  const liked = user
    ? !!(await env.DB.prepare("SELECT 1 FROM likes WHERE package_id = ? AND user_id = ?").bind(id, user.id).first())
    : false;
  return json({
    ...summary(row, base),
    description: row.description,
    screenshots: parseJsonColumn<string[]>(row.screenshot_keys, []).map((key) => fileUrl(base, key)),
    files: { xml: change.xml, dds: change.dds, icons: change.icons, extras: change.extras, texts: change.texts },
    game: { ui_list_crc: manifest.game?.ui_list_crc ?? null, texts_list_crc: manifest.game?.texts_list_crc ?? null, built_at: manifest.built_at ?? null },
    text_samples: (manifest.samples ?? []).slice(0, 5).map((x) => ({ file: x.file, id: x.id, before: x.before ?? "", after: x.after })),
    based_on: basedOn,
    variants: (await env.DB.prepare(
      "SELECT id, language FROM packages WHERE COALESCE(family, id) = ? AND layout IS NULL AND status = 'active' ORDER BY language",
    ).bind(row.family).all<{ id: string; language: string | null }>()).results,
    layout: row.layout ?? "top",
    layouts: layoutRows.length < 2 ? [] : layoutRows.map((item) => ({
      layout: item.layout ?? "top", id: item.id, version: item.version, size: item.size, cover_url: fileUrl(base, item.layout ? item.cover_key : topPhoto ?? item.cover_key),
      launcher_zip: !!parseJsonColumn<Manifest>(item.manifest, {}).folder,
    })),
    allows_derivatives: manifest.allows_derivatives !== false,
    download: { version: row.version, sha256: row.sha256, size: row.size },
    liked_by_me: liked,
  });
}

export async function downloadPackage(request: Request, env: Env, id: string): Promise<Response> {
  const row = await activePackage(env, id);
  const manifest = parseJsonColumn<Manifest>(row.manifest, {});
  // ?launcher=1: baixado pelo site, para importar no launcher.
  const forLauncher = new URL(request.url).searchParams.get("launcher") === "1";
  if (forLauncher && !manifest.folder) throw new HttpError(404, "not_found", "Esta UI ainda não tem .zip para o launcher.");
  // Editor antigo: recusa clara antes de contar o download (a mensagem aparece como está na tela dele).
  const needsUpdate = (row.type === "component" && !understands(request, "components"))
    || (!!manifest.folder && !understands(request, "folder"))
    || (!understands(request, "extras") && extraPaths(manifest.files ?? []).length > 0)
    // Até a 0.9.8 o editor recusava pacotes de mais de 200 MB.
    || (!understands(request, "large") && (manifest.files ?? []).reduce((sum, f) => sum + (f.size ?? 0), 0) > 200 * 1024 * 1024)
    || (!understands(request, "screens") && (manifest.files ?? []).some((f) => /^ui\/\d+x\d+\//i.test(f.path)));
  if (!forLauncher && needsUpdate) {
    throw new HttpError(426, "update_editor", "Atualize o STZ GF UI para instalar esta UI.");
  }
  const object = await env.BUCKET.get(await packageKey(env, row.version_id));
  if (!object) throw new HttpError(404, "not_found", "Arquivo do pacote não encontrado.");
  const install = installId(request);
  // ?preview=1: ver o conteúdo (ex.: ícones novos) sem contar download nem liberar curtida.
  const preview = new URL(request.url).searchParams.get("preview") === "1";
  if (install && !preview) {
    await recordInstall(env, id, install, row.version);
  }
  return new Response(object.body, {
    headers: {
      "content-type": "application/zip",
      "content-length": String(object.size),
      "content-disposition": `attachment; filename="${forLauncher ? asciiName(manifest.folder!, row.slug) : `${row.slug}-${row.version}`}.zip"`,
      "x-content-sha256": row.sha256,
      "cache-control": "no-store",
    },
  });
}

async function recordInstall(env: Env, id: string, install: string, version: string): Promise<void> {
  await env.DB.prepare(
    "INSERT INTO installs (package_id, install_id, version, created_at) VALUES (?, ?, ?, ?) ON CONFLICT (package_id, install_id) DO UPDATE SET version = excluded.version",
  ).bind(id, install, version, nowIso()).run();
}

/** Usou uma peça no projeto: conta como download. A prévia, que baixou com ?preview=1, não contou. */
export async function usePackage(request: Request, env: Env, id: string): Promise<Response> {
  const row = await activePackage(env, id);
  const install = installId(request);
  if (install) await recordInstall(env, id, install, row.version);
  return json({ ok: true });
}

/** Nome de arquivo que cabe no cabeçalho; sem nenhuma letra latina, vale o slug. */
function asciiName(name: string, fallback: string): string {
  return name.normalize("NFD").replace(/[^A-Za-z0-9 ._-]/g, "").trim() || fallback;
}

async function packageKey(env: Env, versionId: string): Promise<string> {
  const row = await env.DB.prepare("SELECT package_key FROM versions WHERE id = ?").bind(versionId).first<{ package_key: string }>();
  if (!row) throw new HttpError(404, "not_found", "Versão não encontrada.");
  return row.package_key;
}

export async function checkUpdates(request: Request, env: Env): Promise<Response> {
  const body = await readJson<{ installed?: unknown }>(request);
  if (!Array.isArray(body.installed) || body.installed.length > 200) throw new HttpError(400, "invalid", "installed inválido.");
  const updates: Array<{ id: string; version: string; sha256: string }> = [];
  const removed: string[] = [];
  for (const item of body.installed) {
    if (!item || typeof item.id !== "string" || typeof item.version !== "string") continue;
    const row = await env.DB.prepare(
      "SELECT p.status, v.version, v.sha256 FROM packages p LEFT JOIN versions v ON v.id = p.current_version_id WHERE p.id = ?",
    ).bind(item.id).first<{ status: string; version: string | null; sha256: string | null }>();
    if (!row || row.status === "removed") removed.push(item.id);
    else if (row.status === "active" && row.version && row.version !== item.version) updates.push({ id: item.id, version: row.version, sha256: row.sha256! });
  }
  return json({ updates, removed });
}

/** Capa/capturas: públicas só de versão aprovada em pacote ativo; moderador usa link assinado. */
export async function serveFile(request: Request, env: Env, key: string): Promise<Response> {
  if (!/^pkg\/[a-z0-9_]+\/[a-z0-9_]+\/(cover|shot\d)\.(webp|jpg|png)$/.test(key)) throw new HttpError(404, "not_found", "Arquivo não encontrado.");
  const url = new URL(request.url);
  const signed = await verifySignature(env, `file:${key}`, url.searchParams.get("e"), url.searchParams.get("t"));
  if (!signed) {
    const [, packageId, versionId] = key.split("/");
    const ok = await env.DB.prepare(
      "SELECT 1 FROM versions v JOIN packages p ON p.id = v.package_id WHERE v.id = ? AND p.id = ? AND v.status = 'approved' AND p.status = 'active'",
    ).bind(versionId, packageId).first();
    if (!ok) throw new HttpError(404, "not_found", "Arquivo não encontrado.");
  }
  const object = await env.BUCKET.get(key);
  if (!object) throw new HttpError(404, "not_found", "Arquivo não encontrado.");
  const type = key.endsWith(".webp") ? "image/webp" : key.endsWith(".png") ? "image/png" : "image/jpeg";
  return new Response(object.body, {
    headers: {
      "content-type": type,
      "x-content-type-options": "nosniff",
      "cache-control": signed ? "private, no-store" : "public, max-age=86400",
    },
  });
}

export async function like(request: Request, env: Env, id: string, add: boolean): Promise<Response> {
  const user = await requireUser(request, env);
  const row = await activePackage(env, id);
  if (add) {
    if (row.author_id === user.id) throw new HttpError(403, "own_package", "Não dá para curtir o próprio pacote.");
    const install = installId(request);
    const installed = install && (await env.DB.prepare("SELECT 1 FROM installs WHERE package_id = ? AND install_id = ?").bind(id, install).first());
    if (!installed) throw new HttpError(403, "not_installed", "Instale o pacote antes de curtir.");
    await env.DB.prepare("INSERT OR IGNORE INTO likes (package_id, user_id, created_at) VALUES (?, ?, ?)").bind(id, user.id, nowIso()).run();
  } else {
    await env.DB.prepare("DELETE FROM likes WHERE package_id = ? AND user_id = ?").bind(id, user.id).run();
  }
  const count = await env.DB.prepare("SELECT COUNT(*) AS n FROM likes WHERE package_id = ?").bind(id).first<{ n: number }>();
  return json({ liked: add, liked_by_me: add, likes: count?.n ?? 0 });
}

const REPORT_CATEGORIES = ["inappropriate", "mine", "scam", "other"];

export async function report(request: Request, env: Env, id: string): Promise<Response> {
  const user = await requireUser(request, env);
  const body = await readJson<{ category?: unknown; text?: unknown }>(request);
  if (typeof body.category !== "string" || !REPORT_CATEGORIES.includes(body.category)) throw new HttpError(400, "invalid", "Categoria inválida.");
  const text = str(body.text, "text", 1000, { required: false });
  const exists = await env.DB.prepare("SELECT status FROM packages WHERE id = ?").bind(id).first<{ status: string }>();
  if (!exists || exists.status === "removed") throw new HttpError(404, "not_found", "Pacote não encontrado.");
  const open = await env.DB.prepare("SELECT 1 FROM reports WHERE package_id = ? AND user_id = ? AND status = 'open'").bind(id, user.id).first();
  if (open) return json({ ok: true, duplicate: true });
  const statements = [
    env.DB.prepare("INSERT INTO reports (id, package_id, user_id, category, text, created_at) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(newId("rep"), id, user.id, body.category, text, nowIso()),
  ];
  // Conteúdo impróprio: esconde na hora até a moderação olhar.
  if (body.category === "inappropriate") {
    statements.push(env.DB.prepare("UPDATE packages SET status = 'hidden', updated_at = ? WHERE id = ? AND status = 'active'").bind(nowIso(), id));
  }
  await env.DB.batch(statements);
  return json({ ok: true });
}

export async function myPackages(request: Request, env: Env): Promise<Response> {
  const user = await requireUser(request, env);
  const rows = await env.DB.prepare(
    `SELECT p.id, p.status AS package_status, p.type, p.language, COALESCE(p.family, p.id) AS family, p.layout, v.id AS submission_id, v.version, v.name,
            CASE WHEN p.status = 'removed' THEN 'removed' ELSE v.status END AS status, v.reason, v.created_at
       FROM packages p JOIN versions v ON v.package_id = p.id
      WHERE p.author_id = ?${understands(request, "components") ? "" : " AND p.type != 'component'"} ORDER BY v.created_at DESC LIMIT 100`,
  ).bind(user.id).all();
  return json({ items: rows.results });
}
