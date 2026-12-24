// Tipos, padrões, validação e conversão da receita v2 (`design/CONTRATO-RECEITA.md`).
import type { ThemeFillDirection, ThemePatternKind, ThemeRecipe, ThemeSimple } from './themeApi'
import { mixHex, toHex } from './shapes'
import flagImgUrl from './assets/bandeira.jpg'
import sailsImgUrl from './assets/velas.jpg'
import sceneBgUrl from './assets/cena.jpg'

export const RECIPE_SCHEMA_VERSION = 2 as const

export type WindowFillMode = 'flat' | 'gradient'
export type TitleStyle = 'band' | 'plate' | 'line'
export type TitleAlign = 'center' | 'left'
export type CornerShape = 'square' | 'chamfer' | 'notch' | 'cut' | 'step' | 'round'
export type CornerWhere = 'all' | 'top' | 'bottom' | 'diagonal'
export type CornerOrnament = 'none' | 'bracket' | 'rivet' | 'crystal' | 'leaf'
export type PatternKindV2 = 'none' | 'carbon' | 'grid' | 'diamond' | 'lines' | 'dots' | 'planks'
export type ButtonShape = 'square' | 'pill' | 'chamfer' | 'notch' | 'point'
export type ButtonFill = 'gradient' | 'flat' | 'outline'
export type TopButtonShape = 'square' | 'round' | 'diamond' | 'crystal' | 'symbol'
export type SlotShape = 'square' | 'soft' | 'circle'
export type CharacterLayout = 'columns' | 'side' | 'full'
export type HudPhotoShape = 'square' | 'round' | 'crystal' | 'helm' | 'shield' | 'diamond' | 'heart'
export type HudPlateShape = 'straight' | 'chamfer' | 'blade' | 'ribbon' | 'wing'
export type HudChargeShape = 'diamond' | 'round' | 'square' | 'star' | 'heart' | 'crystal'
export type IconColorMode = 'multi' | 'single'
export type MedalShape = 'crystal' | 'round' | 'helm' | 'diamond' | 'shield' | 'heart' | 'square'

export interface RecipeWindow {
  fill: WindowFillMode
  color: string
  color2: string
  panel: string
  border: string
  borderWidth: number
}

export interface RecipeTitle {
  style: TitleStyle
  top: string
  bottom: string
  line: boolean
  lineColor: string
  align: TitleAlign
}

export interface RecipeCorners {
  shape: CornerShape
  size: number
  where: CornerWhere
  ornament: CornerOrnament
  ornamentColor: string
}

export interface RecipePattern {
  kind: PatternKindV2
  color: string
  strength: number
  size: number
  onTitle: boolean
}

export interface RecipeButtons {
  shape: ButtonShape
  fill: ButtonFill
  color: string
}

export interface RecipeTopButtons {
  shape: TopButtonShape
  color: string
  redClose: boolean
}

export interface RecipeSlots {
  color: string
  border: string
  shape: SlotShape
}

export interface RecipeCharacter {
  image: string | null
  opacity: number
  veil: number
  layout: CharacterLayout
}

/** Onde fica a placa do personagem (nome, HP, MP): ao lado da foto ou acima da barra de skills. */
export type HudPlace = 'top' | 'bottom'

export interface RecipeHud {
  place: HudPlace
  /** Modelo escolhido em cada lugar (os ids vêm do editor; um desconhecido vira o de partida). */
  topModel: string
  bottomModel: string
  targetModel: string
  photo: HudPhotoShape
  plate: HudPlateShape
  targetPhoto: HudPhotoShape
  targetPlate: HudPlateShape
  hp: string
  mp: string
  exp: string
  charges: HudChargeShape
}

export interface RecipeIcons {
  mode: IconColorMode
  color: string
  medal: MedalShape
}

export interface RecipeText {
  color: string
  titleColor: string
  sign: string
}

export type WindowOverrideModuleId =
  | 'window'
  | 'title'
  | 'corners'
  | 'pattern'
  | 'buttons'
  | 'topButtons'
  | 'slots'

/** Imagem de fundo de uma janela, embutida na receita (data URL). */
export interface WindowImage {
  image: string
  area: 'window' | 'panel'
  opacity: number
  veil: number
  x: number
  y: number
  zoom: number
}

export type ModuleId =
  | 'images'
  | WindowOverrideModuleId
  | 'character'
  | 'hud'
  | 'icons'
  | 'text'

export type StudioPartId = 'base' | ModuleId

export interface WindowOverride {
  window?: Partial<RecipeWindow>
  title?: Partial<RecipeTitle>
  corners?: Partial<RecipeCorners>
  pattern?: Partial<RecipePattern>
  buttons?: Partial<RecipeButtons>
  topButtons?: Partial<RecipeTopButtons>
  slots?: Partial<RecipeSlots>
}

export interface RecipeV2 {
  schema: 2
  name: string
  window: RecipeWindow
  title: RecipeTitle
  corners: RecipeCorners
  pattern: RecipePattern
  buttons: RecipeButtons
  topButtons: RecipeTopButtons
  slots: RecipeSlots
  images?: Record<string, WindowImage>
  character: RecipeCharacter
  hud: RecipeHud
  icons: RecipeIcons
  text: RecipeText
  windows: Record<string, WindowOverride>
}

export interface ResolvedWindowRecipe {
  window: RecipeWindow
  title: RecipeTitle
  corners: RecipeCorners
  pattern: RecipePattern
  buttons: RecipeButtons
  topButtons: RecipeTopButtons
  slots: RecipeSlots
}

export const ALL_MODULE_IDS: readonly ModuleId[] = [
  'window',
  'title',
  'corners',
  'pattern',
  'buttons',
  'topButtons',
  'slots',
  'character',
  'hud',
  'icons',
  'text',
]

export const WINDOW_OVERRIDE_MODULES: readonly WindowOverrideModuleId[] = [
  'window',
  'title',
  'corners',
  'pattern',
  'buttons',
  'topButtons',
  'slots',
]

export const DESIGN_PRESET_REQUIRED_MODULES: readonly ModuleId[] = [
  'window',
  'title',
  'corners',
  'pattern',
  'buttons',
  'topButtons',
  'slots',
  'character',
  'hud',
  'icons',
  'text',
]

export const SCENE_BACKGROUND_URL = sceneBgUrl

