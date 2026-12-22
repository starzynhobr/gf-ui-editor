// Ponte tipada do Estúdio de Temas (`src/gf_ui_editor/web_api/theme_studio.py`).
import { call } from '../bridge'

export type ThemeBase = 'modern' | 'official'
export type ThemeMode = 'dark' | 'light'
export type ThemeFinish = 'flat' | 'neumorphic' | 'tactile_3d'
export type ThemeHpMode = 'default' | 'harmonize' | 'custom'
export type ThemeBaseSource = 'official_cache' | 'project_backup' | 'project' | 'cached_violet' | null

export interface ThemeSimple {
  name: string
  base: ThemeBase
  mode: ThemeMode
  surface: string
  accent: string
  trim: string
  finish: ThemeFinish
  hp_mode: ThemeHpMode
  hp_color: string
  mp_color: string
  xml_font_sync: boolean
  bevel_highlight_strength?: number
  bevel_shadow_strength?: number
  tactile_highlight_strength?: number
  tactile_lip_strength?: number
  surface_variation_strength?: number
}

export interface ThemeRecipe {
  name: string
  base_type?: string
  mode: ThemeMode
  palette: Record<string, unknown>
  effects?: Record<string, unknown>
  xml_font_sync?: Record<string, unknown>
  source_profile?: Record<string, unknown>
}

export interface ThemePreset {
  id: string
  name: string
  base: ThemeBase
  mode: ThemeMode
  swatches: [string, string, string]
  simple: ThemeSimple
  recipe: ThemeRecipe
}

export interface ThemeAtlasOption {
  file: string
  label: string
}

export interface ThemeBaseStatus {
  ready: boolean
  source: ThemeBaseSource
  count: number
  needs: 'violet_launcher' | 'official_launcher' | null
}

export interface ThemeStudioState {
  has_project: boolean
  project_name: string | null
  presets: ThemePreset[]
  atlases: ThemeAtlasOption[]
  busy: boolean
  has_backup: boolean
  bases: {
    modern: ThemeBaseStatus
    official: ThemeBaseStatus
  }
}

export interface ThemeImportBaseResult {
  ok: boolean
  cancelled: boolean
  captured?: number
  error?: string
  state?: ThemeStudioState
}

export interface ThemePreviewResult {
  ready: boolean
  needs?: 'violet_launcher' | 'official_launcher' | null
  atlas?: string
  before?: string
  after?: string
  ms?: number
  width?: number
  height?: number
  base_source?: ThemeBaseSource
}

export interface ThemeProgressEvent {
  done: number
  total: number
  file: string
}

export interface ThemeDoneEvent {
  ok: boolean
  dds_processed?: number
  xml_updated?: number
  xml_replacements?: number
  backup?: string
  elapsed_ms?: number
  has_backup?: boolean
  error?: string
}

export const themeApi = {
  state: (base: ThemeBase = 'modern') => call<ThemeStudioState>('theme_studio_state', base),
  probeBase: (base: ThemeBase) => call<ThemeStudioState>('theme_studio_probe_base', base),
  importBaseFolder: () => call<ThemeImportBaseResult>('theme_studio_import_base_folder'),
  derive: (simple: ThemeSimple) => call<{ recipe: ThemeRecipe }>('theme_studio_derive', simple),
  preview: (recipe: ThemeRecipe, atlas: string | null, crop = true) =>
    call<ThemePreviewResult>('theme_studio_preview', recipe, atlas, crop),
  apply: (recipe: ThemeRecipe, options?: { only_files?: string[]; skip_xml_fonts?: boolean }) =>
    call<{ started: boolean; reason?: string }>('theme_studio_apply', recipe, options ?? {}),
  restoreOriginals: () =>
    call<{ restored: number; has_backup: boolean }>('theme_studio_restore_originals'),
}
