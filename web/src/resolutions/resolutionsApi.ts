// Chamadas de "Exportar para várias resoluções…" (web_api/resolutions.py), tipadas.
import { call, type CanvasDocument, type CanvasPoint, type CanvasRect } from '../bridge'

export type Size = [width: number, height: number]
/** Regra por eixo: perto do começo, no meio, perto do fim, ou o jogo leva junto. */
export type Rule = 'start' | 'middle' | 'end' | 'game'

export interface PieceInfo {
  key: string
  indexes: number[]
  rule: [Rule, Rule]
  base: CanvasRect
  rect: CanvasRect
  adjusted: boolean
  /** O XML muda nesta resolução para o pedaço ficar no lugar. */
  moved: boolean
}

export interface WindowInfo {
  file: string
  kind: 'game' | 'fixed' | 'unknown'
  changed: boolean
  hud: boolean
  moves: boolean
  pieces: PieceInfo[]
}

export interface TargetPlan {
  size: Size
  key: string
  windows: WindowInfo[]
  files: string[]
  variants: string[]
}

export interface Plan {
  base: Size
  targets: TargetPlan[]
  windows: number
}

export interface Info {
  project: string
  base: Size
  previewBase: Size
  common: Size[]
  presets: Size[]
  targets: Size[]
  /** Exportar UI e Enviar para o jogo já levam uma pasta por resolução. */
  layout: boolean
  /** Quantas telas do jogo as pastas cobrem. */
  screens: number
  hud: string[]
}

export interface SceneLayer {
  name: string
  base: string
  scene: CanvasDocument
}

export interface ExportResult {
  folder: string
  zips: { key: string; path: string; count: number }[]
}

/** Em que telas a versão vale: só na dela, dela para cima, dela para baixo; null: até a próxima versão. */
export type VersionScope = 'only' | 'up' | 'down'

/** Abas da lista de arquivos: a resolução de edição e as versões de janelas por tela. */
export interface Versions {
  base: Size
  tabs: { size: Size; key: string; files: { file: string; screens: string[]; scope: VersionScope | null }[] }[]
  /** Telas que o jogo oferece. */
  sizes: Size[]
}

export const resolutionsApi = {
  versions: () => call<Versions>('resolutions_versions'),
  createVersion: (path: string, size: Size) => call<string>('resolutions_create_version', path, size),
  setScope: (path: string, scope: VersionScope | null) => call<void>('resolutions_set_scope', path, scope),
  replaceVersion: (path: string) =>
    call<{ path: string; missing: string[]; brought: string[]; completed: boolean } | null>('resolutions_replace_version', path),
  info: () => call<Info>('resolutions_info'),
  setChoice: (base: Size, targets: Size[]) => call<void>('resolutions_set_choice', base, targets),
  plan: (base: Size, targets: Size[]) => call<Plan>('resolutions_plan', base, targets),
  scenes: (base: Size, target: Size, files: string[]) => call<SceneLayer[]>('resolutions_scenes', base, target, files),
  adjust: (file: string, piece: string, target: Size, point: CanvasPoint | null) =>
    call<void>('resolutions_adjust', file, piece, target, point),
  reset: (target: Size | null) => call<void>('resolutions_reset', target),
  addVariant: (target: Size) => call<string[] | null>('resolutions_add_variant', target),
  removeVariant: (target: Size, name: string) => call<string[]>('resolutions_remove_variant', target, name),
  setLayout: (base: Size, on: boolean) =>
    call<{ windows: string[]; folders: number; ignored: string[] }>('resolutions_set_layout', base, on),
  pickFolder: () => call<string | null>('resolutions_pick_folder'),
  export: (folder: string, base: Size, targets: Size[], whole: boolean, allResolution: boolean) =>
    call<ExportResult>('resolutions_export', folder, base, targets, whole, allResolution),
}

export const sizeKey = ([width, height]: Size) => `${width}x${height}`
export const sizeLabel = ([width, height]: Size) => `${width} × ${height}`
export const sameSize = (a: Size, b: Size) => a[0] === b[0] && a[1] === b[1]

/** A tela de uma versão aberta (`…/ui/1600x900/BasicChar.xml`); null para os outros arquivos. */
export function versionOf(path: string | null | undefined, uiDir: string | null | undefined): Size | null {
  if (!path || !uiDir) return null
  const norm = (value: string) => value.replace(/\//g, '\\').replace(/\\+$/, '').toLowerCase()
  const root = `${norm(uiDir)}\\`
  if (!norm(path).startsWith(root)) return null
  const match = /^(\d{3,5})x(\d{3,5})\\/.exec(norm(path).slice(root.length))
  return match ? [Number(match[1]), Number(match[2])] : null
}

/** "1680x1050", "1680 × 1050" ou "1680 1050" → [1680, 1050] (entre 320 e 7680). */
export function parseSize(text: string): Size | null {
  const match = /^\s*(\d{3,5})\s*[x×\s]\s*(\d{3,5})\s*$/i.exec(text)
  if (!match) return null
  const size: Size = [Number(match[1]), Number(match[2])]
  return size.every((value) => value >= 320 && value <= 7680) ? size : null
}