export const CHARACTER_IMAGE_ASSETS: Record<string, string> = {
  bandeira: flagImgUrl,
  velas: sailsImgUrl,
  cena: sceneBgUrl,
}

export function resolveCharacterImageUrl(image: string | null, uploadUrl: string | null): string | null {
  if (!image) return null
  if (image === 'upload') return uploadUrl
  if (image in CHARACTER_IMAGE_ASSETS) return CHARACTER_IMAGE_ASSETS[image]
  if (image.startsWith('data:') || image.startsWith('blob:') || image.startsWith('http') || image.startsWith('/') || image.startsWith('./')) {
    return image
  }
  return null
}

export interface SceneWindowSpec {
  id: string
  label: string
  title: string
  x: number
  y: number
  w: number
  h: number
  kind: 'character' | 'shop' | 'bag' | 'alert' | 'bar'
}

// Janelas exibidas na cena "No jogo" (IDs correspondem aos XMLs do jogo sem extensão).
export const SCENE_WINDOWS: readonly SceneWindowSpec[] = [
  { id: 'SelfEquipment', label: 'Personagem', title: 'Personagem - Druida 100', x: 14, y: 112, w: 402, h: 420, kind: 'character' },
  { id: 'ItemMallHot', label: 'Loja de Itens', title: 'Loja de Itens', x: 432, y: 112, w: 442, h: 192, kind: 'shop' },
  { id: 'Inventory', label: 'Mochila', title: 'Mochila', x: 432, y: 320, w: 304, h: 180, kind: 'bag' },
  { id: 'MessageBox', label: 'Aviso', title: 'Aviso', x: 752, y: 320, w: 122, h: 130, kind: 'alert' },
  { id: 'Menu', label: 'Barra de atalhos', title: '', x: 170, y: 556, w: 560, h: 68, kind: 'bar' },
]

export const DEFAULT_RECIPE_V2: RecipeV2 = {
  schema: 2,
  name: 'Forja',
  window: {
    fill: 'gradient',
    color: '#1a1c22',
    color2: '#101116',
    panel: '#0d0e12',
    border: '#07080a',
    borderWidth: 2,
  },
  title: {
    style: 'band',
    top: '#2b2e37',
    bottom: '#16181d',
    line: true,
    lineColor: '#f07a1f',
    align: 'center',
  },
  corners: {
    shape: 'chamfer',
    size: 8,
    where: 'all',
    ornament: 'none',
    ornamentColor: '#f07a1f',
  },
  pattern: {
    kind: 'carbon',
    color: '#ffffff',
    strength: 14,
    size: 12,
    onTitle: false,
  },
  buttons: {
    shape: 'chamfer',
    fill: 'gradient',
    color: '#34383f',
  },
  topButtons: {
    shape: 'square',
    color: '#f07a1f',
    redClose: false,
  },
  slots: {
    color: '#0b0c0f',
    border: '#343843',
    shape: 'square',
  },
  character: {
    image: null,
    opacity: 85,
    veil: 25,
    layout: 'columns',
  },
  hud: {
    place: 'top',
    topModel: 'padrao',
    bottomModel: 'faixa',
    targetModel: 'padrao',
    photo: 'square',
    plate: 'chamfer',
    targetPhoto: 'square',
    targetPlate: 'chamfer',
    hp: '#d8401f',
    mp: '#2f7fd6',
    exp: '#f07a1f',
    charges: 'diamond',
  },
  icons: {
    mode: 'multi',
    color: '#f07a1f',
    medal: 'crystal',
  },
  text: {
    color: '#eceef3',
    titleColor: '#ffb27a',
    sign: 'Forja',
  },
  windows: {},
}

// Estado "Ver antes": aparência original da UI Violet.
export const VIOLET_RECIPE_V2: RecipeV2 = {
  ...DEFAULT_RECIPE_V2,
  name: 'UI Violet',
  window: { fill: 'flat', color: '#4b2482', color2: '#4b2482', panel: '#2f1260', border: '#1a0838', borderWidth: 1 },
  title: { style: 'band', top: '#2a0f5e', bottom: '#14062f', line: true, lineColor: '#7c5aa8', align: 'center' },
  corners: { shape: 'square', size: 8, where: 'all', ornament: 'none', ornamentColor: '#7c5aa8' },
  pattern: { kind: 'none', color: '#ffffff', strength: 14, size: 12, onTitle: false },
  buttons: { shape: 'square', fill: 'gradient', color: '#5d2f9c' },
  topButtons: { shape: 'square', color: '#8f6fc4', redClose: false },
  slots: { color: '#220c48', border: '#6f4aa6', shape: 'square' },
  character: { image: null, opacity: 85, veil: 25, layout: 'columns' },
  hud: { place: 'top', topModel: 'padrao', bottomModel: 'faixa', targetModel: 'padrao', photo: 'square', plate: 'straight', targetPhoto: 'square', targetPlate: 'straight', hp: '#d8401f', mp: '#2f7fd6', exp: '#7c5aa8', charges: 'round' },
  icons: { mode: 'single', color: '#c9b2ee', medal: 'round' },
  text: { color: '#f1eaff', titleColor: '#f1eaff', sign: '' },
  windows: {},
}

export interface DesignPreset {
  id: string
  name: string
  mode: 'dark' | 'light'
  recipe: RecipeV2
}

type DeepPartialRecipe = {
  name?: string
  window?: Partial<RecipeWindow>
  title?: Partial<RecipeTitle>
  corners?: Partial<RecipeCorners>
  pattern?: Partial<RecipePattern>
  buttons?: Partial<RecipeButtons>
  topButtons?: Partial<RecipeTopButtons>
  slots?: Partial<RecipeSlots>
  character?: Partial<RecipeCharacter>
  hud?: Partial<RecipeHud>
  icons?: Partial<RecipeIcons>
  text?: Partial<RecipeText>
}

