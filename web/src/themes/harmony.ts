/** Combinação de cores: de uma cor e um padrão da roda para uma receita com cada cor no seu papel. */
import { parseHex, toHex } from './shapes'
import { applyWithLocks, type ModuleId, type RecipeV2 } from './recipe'

export type HarmonyId = 'mono' | 'analogous' | 'complementary' | 'split' | 'triad' | 'square'
export type HarmonyTone = 'dark' | 'light'

/** Graus na roda em relação à cor escolhida, que fica sempre no destaque. */
const TURNS: Record<HarmonyId, { window: number; title: number; buttons: number }> = {
  mono: { window: 0, title: 0, buttons: 0 },
  analogous: { window: -35, title: 30, buttons: 0 },
  complementary: { window: 180, title: 180, buttons: 0 },
  split: { window: 150, title: 210, buttons: 0 },
  triad: { window: 120, title: 240, buttons: 0 },
  square: { window: 180, title: 90, buttons: 270 },
}

export const HARMONY_IDS = Object.keys(TURNS) as HarmonyId[]

const toLinear = (v: number) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
const toGamma = (v: number) => (v <= 0.0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - 0.055)

/** OKLCH: no mesmo L, todas as cores parecem igualmente claras (no HSL o amarelo estoura e o azul some). */
export function hexToOklch(hex: string): [number, number, number] {
  const [r, g, b] = parseHex(hex).map((v) => toLinear(v / 255))
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
  const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    Math.hypot(a, bb),
    ((Math.atan2(bb, a) * 180) / Math.PI + 360) % 360,
  ]
}

export function oklchToHex(lightness: number, chroma: number, hue: number): string {
  const rad = (hue * Math.PI) / 180
  // Cor que não existe na tela perde saturação, nunca o tom.
  for (let c = chroma; ; c -= 0.004) {
    const cc = Math.max(0, c)
    const a = cc * Math.cos(rad)
    const b = cc * Math.sin(rad)
    const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    const m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3
    const rgb = [
      4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
      -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
      -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
    ]
    if (cc === 0 || rgb.every((v) => v >= -0.0005 && v <= 1.0005)) {
      return toHex(rgb.map((v) => Math.round(toGamma(Math.min(1, Math.max(0, v))) * 255)) as [number, number, number])
    }
  }
}

export function harmonyRecipe(
  current: RecipeV2,
  baseHex: string,
  harmony: HarmonyId,
  tone: HarmonyTone,
  locks: Partial<Record<ModuleId, boolean>> = {},
): RecipeV2 {
  const [baseL, baseC, hue] = hexToOklch(baseHex)
  const turn = TURNS[harmony]
  // Um cinza na roda não tem tom: o tema inteiro acompanha e sai neutro.
  const soft = Math.min(1, baseC / 0.08)
  const color = (l: number, c: number, degrees = 0) => oklchToHex(l, c * soft, (hue + degrees + 360) % 360)
  const light = tone === 'light'
  // O destaque é a cor escolhida; só clareia ou escurece quando sumiria no fundo.
  const accentL = light ? Math.min(baseL, 0.62) : Math.max(baseL, 0.62)
  const accent = accentL === baseL ? baseHex.toLowerCase() : oklchToHex(accentL, baseC, hue)
  const next: RecipeV2 = {
    ...current,
    window: {
      ...current.window,
      color: light ? color(0.9, 0.045, turn.window) : color(0.27, 0.045, turn.window),
      color2: light ? color(0.83, 0.06, turn.window) : color(0.19, 0.035, turn.window),
      panel: light ? color(0.38, 0.07, turn.window) : color(0.15, 0.03, turn.window),
      border: accent,
    },
    title: {
      ...current.title,
      top: light ? color(0.52, 0.12, turn.title) : color(0.4, 0.095, turn.title),
      bottom: light ? color(0.43, 0.11, turn.title) : color(0.27, 0.07, turn.title),
      lineColor: accent,
    },
    corners: { ...current.corners, ornamentColor: accent },
    pattern: { ...current.pattern, color: accent },
    buttons: { ...current.buttons, color: color(light ? 0.5 : 0.45, 0.1, turn.buttons) },
    topButtons: { ...current.topButtons, color: accent },
    slots: {
      ...current.slots,
      color: light ? color(0.3, 0.055, turn.window) : color(0.12, 0.025, turn.window),
      border: color(light ? 0.6 : 0.45, 0.07, turn.window),
    },
    hud: { ...current.hud, exp: accent },
    text: { ...current.text, color: color(0.94, 0.025), titleColor: color(0.96, 0.04) },
  }
  return applyWithLocks(current, next, locks)
}
