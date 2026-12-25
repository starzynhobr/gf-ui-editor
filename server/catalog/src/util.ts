// Utilidades comuns do Worker do catálogo.

export interface Env {
  DB: D1Database;
  BUCKET: R2Bucket;
  PUBLIC_URL: string;
  VIOLET_GUILD_ID: string;
  MODERATOR_DISCORD_IDS: string;
  MIN_ACCOUNT_AGE_DAYS: string;
  DISCORD_CLIENT_ID: string;
  DISCORD_CLIENT_SECRET: string;
  SIGNING_SECRET: string;
}

export interface User {
  id: string;
  discord_id: string;
  name: string;
  avatar_url: string | null;
  role: "user" | "moderator";
  banned: number;
}

export class HttpError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

export const VERSION = "1.0.0";

export function json(data: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...headers },
  });
}

export function errorResponse(error: HttpError): Response {
  return json({ error: { code: error.code, message: error.message } }, error.status);
}

export function nowIso(): string {
  return new Date().toISOString();
}

export function addSeconds(seconds: number): string {
  return new Date(Date.now() + seconds * 1000).toISOString();
}

const ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789";

export function newId(prefix: string, length = 12): string {
  const bytes = crypto.getRandomValues(new Uint8Array(length));
  let out = "";
  for (const byte of bytes) out += ALPHABET[byte % ALPHABET.length];
  return `${prefix}_${out}`;
}

export function randomToken(bytes = 32): string {
  return base64url(crypto.getRandomValues(new Uint8Array(bytes)));
}

export function base64url(data: Uint8Array): string {
  let binary = "";
  for (const byte of data) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function hmacKey(env: Env): Promise<CryptoKey> {
  if (!env.SIGNING_SECRET) throw new HttpError(500, "not_configured", "SIGNING_SECRET não configurado.");
  return crypto.subtle.importKey("raw", new TextEncoder().encode(env.SIGNING_SECRET), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
}

/** Assinatura de link temporário: HMAC(payload|expira). */
export async function sign(env: Env, payload: string, expires: number): Promise<string> {
  const mac = await crypto.subtle.sign("HMAC", await hmacKey(env), new TextEncoder().encode(`${payload}|${expires}`));
  return base64url(new Uint8Array(mac));
}

export async function verifySignature(env: Env, payload: string, expires: string | null, signature: string | null): Promise<boolean> {
  if (!expires || !signature || !/^\d{1,12}$/.test(expires)) return false;
  if (Number(expires) < Math.floor(Date.now() / 1000)) return false;
  const expected = await sign(env, payload, Number(expires));
  return timingSafeEqual(expected, signature);
}

export function timingSafeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export function publicUrl(env: Env, request: Request): string {
  return (env.PUBLIC_URL || new URL(request.url).origin).replace(/\/+$/, "");
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

/** X-Install-Id: uuid4 aleatório do editor; null se ausente ou inválido. */
export function installId(request: Request): string | null {
  const value = request.headers.get("x-install-id");
  return value && UUID.test(value) ? value.toLowerCase() : null;
}

export async function readJson<T = Record<string, unknown>>(request: Request, maxBytes = 64 * 1024): Promise<T> {
  const length = Number(request.headers.get("content-length") || "0");
  if (length > maxBytes) throw new HttpError(413, "too_large", "Corpo grande demais.");
  const text = await request.text();
  if (text.length > maxBytes) throw new HttpError(413, "too_large", "Corpo grande demais.");
  try {
    const data = JSON.parse(text);
    if (data === null || typeof data !== "object" || Array.isArray(data)) throw new Error();
    return data as T;
  } catch {
    throw new HttpError(400, "bad_json", "JSON inválido.");
  }
}

export function str(value: unknown, field: string, max: number, { required = true, min = 0 } = {}): string {
  if (value === undefined || value === null || value === "") {
    if (required) throw new HttpError(400, "invalid", `Campo obrigatório: ${field}.`);
    return "";
  }
  if (typeof value !== "string") throw new HttpError(400, "invalid", `Campo inválido: ${field}.`);
  const trimmed = value.trim();
  if (trimmed.length < min || trimmed.length > max) {
    const range = min > 0 ? `de ${min} a ${max}` : `até ${max}`;
    throw new HttpError(400, "invalid", `Tamanho inválido em ${field} (${range}).`);
  }
  // Sem caracteres de controle além de quebra de linha e tab.
  if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(trimmed)) throw new HttpError(400, "invalid", `Caracteres inválidos em ${field}.`);
  return trimmed;
}

export const LANGUAGES = ["pt", "en", "es", "fr"] as const;
export const TYPES = ["ui", "texts", "partial", "icons", "component"] as const;
/** Peças que o editor sabe importar sozinhas e a janela de cada uma (COMPONENTS em catalog_package.py). */
export const COMPONENTS: Readonly<Record<string, string>> = { plate: "basicchar.xml", target: "target.xml", character: "selfequipment.xml" };
/** Raridade que só a moderação dá. Mora na coluna `badges`, mas sai num campo próprio: editor antigo mostraria "Aprovado" para um selo que não conhece. */
/** Disposições além da principal: 'bottom' = placa com HP e MP embaixo. */
export const LAYOUTS = ["bottom"] as const;
export const RARITIES = ["rare", "epic", "legendary"] as const;

export function parseJsonColumn<T>(value: string | null, fallback: T): T {
  if (!value) return fallback;
  try {
    return JSON.parse(value) as T;
  } catch {
    return fallback;
  }
}