function buildDesignRecipe(name: string, patch: DeepPartialRecipe): RecipeV2 {
  return {
    schema: 2,
    name,
    window: { ...DEFAULT_RECIPE_V2.window, ...patch.window },
    title: { ...DEFAULT_RECIPE_V2.title, ...patch.title },
    corners: { ...DEFAULT_RECIPE_V2.corners, ...patch.corners },
    pattern: { ...DEFAULT_RECIPE_V2.pattern, ...patch.pattern },
    buttons: { ...DEFAULT_RECIPE_V2.buttons, ...patch.buttons },
    topButtons: { ...DEFAULT_RECIPE_V2.topButtons, ...patch.topButtons },
    slots: { ...DEFAULT_RECIPE_V2.slots, ...patch.slots },
    character: { ...DEFAULT_RECIPE_V2.character, ...patch.character },
    hud: { ...DEFAULT_RECIPE_V2.hud, ...patch.hud },
    icons: { ...DEFAULT_RECIPE_V2.icons, ...patch.icons },
    text: { ...DEFAULT_RECIPE_V2.text, ...patch.text },
    windows: {},
  }
}

export const DESIGN_PRESETS: readonly DesignPreset[] = [
  {
    id: 'design_forja',
    name: 'Forja',
    mode: 'dark',
    recipe: buildDesignRecipe('Forja', {}),
  },
  {
    id: 'design_blueprint',
    name: 'Blueprint',
    mode: 'dark',
    recipe: buildDesignRecipe('Blueprint', {
      window: { color: '#0f3157', color2: '#0a2340', panel: '#0a2038', border: '#5fb4f0', borderWidth: 1 },
      title: { top: '#174a7e', bottom: '#103660', lineColor: '#8fd0ff', style: 'line' },
      corners: { shape: 'cut', size: 7, ornamentColor: '#8fd0ff' },
      pattern: { kind: 'grid', color: '#8fd0ff', strength: 30, size: 14 },
      buttons: { color: '#1c5c99', shape: 'square', fill: 'outline' },
      topButtons: { color: '#8fd0ff', shape: 'symbol' },
      slots: { color: '#081a2e', border: '#3f86bf' },
      hud: { hp: '#ff6b5e', mp: '#4fb0ff', exp: '#8fd0ff', charges: 'square', plate: 'straight', targetPlate: 'straight' },
      icons: { mode: 'single', color: '#8fd0ff', medal: 'square' },
      text: { color: '#e8f4ff', titleColor: '#bfe4ff', sign: 'Blueprint' },
    }),
  },
  {
    id: 'design_capitania',
    name: 'Capitania',
    mode: 'dark',
    recipe: buildDesignRecipe('Capitania', {
      window: { color: '#4a2f1c', color2: '#33200f', panel: '#0d2b33', border: '#c99a45', borderWidth: 2 },
      title: { top: '#7a2420', bottom: '#4f1513', lineColor: '#e6bd68' },
      corners: { shape: 'notch', size: 13, ornament: 'rivet', ornamentColor: '#e6bd68' },
      pattern: { kind: 'planks', color: '#d49a5a', strength: 45, size: 13 },
      buttons: { color: '#7b5426', shape: 'notch' },
      topButtons: { color: '#e6bd68', shape: 'round', redClose: true },
      slots: { color: '#0a2026', border: '#8a6a35' },
      character: { image: 'bandeira', opacity: 90, veil: 22 },
      hud: { photo: 'helm', plate: 'ribbon', targetPhoto: 'round', targetPlate: 'ribbon', hp: '#c9352b', mp: '#2b8fa8', exp: '#e6bd68', charges: 'round' },
      icons: { color: '#e6bd68', medal: 'helm' },
      text: { color: '#fff3da', titleColor: '#ffe2a0', sign: 'Capitania' },
    }),
  },
  {
    id: 'design_cristal',
    name: 'Cristal',
    mode: 'dark',
    recipe: buildDesignRecipe('Cristal', {
      window: { color: '#26384f', color2: '#17202f', panel: '#111a28', border: '#a9e6f2', borderWidth: 1 },
      title: { top: '#4a7f9d', bottom: '#2c4766', lineColor: '#d5f8ff' },
      corners: { shape: 'chamfer', size: 14, where: 'diagonal', ornament: 'crystal', ornamentColor: '#bff2fb' },
      pattern: { kind: 'diamond', color: '#c5f1ff', strength: 14, size: 22 },
      buttons: { color: '#3b6d8c', shape: 'point' },
      topButtons: { color: '#7fdcec', shape: 'diamond' },
      slots: { color: '#0e1622', border: '#54809a' },
      hud: { photo: 'crystal', plate: 'blade', targetPhoto: 'crystal', targetPlate: 'blade', hp: '#d6456f', mp: '#45b7dc', exp: '#a9e6f2', charges: 'diamond' },
      icons: { color: '#a9e6f2', medal: 'diamond' },
      text: { color: '#f0fbff', titleColor: '#e2fbff', sign: 'Cristal' },
    }),
  },
  {
    id: 'design_neon',
    name: 'Neon',
    mode: 'dark',
    recipe: buildDesignRecipe('Neon', {
      window: { color: '#171432', color2: '#0b0a1c', panel: '#0a0918', border: '#ff3d9a', borderWidth: 1 },
      title: { top: '#3a1c6b', bottom: '#1b1440', lineColor: '#34e5ff', style: 'plate' },
      corners: { shape: 'step', size: 12, where: 'diagonal', ornamentColor: '#34e5ff' },
      pattern: { kind: 'lines', color: '#34e5ff', strength: 12, size: 14 },
      buttons: { color: '#c22a80', shape: 'point', fill: 'outline' },
      topButtons: { color: '#34e5ff', shape: 'symbol' },
      slots: { color: '#0b0a1a', border: '#5a3f9e' },
      hud: { photo: 'diamond', plate: 'wing', targetPhoto: 'crystal', targetPlate: 'blade', hp: '#ff3d7a', mp: '#34c8ff', exp: '#ffe14d', charges: 'star' },
      icons: { color: '#34e5ff', medal: 'crystal' },
      text: { color: '#f4f0ff', titleColor: '#ffd9ee', sign: 'Lua de Neon' },
    }),
  },
  {
    id: 'design_agente_rosa',
    name: 'Agente Rosa',
    mode: 'light',
    recipe: buildDesignRecipe('Agente Rosa', {
      window: { color: '#f7c6d5', color2: '#efa9c0', panel: '#7a2f4c', border: '#b8476f', borderWidth: 2 },
      title: { top: '#e86f98', bottom: '#cf4f7c', lineColor: '#fff0f5' },
      corners: { shape: 'round', size: 14, ornament: 'leaf', ornamentColor: '#fff0f5' },
      pattern: { kind: 'dots', color: '#ffffff', strength: 60, size: 16 },
      buttons: { color: '#c9406f', shape: 'pill' },
      topButtons: { color: '#ffe08a', shape: 'round' },
      slots: { color: '#5f2239', border: '#e58fae', shape: 'soft' },
      hud: { photo: 'heart', plate: 'chamfer', targetPhoto: 'round', targetPlate: 'chamfer', hp: '#e0305f', mp: '#5d8fe0', exp: '#ffcf5c', charges: 'heart' },
      icons: { mode: 'single', color: '#8c2349', medal: 'heart' },
      text: { color: '#4a1229', titleColor: '#ffffff', sign: 'Agente Rosa' },
    }),
  },
]

