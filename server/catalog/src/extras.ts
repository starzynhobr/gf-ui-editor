// Imagens do jogo fora da pasta UI (números de dano e balões dos sprites) que uma UI pode levar.
// A mesma lista de TEXTURES em src/gf_ui_editor/game_extras.py (conferida por tests/test_catalog_extras.py).
export const EXTRA_PATHS: ReadonlySet<string> = new Set([
  "extras/effect/texture/algorism.dds",
  "extras/effect/texture/critical01.dds",
  "extras/effect/texture/critical02.dds",
  "extras/effect/texture/miss.dds",
  "extras/elf/texture/F95005.dds",
  "extras/elf/texture/F95013.dds",
  "extras/elf/texture/F95014.dds",
  "extras/elf/texture/F95015.dds",
  "extras/elf/texture/F95016.dds",
  "extras/elf/texture/F95017.dds",
  "extras/elf/texture/F95018.dds",
  "extras/elf/texture/F95019.dds",
  "extras/elf/texture/F95021.dds",
  "extras/elf/texture/F95022.dds",
  "extras/elf/texture/F95023.dds",
  "extras/elf/texture/F95024.dds",
  "extras/elf/texture/F95026.dds",
  "extras/elf/texture/F95031.dds",
  "extras/elf/texture/F95032.dds",
  "extras/elf/texture/F95033.dds",
  "extras/elf/texture/F95034.dds",
  "extras/elf/texture/F95035.dds",
  "extras/elf/texture/F95036.dds",
  "extras/elf/texture/F95040.dds",
  "extras/elf/texture/F95046.dds",
  "extras/elf/texture/F95047.dds",
  "extras/elf/texture/F95048.dds",
  "extras/elf/texture/F95049.dds",
  "extras/elf/texture/F95051.dds",
  "extras/elf/texture/F95052.dds",
  "extras/elf/texture/F95053.dds",
  "extras/elf/texture/F95054.dds",
  "extras/elf/texture/F95055.dds",
  "extras/elf/texture/F95056.dds",
  "extras/elf/texture/F95058.dds",
  "extras/elf/texture/F95059.dds",
]);

/** A maior do jogo tem 192 KB. */
export const MAX_EXTRA_SIZE = 1024 * 1024;

/** O editor diz neste cabeçalho o que entende (`extras`, `folder`); os anteriores recusariam o pacote inteiro. */
export function understands(request: Request, feature: "extras" | "folder" | "screens" | "large" | "components"): boolean {
  return (request.headers.get("x-package-features") || "").split(",").some((item) => item.trim() === feature);
}

export function extraPaths(files: Array<{ path: string }>): string[] {
  return files.map((f) => f.path).filter((path) => EXTRA_PATHS.has(path));
}
