// Moderação (contrato: vault/catalogo-api.md, "Moderação").

import { requireModerator } from "./auth";
import { Env, HttpError, json, nowIso, parseJsonColumn, publicUrl, RARITIES, readJson, sign, str, verifySignature } from "./util";

const LINK_TTL = 30 * 60;

async function signedFile(env: Env, base: string, key: string): Promise<string> {
  const expires = Math.floor(Date.now() / 1000) + LINK_TTL;
  const signature = await sign(env, `file:${key}`, expires);
  return `${base}/v1/files/${key.split("/").map(encodeURIComponent).join("/")}?e=${expires}&t=${signature}`;
}

async function signedPackage(env: Env, base: string, versionId: string): Promise<string> {
  const expires = Math.floor(Date.now() / 1000) + LINK_TTL;
  const signature = await sign(env, `modpkg:${versionId}`, expires);
  return `${base}/v1/mod/submissions/${versionId}/package?e=${expires}&t=${signature}`;
}

export async function queue(request: Request, env: Env): Promise<Response> {
  await requireModerator(request, env);
  const rows = await env.DB.prepare(
    `SELECT v.id, v.package_id, v.version, v.name, v.summary, v.flags, v.created_at, p.type, p.language, p.layout, p.status AS package_status,
            u.id AS author_id, u.name AS author_name
       FROM versions v JOIN packages p ON p.id = v.package_id JOIN users u ON u.id = v.submitted_by
      WHERE v.status = 'queued' ORDER BY v.created_at ASC LIMIT 100`,
  ).all<Record<string, unknown> & { flags: string }>();
  return json({ items: rows.results.map((r) => ({ ...r, flags: parseJsonColumn<string[]>(r.flags, []) })) });
}

export async function submissionDetail(request: Request, env: Env, versionId: string): Promise<Response> {
  await requireModerator(request, env);
  const row = await env.DB.prepare(
    `SELECT v.*, p.type, p.language, p.layout, p.status AS package_status, p.current_version_id, u.name AS author_name, u.discord_id AS author_discord_id
       FROM versions v JOIN packages p ON p.id = v.package_id JOIN users u ON u.id = v.submitted_by WHERE v.id = ?`,
  ).bind(versionId).first<Record<string, string>>();
  if (!row) throw new HttpError(404, "not_found", "Submissão não encontrada.");
  const base = publicUrl(env, request);
  return json({
    id: row.id, package_id: row.package_id, version: row.version, status: row.status, name: row.name, summary: row.summary,
    description: row.description, type: row.type, language: row.language, layout: row.layout, package_status: row.package_status,
    current_version_id: row.current_version_id, author: { name: row.author_name, discord_id: row.author_discord_id },
    manifest: parseJsonColumn(row.manifest, {}), flags: parseJsonColumn(row.flags, []), sha256: row.sha256, size: Number(row.size),
    links: {
      package: await signedPackage(env, base, row.id),
      cover: await signedFile(env, base, row.cover_key),
      screenshots: await Promise.all(parseJsonColumn<string[]>(row.screenshot_keys, []).map((k) => signedFile(env, base, k))),
    },
  });
}

/** Download do pacote em revisão por link assinado (o editor do moderador baixa sem cabeçalho). */
export async function submissionPackage(request: Request, env: Env, versionId: string): Promise<Response> {
  const url = new URL(request.url);
  if (!(await verifySignature(env, `modpkg:${versionId}`, url.searchParams.get("e"), url.searchParams.get("t")))) {
    throw new HttpError(403, "bad_signature", "Link inválido ou expirado.");
  }
  const row = await env.DB.prepare("SELECT package_key, sha256 FROM versions WHERE id = ?").bind(versionId).first<{ package_key: string; sha256: string }>();
  const object = row && (await env.BUCKET.get(row.package_key));
  if (!row || !object) throw new HttpError(404, "not_found", "Arquivo não encontrado.");
  return new Response(object.body, { headers: { "content-type": "application/zip", "x-content-sha256": row.sha256, "cache-control": "no-store" } });
}

const BADGES = ["official", "approved", "tested"];
const isRarity = (value: unknown): value is string => (RARITIES as readonly unknown[]).includes(value);

export async function approve(request: Request, env: Env, versionId: string): Promise<Response> {
  await requireModerator(request, env);
  const body = await readJson<{ badges?: unknown }>(request);
  const badges = Array.isArray(body.badges) ? body.badges.filter((b): b is string => typeof b === "string" && BADGES.includes(b)) : [];
  if (!badges.includes("approved") && !badges.includes("official")) badges.push("approved");
  const row = await env.DB.prepare("SELECT v.package_id, v.status, p.badges FROM versions v JOIN packages p ON p.id = v.package_id WHERE v.id = ?")
    .bind(versionId).first<{ package_id: string; status: string; badges: string }>();
  if (!row) throw new HttpError(404, "not_found", "Submissão não encontrada.");
  if (row.status !== "queued") throw new HttpError(409, "not_queued", "Só dá para aprovar o que está na fila.");
  // Versão nova troca os selos, mas a raridade continua.
  badges.push(...parseJsonColumn<string[]>(row.badges, []).filter(isRarity));
  const now = nowIso();
  await env.DB.batch([
    env.DB.prepare("UPDATE versions SET status = 'superseded' WHERE package_id = ? AND status = 'approved'").bind(row.package_id),
    env.DB.prepare("UPDATE versions SET status = 'approved', reviewed_at = ? WHERE id = ?").bind(now, versionId),
    env.DB.prepare(
      `UPDATE packages SET current_version_id = ?, badges = ?, updated_at = ?,
              name = (SELECT name FROM versions WHERE id = ?),
              status = CASE WHEN status = 'pending' THEN 'active' ELSE status END
        WHERE id = ?`,
    ).bind(versionId, JSON.stringify([...new Set(badges)]), now, versionId, row.package_id),
  ]);
  return json({ ok: true });
}