const HEX_RE = /^#[0-9a-fA-F]{6}$/
const HEX3_RE = /^#[0-9a-fA-F]{3}$/

function cleanHex(value: unknown, fallback: string): string {
  if (typeof value !== 'string') return fallback
  const trimmed = value.trim()
  if (HEX_RE.test(trimmed)) return trimmed.toLowerCase()
  if (HEX3_RE.test(trimmed)) {
    return `#${trimmed[1]}${trimmed[1]}${trimmed[2]}${trimmed[2]}${trimmed[3]}${trimmed[3]}`.toLowerCase()
  }
  return fallback
}

function isValidHex(value: unknown): boolean {
  return cleanHex(value, '') !== ''
}

function cleanInt(value: unknown, lo: number, hi: number, fallback: number): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback
  const rounded = Math.round(value)
  return rounded >= lo && rounded <= hi ? rounded : fallback
}

function isValidInt(value: unknown, lo: number, hi: number): boolean {
  if (typeof value !== 'number' || !Number.isFinite(value)) return false
  const rounded = Math.round(value)
  return rounded >= lo && rounded <= hi
}

function cleanEnum<T extends string>(value: unknown, allowed: readonly T[], fallback: T): T {
  return typeof value === 'string' && (allowed as readonly string[]).includes(value) ? (value as T) : fallback
}

function cleanBool(value: unknown, fallback: boolean): boolean {
  return typeof value === 'boolean' ? value : fallback
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}
}

const ENUMS = {
  windowFill: ['flat', 'gradient'] as const,
  titleStyle: ['band', 'plate', 'line'] as const,
  titleAlign: ['center', 'left'] as const,
  cornerShape: ['square', 'chamfer', 'notch', 'cut', 'step', 'round'] as const,
  cornerWhere: ['all', 'top', 'bottom', 'diagonal'] as const,
  cornerOrnament: ['none', 'bracket', 'rivet', 'crystal', 'leaf'] as const,
  patternKind: ['none', 'carbon', 'grid', 'diamond', 'lines', 'dots', 'planks'] as const,
  buttonShape: ['square', 'pill', 'chamfer', 'notch', 'point'] as const,
  buttonFill: ['gradient', 'flat', 'outline'] as const,
  topButtonShape: ['square', 'round', 'diamond', 'crystal', 'symbol'] as const,
  slotShape: ['square', 'soft', 'circle'] as const,
  characterLayout: ['columns', 'side', 'full'] as const,
  hudPlace: ['top', 'bottom'] as const,
  hudPhoto: ['square', 'round', 'crystal', 'helm', 'shield', 'diamond', 'heart'] as const,
  hudPlate: ['straight', 'chamfer', 'blade', 'ribbon', 'wing'] as const,
  hudCharges: ['diamond', 'round', 'square', 'star', 'heart', 'crystal'] as const,
  iconMode: ['multi', 'single'] as const,
  medal: ['crystal', 'round', 'helm', 'diamond', 'shield', 'heart', 'square'] as const,
}

