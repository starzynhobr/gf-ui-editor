-- Outra disposição da mesma UI (ex.: 'bottom', HP e MP embaixo): um pacote da família que não aparece
-- sozinho no catálogo; a pessoa escolhe na página do principal. NULL = pacote comum.
ALTER TABLE packages ADD COLUMN layout TEXT;