export async function reject(request: Request, env: Env, versionId: string): Promise<Response> {
  await requireModerator(request, env);
  const body = await readJson<{ reason?: unknown }>(request);
  const reason = str(body.reason, "reason", 1000, { min: 3 });
  const result = await env.DB.prepare("UPDATE versions SET status = 'rejected', reason = ?, reviewed_at = ? WHERE id = ? AND status = 'queued'")
    .bind(reason, nowIso(), versionId).run();
  if (!result.meta.changes) throw new HttpError(409, "not_queued", "Só dá para recusar o que está na fila.");
  return json({ ok: true });
}

/** Dá, troca ou tira (null) a raridade. A data do pacote não muda: não é uma atualização da UI. */
export async function setRarity(request: Request, env: Env, packageId: string): Promise<Response> {
  await requireModerator(request, env);
  const { rarity } = await readJson<{ rarity?: unknown }>(request);
  if (rarity !== null && !isRarity(rarity)) throw new HttpError(400, "invalid", "Raridade desconhecida.");
  const row = await env.DB.prepare("SELECT badges FROM packages WHERE id = ?").bind(packageId).first<{ badges: string }>();
  if (!row) throw new HttpError(404, "not_found", "Pacote não encontrado.");
  const badges = parseJsonColumn<string[]>(row.badges, []).filter((b) => !isRarity(b));
  await env.DB.prepare("UPDATE packages SET badges = ? WHERE id = ?").bind(JSON.stringify(rarity ? [...badges, rarity] : badges), packageId).run();
  return json({ ok: true, rarity });
}

export async function setPackageStatus(request: Request, env: Env, packageId: string, action: string): Promise<Response> {
  await requireModerator(request, env);
  const pkg = await env.DB.prepare("SELECT status, current_version_id FROM packages WHERE id = ?").bind(packageId).first<{ status: string; current_version_id: string | null }>();
  if (!pkg) throw new HttpError(404, "not_found", "Pacote não encontrado.");
  const now = nowIso();
  if (action === "hide") {
    await env.DB.prepare("UPDATE packages SET status = 'hidden', updated_at = ? WHERE id = ? AND status != 'removed'").bind(now, packageId).run();
  } else if (action === "unhide") {
    const next = pkg.current_version_id ? "active" : "pending";
    await env.DB.prepare("UPDATE packages SET status = ?, updated_at = ? WHERE id = ? AND status = 'hidden'").bind(next, now, packageId).run();
    await env.DB.prepare("UPDATE reports SET status = 'closed' WHERE package_id = ? AND status = 'open'").bind(packageId).run();
  } else if (action === "remove") {
    let cursor: string | undefined;
    do {
      const listed = await env.BUCKET.list({ prefix: `pkg/${packageId}/`, cursor });
      if (listed.objects.length) await env.BUCKET.delete(listed.objects.map((o) => o.key));
      cursor = listed.truncated ? listed.cursor : undefined;
    } while (cursor);
    await env.DB.batch([
      env.DB.prepare("UPDATE packages SET status = 'removed', updated_at = ? WHERE id = ?").bind(now, packageId),
      env.DB.prepare("UPDATE versions SET status = CASE WHEN status IN ('uploading', 'queued') THEN 'rejected' ELSE status END WHERE package_id = ?").bind(packageId),
      env.DB.prepare("UPDATE reports SET status = 'closed' WHERE package_id = ? AND status = 'open'").bind(packageId),
    ]);
  } else {
    throw new HttpError(404, "not_found", "Ação desconhecida.");
  }
  return json({ ok: true });
}

export async function reports(request: Request, env: Env): Promise<Response> {
  await requireModerator(request, env);
  const rows = await env.DB.prepare(
    `SELECT r.id, r.package_id, r.category, r.text, r.created_at, u.name AS reporter, p.status AS package_status, v.name AS package_name
       FROM reports r JOIN users u ON u.id = r.user_id JOIN packages p ON p.id = r.package_id
       LEFT JOIN versions v ON v.id = p.current_version_id
      WHERE r.status = 'open' ORDER BY r.created_at ASC LIMIT 200`,
  ).all();
  return json({ items: rows.results });
}

export async function ban(request: Request, env: Env, userId: string): Promise<Response> {
  const moderator = await requireModerator(request, env);
  if (moderator.id === userId) throw new HttpError(400, "invalid", "Não dá para bloquear a si mesmo.");
  await env.DB.batch([
    env.DB.prepare("UPDATE users SET banned = 1 WHERE id = ?").bind(userId),
    env.DB.prepare("DELETE FROM sessions WHERE user_id = ?").bind(userId),
  ]);
  return json({ ok: true });
}