function validateWindowOverride(raw: unknown): WindowOverride | null {
  const src = asRecord(raw)
  const out: WindowOverride = {}
  const w = asRecord(src.window)
  if (Object.keys(w).length) {
    const clean: Partial<RecipeWindow> = {}
    if (typeof w.fill === 'string' && (ENUMS.windowFill as readonly string[]).includes(w.fill)) clean.fill = w.fill as WindowFillMode
    if (isValidHex(w.color)) clean.color = cleanHex(w.color, DEFAULT_RECIPE_V2.window.color)
    if (isValidHex(w.color2)) clean.color2 = cleanHex(w.color2, DEFAULT_RECIPE_V2.window.color2)
    if (isValidHex(w.panel)) clean.panel = cleanHex(w.panel, DEFAULT_RECIPE_V2.window.panel)
    if (isValidHex(w.border)) clean.border = cleanHex(w.border, DEFAULT_RECIPE_V2.window.border)
    if (isValidInt(w.borderWidth, 1, 4)) clean.borderWidth = cleanInt(w.borderWidth, 1, 4, DEFAULT_RECIPE_V2.window.borderWidth)
    if (Object.keys(clean).length) out.window = clean
  }
  const ti = asRecord(src.title)
  if (Object.keys(ti).length) {
    const clean: Partial<RecipeTitle> = {}
    if (typeof ti.style === 'string' && (ENUMS.titleStyle as readonly string[]).includes(ti.style)) clean.style = ti.style as TitleStyle
    if (isValidHex(ti.top)) clean.top = cleanHex(ti.top, DEFAULT_RECIPE_V2.title.top)
    if (isValidHex(ti.bottom)) clean.bottom = cleanHex(ti.bottom, DEFAULT_RECIPE_V2.title.bottom)
    if (typeof ti.line === 'boolean') clean.line = ti.line
    if (isValidHex(ti.lineColor)) clean.lineColor = cleanHex(ti.lineColor, DEFAULT_RECIPE_V2.title.lineColor)
    if (typeof ti.align === 'string' && (ENUMS.titleAlign as readonly string[]).includes(ti.align)) clean.align = ti.align as TitleAlign
    if (Object.keys(clean).length) out.title = clean
  }
  const co = asRecord(src.corners)
  if (Object.keys(co).length) {
    const clean: Partial<RecipeCorners> = {}
    if (typeof co.shape === 'string' && (ENUMS.cornerShape as readonly string[]).includes(co.shape)) clean.shape = co.shape as CornerShape
    if (isValidInt(co.size, 4, 22)) clean.size = cleanInt(co.size, 4, 22, DEFAULT_RECIPE_V2.corners.size)
    if (typeof co.where === 'string' && (ENUMS.cornerWhere as readonly string[]).includes(co.where)) clean.where = co.where as CornerWhere
    if (typeof co.ornament === 'string' && (ENUMS.cornerOrnament as readonly string[]).includes(co.ornament)) clean.ornament = co.ornament as CornerOrnament
    if (isValidHex(co.ornamentColor)) clean.ornamentColor = cleanHex(co.ornamentColor, DEFAULT_RECIPE_V2.corners.ornamentColor)
    if (Object.keys(clean).length) out.corners = clean
  }
  const pa = asRecord(src.pattern)
  if (Object.keys(pa).length) {
    const clean: Partial<RecipePattern> = {}
    if (typeof pa.kind === 'string' && (ENUMS.patternKind as readonly string[]).includes(pa.kind)) clean.kind = pa.kind as PatternKindV2
    if (isValidHex(pa.color)) clean.color = cleanHex(pa.color, DEFAULT_RECIPE_V2.pattern.color)
    if (isValidInt(pa.strength, 0, 100)) clean.strength = cleanInt(pa.strength, 0, 100, DEFAULT_RECIPE_V2.pattern.strength)
    if (isValidInt(pa.size, 8, 36)) clean.size = cleanInt(pa.size, 8, 36, DEFAULT_RECIPE_V2.pattern.size)
    if (typeof pa.onTitle === 'boolean') clean.onTitle = pa.onTitle
    if (Object.keys(clean).length) out.pattern = clean
  }
  const bt = asRecord(src.buttons)
  if (Object.keys(bt).length) {
    const clean: Partial<RecipeButtons> = {}
    if (typeof bt.shape === 'string' && (ENUMS.buttonShape as readonly string[]).includes(bt.shape)) clean.shape = bt.shape as ButtonShape
    if (typeof bt.fill === 'string' && (ENUMS.buttonFill as readonly string[]).includes(bt.fill)) clean.fill = bt.fill as ButtonFill
    if (isValidHex(bt.color)) clean.color = cleanHex(bt.color, DEFAULT_RECIPE_V2.buttons.color)
    if (Object.keys(clean).length) out.buttons = clean
  }
  const tb = asRecord(src.topButtons)
  if (Object.keys(tb).length) {
    const clean: Partial<RecipeTopButtons> = {}
    if (typeof tb.shape === 'string' && (ENUMS.topButtonShape as readonly string[]).includes(tb.shape)) clean.shape = tb.shape as TopButtonShape
    if (isValidHex(tb.color)) clean.color = cleanHex(tb.color, DEFAULT_RECIPE_V2.topButtons.color)
    if (typeof tb.redClose === 'boolean') clean.redClose = tb.redClose
    if (Object.keys(clean).length) out.topButtons = clean
  }
  const sl = asRecord(src.slots)
  if (Object.keys(sl).length) {
    const clean: Partial<RecipeSlots> = {}
    if (isValidHex(sl.color)) clean.color = cleanHex(sl.color, DEFAULT_RECIPE_V2.slots.color)
    if (isValidHex(sl.border)) clean.border = cleanHex(sl.border, DEFAULT_RECIPE_V2.slots.border)
    if (typeof sl.shape === 'string' && (ENUMS.slotShape as readonly string[]).includes(sl.shape)) clean.shape = sl.shape as SlotShape
    if (Object.keys(clean).length) out.slots = clean
  }
  return Object.keys(out).length ? out : null
}

/** Normaliza qualquer entrada em uma RecipeV2 válida sem nunca lançar exceção. */
function cleanModel(value: unknown, fallback: string): string {
  return typeof value === 'string' && /^[a-z0-9-]{1,40}$/.test(value) ? value : fallback
}

function keepHud({ place, topModel, bottomModel, targetModel }: RecipeHud) {
  return { place, topModel, bottomModel, targetModel }
}

function validateImages(raw: unknown): Record<string, WindowImage> | null {
  const out: Record<string, WindowImage> = {}
  for (const [id, value] of Object.entries(asRecord(raw))) {
    const item = asRecord(value)
    if (typeof item.image !== 'string' || !/^data:image\/(jpeg|png|webp);base64,/.test(item.image)) continue
    out[id] = {
      image: item.image,
      area: item.area === 'panel' ? 'panel' : 'window',
      opacity: cleanInt(item.opacity, 10, 100, 85),
      veil: cleanInt(item.veil, 0, 100, 30),
      x: cleanInt(item.x, 0, 100, 50),
      y: cleanInt(item.y, 0, 100, 50),
      zoom: cleanInt(item.zoom, 100, 400, 100),
    }
  }
  return Object.keys(out).length ? out : null
}

