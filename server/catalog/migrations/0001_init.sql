-- Catálogo de UIs do STZ GF UI (contrato: vault/catalogo-api.md)

CREATE TABLE users (
  id TEXT PRIMARY KEY,
  discord_id TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  avatar_url TEXT,
  role TEXT NOT NULL DEFAULT 'user',          -- user | moderator
  banned INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE sessions (
  token_hash TEXT PRIMARY KEY,                -- sha256 do token; o token só existe no editor
  user_id TEXT NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

CREATE TABLE device_codes (
  code_hash TEXT PRIMARY KEY,                 -- sha256 do device_code
  state TEXT NOT NULL UNIQUE,                 -- vai ao Discord e volta (CSRF)
  status TEXT NOT NULL DEFAULT 'pending',     -- pending | ok | denied
  token TEXT,                                 -- entregue uma vez no poll e apagado
  user_id TEXT,
  reason TEXT,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

CREATE TABLE packages (
  id TEXT PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  type TEXT NOT NULL,                         -- ui | texts | partial
  author_id TEXT NOT NULL REFERENCES users(id),
  language TEXT,
  status TEXT NOT NULL DEFAULT 'pending',     -- pending (nunca aprovado) | active | hidden | removed
  badges TEXT NOT NULL DEFAULT '[]',          -- JSON: official | approved | tested
  current_version_id TEXT,                    -- versão aprovada em uso
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE versions (
  id TEXT PRIMARY KEY,
  package_id TEXT NOT NULL REFERENCES packages(id),
  version TEXT NOT NULL,
  manifest TEXT NOT NULL,                     -- manifest.json enviado
  name TEXT NOT NULL,
  summary TEXT NOT NULL,
  description TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  size INTEGER NOT NULL,
  package_key TEXT NOT NULL,
  cover_key TEXT NOT NULL,
  screenshot_keys TEXT NOT NULL DEFAULT '[]',
  uploads TEXT NOT NULL DEFAULT '{}',         -- JSON: o que ainda falta subir e os hashes esperados
  status TEXT NOT NULL DEFAULT 'uploading',   -- uploading | queued | approved | rejected | superseded
  reason TEXT,
  flags TEXT NOT NULL DEFAULT '[]',
  submitted_by TEXT NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL,
  reviewed_at TEXT,
  UNIQUE (package_id, version)
);
CREATE INDEX versions_status ON versions(status, created_at);
CREATE INDEX versions_user_day ON versions(submitted_by, created_at);

CREATE TABLE installs (
  package_id TEXT NOT NULL,
  install_id TEXT NOT NULL,
  version TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (package_id, install_id)
);
CREATE INDEX installs_recent ON installs(package_id, created_at);

CREATE TABLE likes (
  package_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (package_id, user_id)
);

CREATE TABLE reports (
  id TEXT PRIMARY KEY,
  package_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  category TEXT NOT NULL,
  text TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',        -- open | closed
  created_at TEXT NOT NULL
);
