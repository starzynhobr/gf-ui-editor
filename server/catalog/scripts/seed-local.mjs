// Cria 3 usuários e sessões no banco LOCAL do wrangler (autor, moderador, outro) e imprime os tokens.
//   node scripts/seed-local.mjs
import { createHash, randomBytes } from "node:crypto";
import { execFileSync } from "node:child_process";
import { writeFileSync, mkdtempSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";

const users = [["usr_smokeauthor", "1000000000000001", "Autor", "user"], ["usr_smokemoder", "1000000000000002", "Moderador", "moderator"], ["usr_smokeother", "1000000000000003", "Outro", "user"]];
const now = new Date().toISOString();
const later = new Date(Date.now() + 86400_000).toISOString();
const tokens = [];
let sql = "";
for (const [id, discord, name, role] of users) {
  const token = randomBytes(32).toString("base64url");
  tokens.push(token);
  const hash = createHash("sha256").update(token).digest("hex");
  sql += `INSERT OR REPLACE INTO users (id, discord_id, name, role, created_at) VALUES ('${id}', '${discord}', '${name}', '${role}', '${now}');`;
  sql += `INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES ('${hash}', '${id}', '${now}', '${later}');`;
}
const file = join(mkdtempSync(join(tmpdir(), "gfcat-")), "seed.sql");
writeFileSync(file, sql);
execFileSync("npx", ["wrangler", "d1", "execute", "gf-ui-catalog", "--local", "--yes", "--file", JSON.stringify(file)], { stdio: "ignore", shell: true });
console.log(tokens.join(" "));