export function validateRecipeV2(raw: unknown): RecipeV2 {
  const images = validateImages(asRecord(raw).images)
  const data = asRecord(raw)
  const d = DEFAULT_RECIPE_V2
  const w = asRecord(data.window)
  const ti = asRecord(data.title)
  const co = asRecord(data.corners)
  const pa = asRecord(data.pattern)
  const bt = asRecord(data.buttons)
  const tb = asRecord(data.topButtons)
  const sl = asRecord(data.slots)
  const ch = asRecord(data.character)
  const hu = asRecord(data.hud)
  const ic = asRecord(data.icons)
  const tx = asRecord(data.text)
  const rawWindows = asRecord(data.windows)

  const windows: Record<string, WindowOverride> = {}
  for (const [rawKey, rawVal] of Object.entries(rawWindows)) {
    let stem = rawKey.trim()
    if (stem.toLowerCase().endsWith('.xml')) stem = stem.slice(0, -4)
    if (!stem || stem.includes('/') || stem.includes('\\')) continue
    const clean = validateWindowOverride(rawVal)
    if (clean) windows[stem] = clean
  }

  const name = typeof data.name === 'string' && data.name.trim() ? data.name.trim() : d.name
  const charImage = typeof ch.image === 'string' && ch.image.trim() ? ch.image.trim() : null

  return {
    schema: 2,
    name,
    window: {
      fill: cleanEnum(w.fill, ENUMS.windowFill, d.window.fill),
      color: cleanHex(w.color, d.window.color),
      color2: cleanHex(w.color2, d.window.color2),
      panel: cleanHex(w.panel, d.window.panel),
      border: cleanHex(w.border, d.window.border),
      borderWidth: cleanInt(w.borderWidth, 1, 4, d.window.borderWidth),
    },
    title: {
      style: cleanEnum(ti.style, ENUMS.titleStyle, d.title.style),
      top: cleanHex(ti.top, d.title.top),
      bottom: cleanHex(ti.bottom, d.title.bottom),
      line: cleanBool(ti.line, d.title.line),
      lineColor: cleanHex(ti.lineColor, d.title.lineColor),
      align: cleanEnum(ti.align, ENUMS.titleAlign, d.title.align),
    },
    corners: {
      shape: cleanEnum(co.shape, ENUMS.cornerShape, d.corners.shape),
      size: cleanInt(co.size, 4, 22, d.corners.size),
      where: cleanEnum(co.where, ENUMS.cornerWhere, d.corners.where),
      ornament: cleanEnum(co.ornament, ENUMS.cornerOrnament, d.corners.ornament),
      ornamentColor: cleanHex(co.ornamentColor, d.corners.ornamentColor),
    },
    pattern: {
      kind: cleanEnum(pa.kind, ENUMS.patternKind, d.pattern.kind),
      color: cleanHex(pa.color, d.pattern.color),
      strength: cleanInt(pa.strength, 0, 100, d.pattern.strength),
      size: cleanInt(pa.size, 8, 36, d.pattern.size),
      onTitle: cleanBool(pa.onTitle, d.pattern.onTitle),
    },
    buttons: {
      shape: cleanEnum(bt.shape, ENUMS.buttonShape, d.buttons.shape),
      fill: cleanEnum(bt.fill, ENUMS.buttonFill, d.buttons.fill),
      color: cleanHex(bt.color, d.buttons.color),
    },
    topButtons: {
      shape: cleanEnum(tb.shape, ENUMS.topButtonShape, d.topButtons.shape),
      color: cleanHex(tb.color, d.topButtons.color),
      redClose: cleanBool(tb.redClose, d.topButtons.redClose),
    },
    slots: {
      color: cleanHex(sl.color, d.slots.color),
      border: cleanHex(sl.border, d.slots.border),
      shape: cleanEnum(sl.shape, ENUMS.slotShape, d.slots.shape),
    },
    character: {
      image: charImage,
      opacity: cleanInt(ch.opacity, 10, 100, d.character.opacity),
      veil: cleanInt(ch.veil, 0, 100, d.character.veil),
      layout: cleanEnum(ch.layout, ENUMS.characterLayout, d.character.layout),
    },
    hud: {
      place: cleanEnum(hu.place, ENUMS.hudPlace, d.hud.place),
      topModel: cleanModel(hu.topModel, d.hud.topModel),
      bottomModel: cleanModel(hu.bottomModel, d.hud.bottomModel),
      targetModel: cleanModel(hu.targetModel, d.hud.targetModel),
      photo: cleanEnum(hu.photo, ENUMS.hudPhoto, d.hud.photo),
      plate: cleanEnum(hu.plate, ENUMS.hudPlate, d.hud.plate),
      targetPhoto: cleanEnum(hu.targetPhoto, ENUMS.hudPhoto, d.hud.targetPhoto),
      targetPlate: cleanEnum(hu.targetPlate, ENUMS.hudPlate, d.hud.targetPlate),
      hp: cleanHex(hu.hp, d.hud.hp),
      mp: cleanHex(hu.mp, d.hud.mp),
      exp: cleanHex(hu.exp, d.hud.exp),
      charges: cleanEnum(hu.charges, ENUMS.hudCharges, d.hud.charges),
    },
    icons: {
      mode: cleanEnum(ic.mode, ENUMS.iconMode, d.icons.mode),
      color: cleanHex(ic.color, d.icons.color),
      medal: cleanEnum(ic.medal, ENUMS.medal, d.icons.medal),
    },
    text: {
      color: cleanHex(tx.color, d.text.color),
      titleColor: cleanHex(tx.titleColor, d.text.titleColor),
      sign: typeof tx.sign === 'string' ? tx.sign.slice(0, 40) : d.text.sign,
    },
    ...(images ? { images } : {}),
    windows,
  }
}

export function resolveWindowRecipe(recipe: RecipeV2, windowId: string): ResolvedWindowRecipe {
  const ov = recipe.windows[windowId]
  return {
    window: { ...recipe.window, ...ov?.window },
    title: { ...recipe.title, ...ov?.title },
    corners: { ...recipe.corners, ...ov?.corners },
    pattern: { ...recipe.pattern, ...ov?.pattern },
    buttons: { ...recipe.buttons, ...ov?.buttons },
    topButtons: { ...recipe.topButtons, ...ov?.topButtons },
    slots: { ...recipe.slots, ...ov?.slots },
  }
}

const V2_TO_ENGINE_PATTERN: Partial<Record<PatternKindV2, ThemePatternKind>> = {
  carbon: 'carbon',
  grid: 'grid',
  lines: 'diagonal',
  dots: 'dots',
}

const ENGINE_TO_V2_PATTERN: Record<ThemePatternKind, PatternKindV2> = {
  carbon: 'carbon',
  grid: 'grid',
  diagonal: 'lines',
  dots: 'dots',
}

export function v2PatternSizeToEngine(size: number): 1 | 2 | 3 {
  if (size <= 14) return 1
  if (size <= 24) return 2
  return 3
}

export function enginePatternSizeToV2(size: number | undefined): number {
  if (size === 2) return 20
  if (size === 3) return 30
  return 12
}

