// Login pelo Discord sem porta local: device code (contrato: vault/catalogo-api.md, "Login").

import { addSeconds, Env, HttpError, json, newId, nowIso, publicUrl, randomToken, readJson, sha256Hex, User } from "./util";

const DEVICE_TTL = 600; // s
const SESSION_TTL = 30 * 24 * 3600; // s
const DISCORD_EPOCH = 1420070400000n;

export async function currentUser(request: Request, env: Env): Promise<User | null> {
  const header = request.headers.get("authorization") || "";
  const match = /^Bearer ([A-Za-z0-9_-]{20,200})$/.exec(header);
  if (!match) return null;
  const row = await env.DB.prepare(
    `SELECT u.id, u.discord_id, u.name, u.avatar_url, u.role, u.banned
       FROM sessions s JOIN users u ON u.id = s.user_id
      WHERE s.token_hash = ? AND s.expires_at > ?`,
  ).bind(await sha256Hex(match[1]), nowIso()).first<User>();
  return row ?? null;
}

export async function requireUser(request: Request, env: Env): Promise<User> {
  const user = await currentUser(request, env);
  if (!user) throw new HttpError(401, "unauthorized", "Entre com o Discord.");
  if (user.banned) throw new HttpError(403, "banned", "Conta bloqueada no catálogo.");
  return user;
}

export async function requireModerator(request: Request, env: Env): Promise<User> {
  const user = await requireUser(request, env);
  if (user.role !== "moderator") throw new HttpError(403, "forbidden", "Só moderadores.");
  return user;
}

export function publicUser(user: User) {
  return { id: user.id, name: user.name, avatar_url: user.avatar_url, role: user.role };
}

function requireDiscordConfig(env: Env) {
  if (!env.DISCORD_CLIENT_ID || !env.DISCORD_CLIENT_SECRET) {
    throw new HttpError(503, "not_configured", "Login do Discord ainda não configurado no servidor.");
  }
}

export async function authStart(request: Request, env: Env): Promise<Response> {
  requireDiscordConfig(env);
  const deviceCode = randomToken();
  const state = randomToken(24);
  await env.DB.prepare(
    "INSERT INTO device_codes (code_hash, state, created_at, expires_at) VALUES (?, ?, ?, ?)",
  ).bind(await sha256Hex(deviceCode), state, nowIso(), addSeconds(DEVICE_TTL)).run();
  return json({
    device_code: deviceCode,
    login_url: `${publicUrl(env, request)}/v1/auth/discord?d=${encodeURIComponent(state)}`,
    interval: 2,
    expires_in: DEVICE_TTL,
  });
}

/** O navegador abre isto: confere o state e manda ao Discord. */
export async function authDiscord(request: Request, env: Env): Promise<Response> {
  requireDiscordConfig(env);
  const state = new URL(request.url).searchParams.get("d") || "";
  const row = await env.DB.prepare(
    "SELECT state FROM device_codes WHERE state = ? AND status = 'pending' AND expires_at > ?",
  ).bind(state, nowIso()).first();
  if (!row) return page("Link de login expirado", "Volte ao editor e tente entrar de novo.", 400);
  const authorize = new URL("https://discord.com/oauth2/authorize");
  authorize.searchParams.set("client_id", env.DISCORD_CLIENT_ID);
  authorize.searchParams.set("redirect_uri", `${publicUrl(env, request)}/v1/auth/callback`);
  authorize.searchParams.set("response_type", "code");
  authorize.searchParams.set("scope", "identify guilds");
  authorize.searchParams.set("state", state);
  return Response.redirect(authorize.toString(), 302);
}

async function deny(env: Env, state: string, reason: string, title: string, body: string): Promise<Response> {
  await env.DB.prepare("UPDATE device_codes SET status = 'denied', reason = ? WHERE state = ?").bind(reason, state).run();
  return page(title, body, 403);
}

