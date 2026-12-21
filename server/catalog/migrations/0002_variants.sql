-- Variantes por idioma: pacotes da mesma família (ex.: um kit de textos em pt, en, es, fr).
-- family = id do pacote principal; o principal tem family = id.
ALTER TABLE packages ADD COLUMN family TEXT;
UPDATE packages SET family = id WHERE family IS NULL;
CREATE INDEX packages_family ON packages(family);