/** Traduz RecipeV2 para o formato `ThemeSimple` que `theme_engine.py` aplica. */
export function recipeV2ToSimple(recipe: RecipeV2, prev: ThemeSimple): ThemeSimple {
  const v2 = validateRecipeV2(recipe)
  const direction: ThemeFillDirection = prev.fill?.direction ?? 'diagonal'
  let fill = prev.fill ?? null
  if (v2.window.fill === 'gradient') {
    const prevStops = prev.fill?.stops ?? []
    const stops =
      prevStops.length >= 3 && prevStops.length <= 5
        ? [v2.window.color.toUpperCase(), ...prevStops.slice(1, -1), v2.window.color2.toUpperCase()]
        : [v2.window.color.toUpperCase(), v2.window.color2.toUpperCase()]
    fill = { stops, direction }
  } else {
    fill = null
  }

  const engineKind = V2_TO_ENGINE_PATTERN[v2.pattern.kind]
  const pattern =
    engineKind && v2.pattern.strength > 0
      ? {
          kind: engineKind,
          strength: Math.max(10, Math.min(100, Math.round(v2.pattern.strength))),
          size: v2PatternSizeToEngine(v2.pattern.size),
        }
      : null

  const borderUpper = v2.window.border.toUpperCase()
  const outline =
    prev.outline || borderUpper !== DEFAULT_RECIPE_V2.window.border.toUpperCase() ? borderUpper : ''

  const hpUpper = v2.hud.hp.toUpperCase()
  const mpUpper = v2.hud.mp.toUpperCase()
  const hpMode =
    prev.hp_mode === 'default' &&
    (hpUpper !== DEFAULT_RECIPE_V2.hud.hp.toUpperCase() && hpUpper !== '#D92E47' ||
      mpUpper !== DEFAULT_RECIPE_V2.hud.mp.toUpperCase() && mpUpper !== '#1B68DB')
      ? 'custom'
      : prev.hp_mode

  return {
    ...prev,
    name: v2.name,
    surface: v2.window.color.toUpperCase(),
    accent: v2.buttons.color.toUpperCase(),
    fill,
    pattern,
    outline,
    hp_mode: hpMode,
    hp_color: hpUpper,
    mp_color: mpUpper,
  }
}

/** Converte `ThemeSimple` (e receita v1 opcional) para uma `RecipeV2` visualmente fiel. */
export function recipeV2FromSimple(simple: Partial<ThemeSimple> | null | undefined, v1?: ThemeRecipe | null): RecipeV2 {
  const s = simple ?? {}
  const pal = (v1?.palette ?? {}) as Record<string, unknown>
  const isLight = s.mode === 'light' || v1?.mode === 'light'
  const name = (s.name || v1?.name || 'Meu Tema').trim()
  const surface = cleanHex(s.surface ?? pal.main_surface, isLight ? '#f5f7fa' : '#1a1c22')
  const accent = cleanHex(s.accent ?? pal.scrollbar_thumb, isLight ? '#1487ce' : '#7c4ce0')
  const border = cleanHex(
    s.outline || s.trim || pal.outline_tint || pal.outer_trim,
    isLight ? '#b8c4d4' : '#2c2e34',
  )
  const panel = cleanHex(
    pal.secondary_surface,
    isLight ? mixHex(surface, '#000000', 0.06) : mixHex(surface, '#000000', 0.3),
  )
  const slot = cleanHex(
    pal.recessed_slot,
    isLight ? mixHex(surface, '#000000', 0.1) : mixHex(surface, '#000000', 0.45),
  )
  const slotBorder = cleanHex(
    pal.outer_trim ?? s.trim,
    isLight ? mixHex(surface, accent, 0.25) : mixHex(surface, '#ffffff', 0.18),
  )

  const fillStops = s.fill?.stops ?? []
  const hasGradient = fillStops.length >= 2 && isValidHex(fillStops[0]) && isValidHex(fillStops[fillStops.length - 1])
  const color1 = hasGradient ? cleanHex(fillStops[0], surface) : surface
  const color2 = hasGradient ? cleanHex(fillStops[fillStops.length - 1], surface) : surface

  const patKind: PatternKindV2 =
    s.pattern?.kind && s.pattern.kind in ENGINE_TO_V2_PATTERN ? ENGINE_TO_V2_PATTERN[s.pattern.kind] : 'none'
  const patStrength = s.pattern ? cleanInt(s.pattern.strength, 0, 100, 30) : 14
  const patSize = enginePatternSizeToV2(s.pattern?.size)

  const titleBottom = mixHex(accent, '#000000', isLight ? 0.22 : 0.42)
  const lineColor = mixHex(accent, '#ffffff', isLight ? 0.2 : 0.3)

  return validateRecipeV2({
    schema: 2,
    name,
    window: {
      fill: hasGradient ? 'gradient' : 'flat',
      color: color1,
      color2,
      panel,
      border,
      borderWidth: isLight ? 1 : 2,
    },
    title: {
      style: 'band',
      top: accent,
      bottom: titleBottom,
      line: true,
      lineColor,
      align: 'center',
    },
    corners: {
      shape: 'square',
      size: 8,
      where: 'all',
      ornament: 'none',
      ornamentColor: accent,
    },
    pattern: {
      kind: patKind,
      color: isLight ? '#000000' : '#ffffff',
      strength: patStrength,
      size: patSize,
      onTitle: false,
    },
    buttons: {
      shape: 'square',
      fill: 'gradient',
      color: accent,
    },
    topButtons: {
      shape: 'square',
      color: accent,
      redClose: false,
    },
    slots: {
      color: slot,
      border: slotBorder,
      shape: 'square',
    },
    character: {
      image: null,
      opacity: 85,
      veil: 25,
      layout: 'columns',
    },
    hud: {
      photo: 'square',
      plate: 'straight',
      targetPhoto: 'square',
      targetPlate: 'straight',
      hp: cleanHex(s.hp_color, '#d92e47'),
      mp: cleanHex(s.mp_color, '#1b68db'),
      exp: accent,
      charges: 'round',
    },
    icons: {
      mode: 'multi',
      color: accent,
      medal: 'round',
    },
    text: {
      color: isLight ? '#1c212b' : '#eceef3',
      titleColor: '#ffffff',
      sign: name,
    },
    windows: {},
  })
}

/** Aplica uma receita alvo preservando os módulos travados por cadeado. */
export function applyWithLocks(
  current: RecipeV2,
  next: RecipeV2,
  locks: Partial<Record<ModuleId, boolean>>,
): RecipeV2 {
  return {
    schema: 2,
    name: next.name,
    window: locks.window ? current.window : next.window,
    title: locks.title ? current.title : next.title,
    corners: locks.corners ? current.corners : next.corners,
    pattern: locks.pattern ? current.pattern : next.pattern,
    buttons: locks.buttons ? current.buttons : next.buttons,
    topButtons: locks.topButtons ? current.topButtons : next.topButtons,
    slots: locks.slots ? current.slots : next.slots,
    character: locks.character ? current.character : next.character,
    // Posição e modelos também são escolha da pessoa: trocar de estilo muda só as cores deles.
    hud: locks.hud ? current.hud : { ...next.hud, ...keepHud(current.hud) },
    icons: locks.icons ? current.icons : next.icons,
    text: locks.text ? current.text : next.text,
    // As imagens são de quem usa: estilo pronto, sorteio e paleta mudam só o resto.
    ...(current.images ? { images: current.images } : {}),
    windows: {},
  }
}

