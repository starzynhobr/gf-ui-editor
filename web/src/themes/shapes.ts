// Funções puras de cor, geometria (clip-path), tramas e ornamentos da cena do Estúdio.
import type { CSSProperties } from 'react'
import type {
  ButtonShape,
  CornerOrnament,
  CornerShape,
  CornerWhere,
  HudChargeShape,
  HudPhotoShape,
  HudPlateShape,
  MedalShape,
  PatternKindV2,
  RecipeButtons,
  RecipePattern,
  RecipeSlots,
  RecipeTitle,
  RecipeTopButtons,
  RecipeWindow,
  TopButtonShape,
} from './recipe'

export function parseHex(hex: string): [number, number, number] {
  const clean = hex.trim().replace(/^#/, '')
  const full = clean.length === 3 ? clean.split('').map((c) => c + c).join('') : clean.padEnd(6, '0')
  return [
    parseInt(full.slice(0, 2), 16) || 0,
    parseInt(full.slice(2, 4), 16) || 0,
    parseInt(full.slice(4, 6), 16) || 0,
  ]
}

export function toHex(rgb: readonly [number, number, number]): string {
  return (
    '#' +
    rgb
      .map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0'))
      .join('')
  )
}

export function mixHex(hexA: string, hexB: string, ratio: number): string {
  const a = parseHex(hexA)
  const b = parseHex(hexB)
  return toHex([
    a[0] + (b[0] - a[0]) * ratio,
    a[1] + (b[1] - a[1]) * ratio,
    a[2] + (b[2] - a[2]) * ratio,
  ])
}

export function hexToRgba(hex: string, alpha: number): string {
  const [r, g, b] = parseHex(hex)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

export function luminance(hex: string): number {
  const [r, g, b] = parseHex(hex).map((v) => {
    const n = v / 255
    return n <= 0.03928 ? n / 12.92 : Math.pow((n + 0.055) / 1.055, 2.4)
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

export function contrastRatio(hexA: string, hexB: string): number {
  const la = luminance(hexA)
  const lb = luminance(hexB)
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05)
}

export function inkColor(backgroundHex: string): string {
  return luminance(backgroundHex) > 0.3 ? '#15171d' : '#ffffff'
}

function quarterArc(steps: number): number[] {
  return Array.from({ length: steps + 1 }, (_, i) => (i / steps) * (Math.PI / 2))
}

const CORNER_POINTS: Record<CornerShape, (size: number) => Array<[number, number]>> = {
  square: () => [[0, 0]],
  chamfer: (s) => [[0, s], [s, 0]],
  round: (s) => quarterArc(6).map((a) => [s - s * Math.cos(a), s - s * Math.sin(a)]),
  notch: (s) => quarterArc(6).map((a) => [s * Math.sin(a), s * Math.cos(a)]),
  cut: (s) => [[0, s], [s, s], [s, 0]],
  step: (s) => [[0, s], [s / 2, s], [s / 2, s / 2], [s, s / 2], [s, 0]],
}

const CORNER_MASK: Record<CornerWhere, readonly [number, number, number, number]> = {
  all: [1, 1, 1, 1],
  top: [1, 1, 0, 0],
  diagonal: [1, 0, 1, 0],
  bottom: [0, 0, 1, 1],
}

export function cornerClipPath(shape: CornerShape, sizePx: number, where: CornerWhere): string {
  const mask = CORNER_MASK[where] ?? CORNER_MASK.all
  const pts = (idx: number): Array<[number, number]> => (mask[idx] ? CORNER_POINTS[shape](sizePx) : [[0, 0]])
  const fromStart = (v: number) => `${v.toFixed(1)}px`
  const fromEnd = (v: number) => `calc(100% - ${v.toFixed(1)}px)`
  const coords = [
    ...pts(0).map(([x, y]) => `${fromStart(x)} ${fromStart(y)}`),
    ...[...pts(1)].reverse().map(([x, y]) => `${fromEnd(x)} ${fromStart(y)}`),
    ...pts(2).map(([x, y]) => `${fromEnd(x)} ${fromEnd(y)}`),
    ...[...pts(3)].reverse().map(([x, y]) => `${fromStart(x)} ${fromEnd(y)}`),
  ]
  return `polygon(${coords.join(', ')})`
}

function starPolygon(points: number, innerRadius: number): string {
  const coords = Array.from({ length: points * 2 }, (_, i) => {
    const angle = (i / (points * 2)) * Math.PI * 2 - Math.PI / 2
    const radius = i % 2 ? innerRadius : 50
    return `${(50 + radius * Math.cos(angle)).toFixed(1)}% ${(50 + radius * Math.sin(angle)).toFixed(1)}%`
  })
  return `polygon(${coords.join(', ')})`
}

const HEART_CLIP = `polygon(${Array.from({ length: 40 }, (_, i) => {
  const a = (i / 40) * Math.PI * 2
  const x = 16 * Math.pow(Math.sin(a), 3)
  const y = 13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a)
  return `${(50 + x * 3.1).toFixed(1)}% ${(46 - y * 3.1).toFixed(1)}%`
}).join(', ')})`

export type GenericShapeId = HudPhotoShape | HudChargeShape | MedalShape | Exclude<TopButtonShape, 'symbol'>

export const SHAPE_CLIPS: Record<GenericShapeId, string> = {
  square: 'inset(0)',
  round: 'circle(50%)',
  diamond: 'polygon(50% 0, 100% 50%, 50% 100%, 0 50%)',
  crystal: 'polygon(50% 0, 100% 25%, 100% 75%, 50% 100%, 0 75%, 0 25%)',
  shield: 'polygon(0 0, 100% 0, 100% 60%, 50% 100%, 0 60%)',
  heart: HEART_CLIP,
  star: starPolygon(5, 22),
  helm: starPolygon(12, 42),
}

export const PLATE_CLIPS: Record<HudPlateShape, string> = {
  straight: 'inset(0)',
  blade: 'polygon(0 0, 90% 0, 100% 50%, 90% 100%, 0 100%)',
  ribbon: 'polygon(0 0, 100% 0, 94% 50%, 100% 100%, 0 100%)',
  wing: 'polygon(0 0, 100% 0, 91% 62%, 62% 62%, 55% 100%, 0 100%)',
  chamfer: 'polygon(0 0, 94% 0, 100% 18%, 100% 82%, 94% 100%, 0 100%)',
}

export const BUTTON_CLIPS: Record<ButtonShape, string> = {
  square: 'inset(0 round 2px)',
  pill: 'inset(0 round 20px)',
  chamfer: cornerClipPath('chamfer', 5, 'all'),
  notch: cornerClipPath('notch', 5, 'all'),
  point: 'polygon(7px 0, calc(100% - 7px) 0, 100% 50%, calc(100% - 7px) 100%, 7px 100%, 0 50%)',
}

export const ORNAMENT_PATHS: Record<Exclude<CornerOrnament, 'none'>, string> = {
  bracket: 'M1 1H22L18 6H6V18L1 22Z',
  rivet: 'M8 3.5a4.5 4.5 0 1 1 0 9a4.5 4.5 0 1 1 0 -9Z',
  crystal: 'M0 0L24 3L11 8L15 15L7 11L3 24Z',
  leaf: 'M2 2C12 0 20 3 25 9C17 10 11 9 8 8C9 12 10 17 8 25C2 19 0 11 2 2Z',
}

export const BAR_ICON_PATHS: readonly string[] = [
  'M8 2a3 3 0 1 1 0 6a3 3 0 0 1 0-6ZM2.5 14c.5-3.5 2.8-5 5.5-5s5 1.5 5.5 5',
  'M3 6h10l1 8H2zM5.5 6V4.5a2.5 2.5 0 0 1 5 0V6',
  'M3 2h8l2 2v10H3zM5.5 6h5M5.5 9h5M5.5 12h3',
  'M8 2l1.8 3.9 4.2.5-3.1 2.9.8 4.2L8 11.4 4.3 13.5l.8-4.2L2 6.4l4.2-.5z',
  'M2 5l6-3 6 3v6l-6 3-6-3zM2 5l6 3 6-3M8 8v6',
  'M8 5.5a2.5 2.5 0 1 1 0 5a2.5 2.5 0 0 1 0-5ZM8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.5 3.5l1.3 1.3M11.2 11.2l1.3 1.3M12.5 3.5l-1.3 1.3M4.8 11.2l-1.3 1.3',
]

export const BAR_ICON_COLORS: readonly string[] = [
  '#ffb347',
  '#ff6f61',
  '#ffe066',
  '#7ee081',
  '#6fc3ff',
  '#c79bff',
]

export function patternLayerCss(kind: PatternKindV2, color: string, strength: number, size: number): string {
  if (kind === 'none' || strength <= 0) return ''
  const c = hexToRgba(color, Number(((strength / 100) * 0.5).toFixed(3)))
  const line = (angle: number, step: number) =>
    `repeating-linear-gradient(${angle}deg, ${c} 0 1px, transparent 1px ${step}px)`

  switch (kind) {
    case 'grid':
      return `${line(0, size)}, ${line(90, size)}`
    case 'diamond':
      return `${line(55, size)}, ${line(-55, size)}`
    case 'lines':
      return line(45, size * 0.6)
    case 'carbon':
      return (
        `repeating-linear-gradient(45deg, ${c} 0 ${size / 5}px, transparent ${size / 5}px ${size / 2.5}px), ` +
        `repeating-linear-gradient(-45deg, ${c} 0 ${size / 5}px, transparent ${size / 5}px ${size / 2.5}px)`
      )
    case 'dots':
      return `radial-gradient(${c} 1.2px, transparent 1.6px) 0 0 / ${size * 0.7}px ${size * 0.7}px`
    case 'planks':
      return `repeating-linear-gradient(0deg, rgba(0,0,0,${(strength / 110).toFixed(2)}) 0 1.5px, ${c} 1.5px 2.5px, transparent 2.5px ${size * 1.8}px)`
  }
}

export function windowBackgroundCss(
  win: RecipeWindow,
  pat: RecipePattern,
  extraStops?: readonly string[] | null,
  direction?: 'diagonal' | 'horizontal' | 'vertical',
): string {
  let baseFill: string
  if (win.fill === 'flat') {
    baseFill = `linear-gradient(${win.color}, ${win.color})`
  } else {
    const angle = direction === 'horizontal' ? '90deg' : direction === 'vertical' ? '180deg' : '170deg'
    const stops = extraStops && extraStops.length >= 2 ? extraStops : [win.color, win.color2]
    baseFill = `linear-gradient(${angle}, ${stops.join(', ')})`
  }
  const weave = patternLayerCss(pat.kind, pat.color, pat.strength, pat.size)
  return weave ? `${weave}, ${baseFill}` : baseFill
}

export function titleBackgroundCss(title: RecipeTitle, pat: RecipePattern): string {
  if (title.style === 'line') return 'none'
  const grad = `linear-gradient(${title.top}, ${title.bottom})`
  const weave = pat.onTitle ? patternLayerCss(pat.kind, pat.color, pat.strength, pat.size) : ''
  return weave ? `${weave}, ${grad}` : grad
}

export type ButtonPreviewState = 'normal' | 'hover' | 'down' | 'disabled'

export function sceneButtonStyle(
  buttons: RecipeButtons,
  textColor: string,
  state: ButtonPreviewState = 'normal',
): CSSProperties {
  const baseColor =
    state === 'hover'
      ? mixHex(buttons.color, '#ffffff', 0.22)
      : state === 'down'
        ? mixHex(buttons.color, '#000000', 0.38)
        : state === 'disabled'
          ? mixHex(buttons.color, '#7d828c', 0.7)
          : buttons.color
  const outline = buttons.fill === 'outline'
  const background = outline
    ? hexToRgba(baseColor, state === 'hover' ? 0.5 : 0.22)
    : buttons.fill === 'flat'
      ? baseColor
      : `linear-gradient(${mixHex(baseColor, '#ffffff', 0.16)}, ${mixHex(baseColor, '#000000', 0.2)})`
  const fg = outline ? textColor : inkColor(baseColor)
  return {
    display: 'inline-block',
    boxSizing: 'border-box',
    padding: '3px 11px',
    fontSize: 12,
    lineHeight: '16px',
    whiteSpace: 'nowrap',
    clipPath: BUTTON_CLIPS[buttons.shape],
    background,
    color: state === 'disabled' ? hexToRgba(fg, 0.55) : fg,
    boxShadow: `inset 0 0 0 1px ${outline ? baseColor : mixHex(baseColor, '#ffffff', 0.3)}`,
  }
}

export interface TopButtonItem {
  symbol: string
  style: CSSProperties
}

export function sceneTopButtons(topButtons: RecipeTopButtons): TopButtonItem[] {
  return ['⚙', '?', '×'].map((symbol, index) => {
    const color = index === 2 && topButtons.redClose ? '#d8392f' : topButtons.color
    const shape = topButtons.shape
    const symbolOnly = shape === 'symbol'
    const clipPath = symbolOnly
      ? 'none'
      : shape === 'square'
        ? 'inset(0 round 3px)'
        : SHAPE_CLIPS[shape]
    return {
      symbol,
      style: {
        width: 17,
        height: 17,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        fontSize: symbolOnly ? 16 : 13,
        fontWeight: 700,
        lineHeight: 1,
        clipPath,
        background: symbolOnly ? 'none' : color,
        color: symbolOnly ? color : inkColor(color),
      },
    }
  })
}

export function sceneSlotStyle(slots: RecipeSlots, sizePx: number): CSSProperties {
  const radius = slots.shape === 'circle' ? 50 : slots.shape === 'soft' ? 7 : 0
  return {
    boxSizing: 'border-box',
    flex: 'none',
    width: sizePx,
    height: sizePx,
    border: `1px solid ${slots.border}`,
    borderRadius: radius,
    background: slots.color,
  }
}

export function sceneFieldStyle(slots: RecipeSlots): CSSProperties {
  return {
    padding: '2px 8px',
    fontSize: 12,
    border: `1px solid ${slots.border}`,
    background: slots.color,
    color: inkColor(slots.color),
    fontVariantNumeric: 'tabular-nums',
  }
}

const MEDAL_GRADIENTS: readonly string[] = [
  '#ffe08a, #b87a1c',
  '#c9f0a0, #4b8a34',
  '#e3e8f2, #7a8494',
]

export function sceneMedalStyle(medal: MedalShape, index: number, sizePx = 28): CSSProperties {
  return {
    width: sizePx,
    height: sizePx,
    flex: 'none',
    clipPath: SHAPE_CLIPS[medal],
    background: `radial-gradient(circle at 40% 35%, ${MEDAL_GRADIENTS[index % MEDAL_GRADIENTS.length]})`,
  }
}
