// Estado do painel Estúdio de Temas (aberto, rascunho de controles simples e receitas v1/v2).
import { create } from 'zustand'
import { DEFAULT_RECIPE_V2, type RecipeV2 } from './recipe'
import type { ThemeRecipe, ThemeSimple } from './themeApi'

export const DEFAULT_SIMPLE: ThemeSimple = {
  name: 'Meu Tema',
  base: 'modern',
  mode: 'dark',
  surface: '#1E1F24',
  accent: '#991321',
  trim: '',
  finish: 'neumorphic',
  hp_mode: 'default',
  hp_color: '#D92E47',
  mp_color: '#1B68DB',
  xml_font_sync: true,
  bevel_highlight_strength: 0.58,
  bevel_shadow_strength: 0.72,
  tactile_highlight_strength: 0.42,
  tactile_lip_strength: 0.85,
  surface_variation_strength: 0.3,
}

interface ThemeStudioStore {
  open: boolean
  activePresetId: string | null
  simple: ThemeSimple
  recipe: ThemeRecipe | null
  recipeV2: RecipeV2
  selectedAtlas: string | null
}

export const useThemeStudio = create<ThemeStudioStore>(() => ({
  open: false,
  activePresetId: null,
  simple: { ...DEFAULT_SIMPLE },
  recipe: null,
  recipeV2: DEFAULT_RECIPE_V2,
  selectedAtlas: null,
}))

/** Esquece o tema do projeto que foi fechado: a próxima abertura começa do primeiro preset. */
export function resetThemeStudio(): void {
  useThemeStudio.setState({
    open: false,
    activePresetId: null,
    simple: { ...DEFAULT_SIMPLE },
    recipe: null,
    recipeV2: DEFAULT_RECIPE_V2,
    selectedAtlas: null,
  })
}

export function openThemeStudio(): void {
  useThemeStudio.setState({ open: true })
}

export function closeThemeStudio(): void {
  useThemeStudio.setState({ open: false })
}

export function toggleThemeStudio(): void {
  useThemeStudio.setState((state) => ({ open: !state.open }))
}
