// Worker do catálogo de UIs do STZ GF UI. Contrato: vault/catalogo-api.md.

import { authCallback, authDiscord, authLogout, authPoll, authStart, publicUser, requireUser } from "./auth";
import { checkUpdates, downloadPackage, like, listPackages, myPackages, packageDetail, report, serveFile, usePackage } from "./catalog";
import { approve, ban, queue, reject, reports, setPackageStatus, setRarity, submissionDetail, submissionPackage } from "./mod";
import { completeSubmission, createSubmission, receiveUpload } from "./submit";
import { Env, errorResponse, HttpError, json, nowIso, VERSION } from "./util";

type Handler = (request: Request, env: Env, params: string[]) => Promise<Response>;

const ID = "([a-z]{3}_[a-z0-9]{6,20})";
const routes: Array<[string, RegExp, Handler]> = [
  ["GET", /^\/v1\/health$/, async () => json({ ok: true, version: VERSION })],

  ["POST", /^\/v1\/auth\/start$/, (r, e) => authStart(r, e)],
  ["GET", /^\/v1\/auth\/discord$/, (r, e) => authDiscord(r, e)],
  ["GET", /^\/v1\/auth\/callback$/, (r, e) => authCallback(r, e)],
  ["POST", /^\/v1\/auth\/poll$/, (r, e) => authPoll(r, e)],
  ["POST", /^\/v1\/auth\/logout$/, (r, e) => authLogout(r, e)],
  ["GET", /^\/v1\/me$/, async (r, e) => json(publicUser(await requireUser(r, e)))],
  ["GET", /^\/v1\/me\/packages$/, (r, e) => myPackages(r, e)],

  ["GET", /^\/v1\/packages$/, (r, e) => listPackages(r, e)],
  ["GET", new RegExp(`^/v1/packages/${ID}$`), (r, e, [id]) => packageDetail(r, e, id)],
  ["GET", new RegExp(`^/v1/packages/${ID}/download$`), (r, e, [id]) => downloadPackage(r, e, id)],
  ["POST", new RegExp(`^/v1/packages/${ID}/use$`), (r, e, [id]) => usePackage(r, e, id)],
  ["POST", new RegExp(`^/v1/packages/${ID}/like$`), (r, e, [id]) => like(r, e, id, true)],
  ["DELETE", new RegExp(`^/v1/packages/${ID}/like$`), (r, e, [id]) => like(r, e, id, false)],
  ["POST", new RegExp(`^/v1/packages/${ID}/report$`), (r, e, [id]) => report(r, e, id)],
  ["POST", /^\/v1\/updates$/, (r, e) => checkUpdates(r, e)],
  ["GET", /^\/v1\/files\/(pkg\/.+)$/, (r, e, [key]) => serveFile(r, e, decodeURIComponent(key))],

  ["POST", /^\/v1\/submissions$/, (r, e) => createSubmission(r, e)],
  ["PUT", new RegExp(`^/v1/uploads/${ID}/(package|cover|shot\\d)$`), (r, e, [id, slot]) => receiveUpload(r, e, id, slot)],
  ["POST", new RegExp(`^/v1/submissions/${ID}/complete$`), (r, e, [id]) => completeSubmission(r, e, id)],

  ["GET", /^\/v1\/mod\/queue$/, (r, e) => queue(r, e)],
  ["GET", new RegExp(`^/v1/mod/submissions/${ID}$`), (r, e, [id]) => submissionDetail(r, e, id)],
  ["GET", new RegExp(`^/v1/mod/submissions/${ID}/package$`), (r, e, [id]) => submissionPackage(r, e, id)],
  ["POST", new RegExp(`^/v1/mod/submissions/${ID}/approve$`), (r, e, [id]) => approve(r, e, id)],
  ["POST", new RegExp(`^/v1/mod/submissions/${ID}/reject$`), (r, e, [id]) => reject(r, e, id)],
  ["POST", new RegExp(`^/v1/mod/packages/${ID}/(hide|unhide|remove)$`), (r, e, [id, action]) => setPackageStatus(r, e, id, action)],
  ["POST", new RegExp(`^/v1/mod/packages/${ID}/rarity$`), (r, e, [id]) => setRarity(r, e, id)],
  ["GET", /^\/v1\/mod\/reports$/, (r, e) => reports(r, e)],
  ["POST", new RegExp(`^/v1/mod/users/${ID}/ban$`), (r, e, [id]) => ban(r, e, id)],
];

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const path = new URL(request.url).pathname;
    try {
      let pathMatched = false;
      for (const [method, pattern, handler] of routes) {
        const match = pattern.exec(path);
        if (!match) continue;
        pathMatched = true;
        if (request.method === method || (method === "GET" && request.method === "HEAD")) return await handler(request, env, match.slice(1));
      }
      if (pathMatched) throw new HttpError(405, "method_not_allowed", "Método não permitido.");
      throw new HttpError(404, "not_found", "Rota não encontrada.");
    } catch (error) {
      if (error instanceof HttpError) return errorResponse(error);
      console.error(error);
      return errorResponse(new HttpError(500, "internal", "Erro interno."));
    }
  },

  /** Limpeza diária: logins expirados e envios abandonados no meio. */
  async scheduled(_event: ScheduledEvent, env: Env): Promise<void> {
    const now = nowIso();
    const dayAgo = new Date(Date.now() - 86400_000).toISOString();
    await env.DB.batch([
      env.DB.prepare("DELETE FROM device_codes WHERE expires_at < ?").bind(now),
      env.DB.prepare("DELETE FROM sessions WHERE expires_at < ?").bind(now),
    ]);
    const stale = await env.DB.prepare("SELECT id, package_id FROM versions WHERE status = 'uploading' AND created_at < ?").bind(dayAgo).all<{ id: string; package_id: string }>();
    for (const version of stale.results) {
      const listed = await env.BUCKET.list({ prefix: `pkg/${version.package_id}/${version.id}/` });
      if (listed.objects.length) await env.BUCKET.delete(listed.objects.map((o) => o.key));
      await env.DB.prepare("DELETE FROM versions WHERE id = ?").bind(version.id).run();
    }
    await env.DB.prepare(
      "DELETE FROM packages WHERE status = 'pending' AND NOT EXISTS (SELECT 1 FROM versions v WHERE v.package_id = packages.id)",
    ).run();
  },
};
