// Ponte tipada do Estúdio de Temas (`src/gf_ui_editor/web_api/theme_studio.py`).
import { call } from '../bridge'
import type { RecipeV2 } from './recipe'

export type ThemeBase = 'modern' | 'official' | 'current'
export type ThemeMode = 'dark' | 'light'
export type ThemeFinish = 'flat' | 'neumorphic' | 'tactile_3d'
export type ThemeHpMode = 'default' | 'harmonize' | 'custom'
export type ThemeBaseSource = 'official_cache' | 'project_backup' | 'project' | 'cached_violet' | 'project_current' | null

export type ThemeMaskRect = [number, number, number, number]
export type ThemeMasksMap = Record<string, ThemeMaskRect[]>

export type ThemeFillDirection = 'diagonal' | 'horizontal' | 'vertical'

/** Degradê que atravessa a janela inteira. */
export interface ThemeFill {
  stops: string[]
  direction: ThemeFillDirection
}

export type ThemePatternKind = 'carbon' | 'grid' | 'diagonal' | 'dots'

/** Trama no fundo das janelas, por cima da cor lisa ou do degradê. */
export interface ThemePattern {
  kind: ThemePatternKind
  /** 10 a 100. */
  strength: number
  size: 1 | 2 | 3
}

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
  brightness?: number
  fill?: ThemeFill | null
  pattern?: ThemePattern | null
  outline?: string
  protected_masks?: ThemeMasksMap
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
  protected_masks?: ThemeMasksMap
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
  has_xmls?: boolean
}

export interface SampledPalette {
  mode: ThemeMode
  surface: string
  accent: string
  trim: string
  swatches: [string, string, string]
  sampled_from: string
}

export interface SavedThemeRecipe {
  simple: ThemeSimple
  recipe: ThemeRecipe
  v2?: RecipeV2
}

export interface ThemeStudioState {
  has_project: boolean
  project_name: string | null
  is_studio_project: boolean
  saved_recipe: SavedThemeRecipe | null
  missing_atlases: string[]
  sampled_palette: SampledPalette | null
  presets: ThemePreset[]
  atlases: ThemeAtlasOption[]
  modules?: string[]
  module_controls?: Record<string, string[]>
  studio_all?: boolean
  busy: boolean
  has_backup: boolean
  bases: {
    modern: ThemeBaseStatus
    official: ThemeBaseStatus
    current?: ThemeBaseStatus
  }
}

export interface ThemeImportBaseResult {
  ok: boolean
  cancelled: boolean
  captured?: number
  error?: string
  state?: ThemeStudioState
}

export interface ThemeSampleResult {
  sampled: SampledPalette
  simple: ThemeSimple
  recipe: ThemeRecipe
}

export interface ThemePreviewResult {
  ready: boolean
  stale?: boolean
  needs?: 'violet_launcher' | 'official_launcher' | null
  atlas?: string
  before?: string
  after?: string
  ms?: number
  width?: number
  height?: number
  base_source?: ThemeBaseSource
}

export interface ThemeWindowPreviewItem {
  id: string
  label: string
  image: string
  width: number
  height: number
}

export interface ThemeWindowsPreviewResult {
  ready: boolean
  stale?: boolean
  windows: ThemeWindowPreviewItem[]
  ms?: number
}

export interface ThemeSceneSpot {
  module: string
  window: string
  x: number
  y: number
  w: number
  h: number
}

export interface ThemeSceneResult {
  stale?: boolean
  width: number
  height: number
  image: string
  spots: ThemeSceneSpot[]
}

export interface ThemeProgressEvent {
  done: number
  total: number
  file: string
}

export interface ThemeDoneEvent {
  ok: boolean
  action?: 'create' | 'full' | 'missing_only'
  created_root?: string
  created_name?: string
  dds_processed?: number
  xml_updated?: number
  xml_replacements?: number
  backup?: string
  elapsed_ms?: number
  has_backup?: boolean
  is_studio_project?: boolean
  error?: string
}

export type HudPlaceId = 'top' | 'bottom' | 'target'

export interface HudModelItem {
  id: string
  name: string
  image: string
}

export const themeApi = {
  state: (base: ThemeBase = 'modern') => call<ThemeStudioState>('theme_studio_state', base),
  probeBase: (base: ThemeBase) => call<ThemeStudioState>('theme_studio_probe_base', base),
  importBaseFolder: () => call<ThemeImportBaseResult>('theme_studio_import_base_folder'),
  derive: (simple: ThemeSimple) => call<{ recipe: ThemeRecipe }>('theme_studio_derive', simple),
  sampleCurrent: () => call<ThemeSampleResult>('theme_studio_sample_current'),
  preview: (recipe: ThemeRecipe, atlas: string | null, crop = true, narrow = false, recipeV2?: RecipeV2 | null) =>
    recipeV2
      ? call<ThemePreviewResult>('theme_studio_preview', recipe, atlas, crop, narrow, recipeV2)
      : call<ThemePreviewResult>('theme_studio_preview', recipe, atlas, crop, narrow),
  previewWindows: (recipeV2: RecipeV2, windows?: string[]) =>
    call<ThemeWindowsPreviewResult>('theme_studio_preview_windows', recipeV2, windows ?? null),
  hudModels: (recipeV2: RecipeV2) => call<{ models: Record<HudPlaceId, HudModelItem[]> }>('theme_studio_hud_models', recipeV2),
  scene: (recipeV2: RecipeV2, focus: string | null) => call<ThemeSceneResult>('theme_studio_scene', recipeV2, focus),
  createProject: (
    name: string,
    recipe: ThemeRecipe,
    simple: ThemeSimple,
    options?: { inherit_layout?: boolean; recipe_v2?: RecipeV2 },
  ) =>
    call<{ started: boolean; reason?: string }>('theme_studio_create_project', name, recipe, simple, options ?? {}),
  apply: (
    recipe: ThemeRecipe,
    options?: {
      mode?: 'full' | 'missing_only'
      simple?: ThemeSimple
      recipe_v2?: RecipeV2
      only_files?: string[]
      skip_xml_fonts?: boolean
    },
  ) => call<{ started: boolean; reason?: string }>('theme_studio_apply', recipe, options ?? {}),
  restoreOriginals: () =>
    call<{ restored: number; has_backup: boolean }>('theme_studio_restore_originals'),
}