export async function authCallback(request: Request, env: Env): Promise<Response> {
  requireDiscordConfig(env);
  const url = new URL(request.url);
  const state = url.searchParams.get("state") || "";
  const pending = await env.DB.prepare(
    "SELECT state FROM device_codes WHERE state = ? AND status = 'pending' AND expires_at > ?",
  ).bind(state, nowIso()).first();
  if (!pending) return page("Link de login expirado", "Volte ao editor e tente entrar de novo.", 400);
  const code = url.searchParams.get("code");
  if (!code) return deny(env, state, "cancelled", "Login cancelado", "Volte ao editor se quiser tentar de novo.");

  const tokenResponse = await fetch("https://discord.com/api/oauth2/token", {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      client_id: env.DISCORD_CLIENT_ID,
      client_secret: env.DISCORD_CLIENT_SECRET,
      grant_type: "authorization_code",
      code,
      redirect_uri: `${publicUrl(env, request)}/v1/auth/callback`,
    }),
  });
  if (!tokenResponse.ok) return deny(env, state, "discord_error", "Não deu para falar com o Discord", "Volte ao editor e tente de novo.");
  const { access_token: accessToken } = (await tokenResponse.json()) as { access_token?: string };
  if (!accessToken) return deny(env, state, "discord_error", "Não deu para falar com o Discord", "Volte ao editor e tente de novo.");
  const discordHeaders = { authorization: `Bearer ${accessToken}` };

  const me = (await (await fetch("https://discord.com/api/users/@me", { headers: discordHeaders })).json()) as {
    id?: string; username?: string; global_name?: string | null; avatar?: string | null;
  };
  if (!me.id || !/^\d{5,25}$/.test(me.id)) return deny(env, state, "discord_error", "Não deu para falar com o Discord", "Volte ao editor e tente de novo.");

  const minDays = Number(env.MIN_ACCOUNT_AGE_DAYS || "7");
  const createdMs = Number((BigInt(me.id) >> 22n) + DISCORD_EPOCH);
  if (Date.now() - createdMs < minDays * 86400_000) {
    return deny(env, state, "account_too_new", "Conta do Discord muito nova", `O catálogo aceita contas com pelo menos ${minDays} dias.`);
  }
  if (env.VIOLET_GUILD_ID) {
    const guilds = (await (await fetch("https://discord.com/api/users/@me/guilds", { headers: discordHeaders })).json()) as Array<{ id: string }>;
    if (!Array.isArray(guilds) || !guilds.some((g) => g.id === env.VIOLET_GUILD_ID)) {
      return deny(env, state, "not_in_guild", "Entre no Discord da Violet", "O catálogo é para membros do servidor do Grand Fantasia Violet.");
    }
  }

  const moderators = env.MODERATOR_DISCORD_IDS.split(",").map((s) => s.trim()).filter(Boolean);
  const role = moderators.includes(me.id) ? "moderator" : "user";
  const name = (me.global_name || me.username || "Discord").slice(0, 60);
  const avatar = me.avatar && /^[a-z0-9_]{1,64}$/i.test(me.avatar) ? `https://cdn.discordapp.com/avatars/${me.id}/${me.avatar}.png` : null;
  const existing = await env.DB.prepare("SELECT id, banned FROM users WHERE discord_id = ?").bind(me.id).first<{ id: string; banned: number }>();
  let userId: string;
  if (existing) {
    if (existing.banned) return deny(env, state, "banned", "Conta bloqueada no catálogo", "Fale com a moderação no Discord.");
    userId = existing.id;
    await env.DB.prepare("UPDATE users SET name = ?, avatar_url = ?, role = ? WHERE id = ?").bind(name, avatar, role, userId).run();
  } else {
    userId = newId("usr");
    await env.DB.prepare(
      "INSERT INTO users (id, discord_id, name, avatar_url, role, created_at) VALUES (?, ?, ?, ?, ?, ?)",
    ).bind(userId, me.id, name, avatar, role, nowIso()).run();
  }

  const token = randomToken();
  await env.DB.batch([
    env.DB.prepare("INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)")
      .bind(await sha256Hex(token), userId, nowIso(), addSeconds(SESSION_TTL)),
    env.DB.prepare("UPDATE device_codes SET status = 'ok', token = ?, user_id = ? WHERE state = ?").bind(token, userId, state),
  ]);
  return page("Pronto!", "Pode fechar esta aba e voltar ao STZ GF UI.", 200);
}

export async function authPoll(request: Request, env: Env): Promise<Response> {
  const body = await readJson<{ device_code?: unknown }>(request);
  if (typeof body.device_code !== "string" || body.device_code.length > 200) throw new HttpError(400, "invalid", "device_code inválido.");
  const hash = await sha256Hex(body.device_code);
  const row = await env.DB.prepare(
    "SELECT status, token, user_id, reason, expires_at FROM device_codes WHERE code_hash = ?",
  ).bind(hash).first<{ status: string; token: string | null; user_id: string | null; reason: string | null; expires_at: string }>();
  if (!row) return json({ status: "expired" });
  if (row.status === "pending") {
    return json(row.expires_at > nowIso() ? { status: "pending" } : { status: "expired" });
  }
  await env.DB.prepare("DELETE FROM device_codes WHERE code_hash = ?").bind(hash).run(); // entrega uma vez só
  if (row.status === "denied") return json({ status: "denied", reason: row.reason });
  const user = await env.DB.prepare("SELECT id, discord_id, name, avatar_url, role, banned FROM users WHERE id = ?").bind(row.user_id).first<User>();
  if (!user || !row.token) return json({ status: "expired" });
  return json({ status: "ok", token: row.token, user: publicUser(user) });
}

export async function authLogout(request: Request, env: Env): Promise<Response> {
  const header = request.headers.get("authorization") || "";
  const match = /^Bearer ([A-Za-z0-9_-]{20,200})$/.exec(header);
  if (match) await env.DB.prepare("DELETE FROM sessions WHERE token_hash = ?").bind(await sha256Hex(match[1])).run();
  return json({ ok: true });
}

/** Página simples para o navegador (sem nada vindo do usuário). */
function page(title: string, message: string, status: number): Response {
  const html = `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${title} · STZ GF UI</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0d0d10;color:#e7e7ec;font:16px system-ui,sans-serif}main{max-width:420px;padding:32px;border:1px solid #2a2a31;border-radius:16px;background:#141418;text-align:center}h1{font-size:22px;margin:0 0 12px}p{color:#a9a9b3;margin:0}</style></head><body><main><h1>${title}</h1><p>${message}</p></main></body></html>`;
  return new Response(html, {
    status,
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'",
      "x-frame-options": "DENY",
      "referrer-policy": "no-referrer",
    },
  });
}