/** Sorteia combinando partes de presets disponíveis e respeitando os cadeados. */
export function randomizeRecipeV2(
  current: RecipeV2,
  pool: readonly RecipeV2[],
  locks: Partial<Record<ModuleId, boolean>>,
  rng: () => number = Math.random,
): RecipeV2 {
  const source = pool.length > 0 ? pool : [DEFAULT_RECIPE_V2]
  const pick = () => source[Math.floor(rng() * source.length) % source.length]
  const colors = pick()
  const shapes = pick()
  const controls = pick()
  const mixed: RecipeV2 = {
    schema: 2,
    name: current.name,
    window: { ...colors.window },
    title: { ...colors.title, style: shapes.title.style },
    corners: {
      ...colors.corners,
      shape: shapes.corners.shape,
      size: shapes.corners.size,
      where: shapes.corners.where,
      ornament: shapes.corners.ornament,
    },
    pattern: {
      ...colors.pattern,
      kind: shapes.pattern.kind,
      size: shapes.pattern.size,
    },
    buttons: { ...colors.buttons, shape: controls.buttons.shape },
    topButtons: { ...colors.topButtons, shape: controls.topButtons.shape },
    slots: { ...colors.slots, shape: controls.slots.shape },
    character: { ...colors.character },
    hud: {
      ...colors.hud,
      photo: controls.hud.photo,
      plate: controls.hud.plate,
      targetPhoto: controls.hud.targetPhoto,
      targetPlate: controls.hud.targetPlate,
      charges: controls.hud.charges,
    },
    icons: { ...colors.icons, medal: controls.icons.medal },
    text: { ...colors.text, sign: current.text.sign },
    windows: {},
  }
  return applyWithLocks(current, mixed, locks)
}

/** Extrai paleta local a partir dos pixels RGBA de uma imagem (canvas 40x40). */
export function extractPaletteFromImageData(
  data: Uint8ClampedArray,
  current: RecipeV2,
  locks: Partial<Record<ModuleId, boolean>>,
): RecipeV2 {
  const pixels: Array<{ rgb: [number, number, number]; l: number; s: number }> = []
  for (let i = 0; i < data.length; i += 4) {
    const r = data[i]
    const g = data[i + 1]
    const b = data[i + 2]
    const mx = Math.max(r, g, b)
    const mn = Math.min(r, g, b)
    pixels.push({ rgb: [r, g, b], l: (mx + mn) / 510, s: mx - mn })
  }
  if (!pixels.length) return current

  const avgHex = (slice: typeof pixels): string => {
    let sr = 0
    let sg = 0
    let sb = 0
    for (const p of slice) {
      sr += p.rgb[0]
      sg += p.rgb[1]
      sb += p.rgb[2]
    }
    const n = slice.length || 1
    return toHex([sr / n, sg / n, sb / n])
  }

  const darkSlice = [...pixels].sort((a, b) => a.l - b.l).slice(0, Math.max(1, Math.min(400, Math.ceil(pixels.length * 0.25))))
  const vividSlice = [...pixels]
    .sort((a, b) => b.s * (0.4 + b.l) - a.s * (0.4 + a.l))
    .slice(0, Math.max(1, Math.min(60, Math.ceil(pixels.length * 0.08))))

  const dark = avgHex(darkSlice)
  const vivid = avgHex(vividSlice)
  const surface = mixHex(dark, '#10121a', 0.35)
  const lightAccent = mixHex(vivid, '#ffffff', 0.35)

  const derived: RecipeV2 = {
    ...current,
    window: {
      ...current.window,
      color: surface,
      color2: mixHex(surface, '#000000', 0.35),
      panel: mixHex(surface, '#000000', 0.5),
      border: vivid,
    },
    title: {
      ...current.title,
      top: mixHex(vivid, '#000000', 0.45),
      bottom: mixHex(vivid, '#000000', 0.68),
      lineColor: lightAccent,
    },
    corners: { ...current.corners, ornamentColor: lightAccent },
    pattern: { ...current.pattern, color: lightAccent },
    buttons: { ...current.buttons, color: mixHex(vivid, '#000000', 0.4) },
    topButtons: { ...current.topButtons, color: lightAccent },
    slots: { ...current.slots, color: mixHex(surface, '#000000', 0.6), border: mixHex(vivid, surface, 0.55) },
    hud: { ...current.hud, exp: vivid },
    icons: { ...current.icons, color: lightAccent },
    text: { ...current.text, color: '#f5f6fa', titleColor: mixHex(lightAccent, '#ffffff', 0.5) },
    windows: {},
  }
  return applyWithLocks(current, derived, locks)
}

/** O que a cena desenha quando a parte ainda não vai para o jogo: o formato da própria Violet. */
const PLAIN: Pick<RecipeV2, 'character' | 'hud' | 'icons'> = {
  character: { ...DEFAULT_RECIPE_V2.character, image: null, layout: 'columns' },
  hud: { ...DEFAULT_RECIPE_V2.hud, photo: 'square', plate: 'straight', targetPhoto: 'square', targetPlate: 'straight', charges: 'round' },
  icons: { ...DEFAULT_RECIPE_V2.icons, medal: 'round' },
}

/** Só o que o motor aplica de verdade, para a cena não prometer o que não sai no jogo. */
export function applicableRecipe(
  recipe: RecipeV2,
  enabled: ReadonlySet<string>,
  controls: Record<string, string[]>,
): RecipeV2 {
  const pick = <K extends keyof typeof PLAIN>(key: K): (typeof PLAIN)[K] => {
    if (!enabled.has(key)) return PLAIN[key]
    const allowed = controls[key]
    if (!allowed) return recipe[key]
    const kept = Object.fromEntries(Object.entries(recipe[key]).filter(([name]) => allowed.includes(name)))
    return { ...PLAIN[key], ...kept }
  }
  const hasSign = enabled.has('text') && (!controls.text || controls.text.includes('sign'))
  return {
    ...recipe,
    character: pick('character'),
    hud: pick('hud'),
    icons: pick('icons'),
    text: hasSign ? recipe.text : { ...recipe.text, sign: '' },
  }
}
