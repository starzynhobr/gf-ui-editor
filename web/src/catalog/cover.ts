// Capa do envio, gerada pelo editor (nunca enviada pelo autor): a UI do pacote montada sobre o
// fundo do jogo em 1280×768, com as mesmas funções do Preview do jogo (cada janela onde o jogo a
// põe); para kit de textos, um cartão grande com os exemplos antes → depois; para ícones de
// skill, a grade antes → depois ampliada sem suavizar. Sai como PNG; o Python regrava.
import { canvasBackgroundBase, type CanvasRect } from '../bridge'
import { drawReferenceLayer, drawScreen, type SceneOptions } from '../canvas/drawScene'
import { TextureCache } from '../canvas/dds/cache'
import type { CanvasPalette } from '../canvas/palette'
import { t } from '../i18n'
import type { CoverScene, CoverStudioElement, CoverStudioScene, IconPair, TextSample } from './catalogApi'
import { LANGUAGE_NAMES } from './labels'

export const COVER_WIDTH = 1280
export const COVER_HEIGHT = 768
export const COVER_MAX_BYTES = 12 * 1024 * 1024

const OPTIONS: SceneOptions = {
  sample: false, text: 'off', short: '', long: '', outlines: false, labels: false, preview: true, textMasks: new Map(),
}

const PALETTE = { surface: '#0c0e12', frame: 'rgba(0,0,0,0)' } as unknown as CanvasPalette

async function sceneImages(cache: TextureCache, scene: CoverScene): Promise<Map<string, ImageBitmap | null>> {
  const images = new Map<string, ImageBitmap | null>()
  if (!scene.base) return images
  const names = new Set<string>()
  for (const element of scene.scene.elements) if (element.texture && element.uv) names.add(element.texture.toLowerCase())
  await Promise.all([...names].map(async (name) => images.set(name, await cache.load(scene.base, name, name.endsWith('.dds')))))
  return images
}

async function background(cache: TextureCache, scenes: CoverScene[]): Promise<ImageBitmap | null> {
  const name = scenes.find((scene) => scene.scene.preview.background)?.scene.preview.background
  try {
    const base = await canvasBackgroundBase()
    // Sem cena (kit de textos), o fundo padrão do editor.
    return await cache.load(base, name || '1366x768.jpg', false)
  } catch {
    return null
  }
}

export interface TextCard {
  name: string
  language: string | null
  /** Registros por arquivo (T_*.ini → quantidade). */
  files: Record<string, number>
  samples: TextSample[]
}

const FONT = '"Segoe UI", system-ui, sans-serif'
const GOLD = '#e7c46f'

/** Quebra `text` em até `max` linhas de `width` px (a última ganha "…" se sobrar). */
export function wrapLines(ctx: CanvasRenderingContext2D, text: string, width: number, max: number): string[] {
  const words = text.split(/\s+/).filter(Boolean)
  const lines: string[] = []
  let line = ''
  for (const word of words) {
    const next = line ? `${line} ${word}` : word
    if (ctx.measureText(next).width <= width || !line) {
      line = next
      continue
    }
    lines.push(line)
    line = word
    if (lines.length === max) break
  }
  if (lines.length < max && line) lines.push(line)
  else if (line && lines.length === max) {
    let last = lines[max - 1]
    while (last && ctx.measureText(`${last}…`).width > width) last = last.slice(0, -1)
    lines[max - 1] = `${last.trimEnd()}…`
  }
  // Uma palavra só maior que a linha: corta.
  return lines.map((item) => {
    if (ctx.measureText(item).width <= width) return item
    let cut = item
    while (cut && ctx.measureText(`${cut}…`).width > width) cut = cut.slice(0, -1)
    return `${cut}…`
  })
}

/** Cartão grande do kit de textos: título, idioma, arquivos com quantidade e até 3 exemplos antes → depois. */
export function drawTextCard(ctx: CanvasRenderingContext2D, card: TextCard) {
  const x = 72
  const y = 52
  const width = COVER_WIDTH - x * 2
  const height = COVER_HEIGHT - y * 2
  const inner = width - 96
  const left = x + 48
  ctx.save()
  ctx.fillStyle = 'rgba(0, 0, 0, 0.45)'
  ctx.fillRect(0, 0, COVER_WIDTH, COVER_HEIGHT)
  ctx.fillStyle = 'rgba(14, 12, 22, 0.94)'
  ctx.strokeStyle = '#c9a24a'
  ctx.lineWidth = 3
  ctx.beginPath()
  ctx.roundRect(x, y, width, height, 14)
  ctx.fill()
  ctx.stroke()
  ctx.textBaseline = 'alphabetic'

  let cursor = y + 62
  ctx.fillStyle = GOLD
  ctx.font = `700 22px ${FONT}`
  const tag = [t('Kit de textos'), card.language ? LANGUAGE_NAMES[card.language] ?? card.language : ''].filter(Boolean).join(' · ')
  ctx.fillText(tag.toUpperCase(), left, cursor, inner)
  cursor += 58
  ctx.fillStyle = '#ffffff'
  ctx.font = `700 50px ${FONT}`
  ctx.fillText(wrapLines(ctx, card.name, inner, 1)[0] ?? '', left, cursor)
  cursor += 46
  const files = Object.entries(card.files)
  ctx.fillStyle = '#b9b4cc'
  ctx.font = `24px ${FONT}`
  const shown = files.slice(0, 3).map(([file, count]) => t('{file} · {count} textos', { file, count }))
  if (files.length > 3) shown.push(t('+{count} arquivos', { count: files.length - 3 }))
  ctx.fillText(wrapLines(ctx, shown.join('    '), inner, 1)[0] ?? '', left, cursor)
  cursor += 28

  const bottom = y + height - 36
  for (const sample of card.samples.slice(0, 3)) {
    ctx.font = `25px ${FONT}`
    const before = sample.before ? wrapLines(ctx, sample.before, inner - 40, 2) : []
    ctx.font = `600 27px ${FONT}`
    const after = wrapLines(ctx, sample.after, inner - 40, 2)
    const need = 30 + 24 + before.length * 32 + after.length * 34 + 12
    if (cursor + need > bottom) break
    cursor += 30
    ctx.strokeStyle = 'rgba(201, 162, 74, 0.35)'
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.moveTo(left, cursor - 8)
    ctx.lineTo(left + inner, cursor - 8)
    ctx.stroke()
    cursor += 18
    ctx.fillStyle = '#8f8aa3'
    ctx.font = `17px ${FONT}`
    ctx.fillText(`${sample.file} #${sample.id}`, left, cursor)
    ctx.font = `25px ${FONT}`
    ctx.fillStyle = '#9c97ad'
    for (const line of before) {
      cursor += 32
      ctx.fillText(line, left + 40, cursor)
      const lineWidth = ctx.measureText(line).width
      ctx.fillRect(left + 40, cursor - 9, lineWidth, 2) // riscado: era assim
    }
    ctx.font = `600 27px ${FONT}`
    after.forEach((line, index) => {
      cursor += 34
      if (index === 0) {
        ctx.fillStyle = GOLD
        ctx.fillText('→', left, cursor)
      }
      ctx.fillStyle = '#f4f1ff'
      ctx.fillText(line, left + 40, cursor)
    })
  }
  ctx.restore()
}

export interface IconCard {
  name: string
  /** Total de ícones do pacote (a capa mostra até ICONS_ON_COVER). */
  count: number
  pairs: IconPair[]
}

export const ICONS_ON_COVER = 12

function loadImage(src: string | null): Promise<HTMLImageElement | null> {
  if (!src) return Promise.resolve(null)
  return new Promise((resolve) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = () => resolve(null)
    image.src = src
  })
}

/** Grade de ícones: até 12 pares antes → depois, ampliados 3× ou 4× sem suavizar, com o nome da skill. */
export async function drawIconCard(ctx: CanvasRenderingContext2D, card: IconCard) {
  const pairs = card.pairs.slice(0, ICONS_ON_COVER)
  const images = await Promise.all(pairs.map(async (pair) => [await loadImage(pair.before), await loadImage(pair.after)] as const))
  const x = 56
  const y = 40
  const width = COVER_WIDTH - x * 2
  const height = COVER_HEIGHT - y * 2
  const left = x + 40
  const inner = width - 80
  ctx.save()
  ctx.fillStyle = 'rgba(0, 0, 0, 0.45)'
  ctx.fillRect(0, 0, COVER_WIDTH, COVER_HEIGHT)
  ctx.fillStyle = 'rgba(14, 12, 22, 0.94)'
  ctx.strokeStyle = '#c9a24a'
  ctx.lineWidth = 3
  ctx.beginPath()
  ctx.roundRect(x, y, width, height, 14)
  ctx.fill()
  ctx.stroke()
  ctx.textBaseline = 'alphabetic'
  ctx.fillStyle = GOLD
  ctx.font = `700 20px ${FONT}`
  ctx.fillText(`${t('Ícones de skill')} · ${t('{count} ícones', { count: card.count })}`.toUpperCase(), left, y + 50, inner)
  ctx.fillStyle = '#ffffff'
  ctx.font = `700 40px ${FONT}`
  ctx.fillText(wrapLines(ctx, card.name, inner, 1)[0] ?? '', left, y + 98)

  const count = pairs.length
  const columns = count <= 2 ? Math.max(1, count) : count <= 4 ? 2 : 3
  const rows = Math.max(1, Math.ceil(count / columns))
  const scale = rows <= 2 ? 4 : 3
  const icon = 32 * scale
  const gap = 44 // espaço da seta
  const pairWidth = icon * 2 + gap
  const label = 26
  const cellHeight = icon + label + 18
  const top = y + 122
  const area = y + height - 24 - top
  const cellWidth = inner / columns
  const offsetY = top + Math.max(0, (area - rows * cellHeight) / 2)
  ctx.imageSmoothingEnabled = false // pixel art
  pairs.forEach((pair, index) => {
    const column = index % columns
    const row = Math.floor(index / columns)
    const cellX = left + column * cellWidth
    const iconX = cellX + (cellWidth - pairWidth) / 2
    const iconY = offsetY + row * cellHeight
    const [before, after] = images[index]
    const slots: [HTMLImageElement | null, number, string][] = [[before, iconX, 'rgba(255,255,255,0.18)'], [after, iconX + icon + gap, GOLD]]
    for (const [image, slotX, frame] of slots) {
      ctx.fillStyle = 'rgba(0, 0, 0, 0.5)'
      ctx.fillRect(slotX, iconY, icon, icon)
      if (image) ctx.drawImage(image, slotX, iconY, icon, icon)
      else {
        ctx.fillStyle = '#6f6a82'
        ctx.font = `600 ${Math.round(icon / 3)}px ${FONT}`
        ctx.textAlign = 'center'
        ctx.fillText('?', slotX + icon / 2, iconY + icon / 2 + icon / 9)
        ctx.textAlign = 'left'
      }
      ctx.strokeStyle = frame
      ctx.lineWidth = 2
      ctx.strokeRect(slotX - 1, iconY - 1, icon + 2, icon + 2)
    }
    ctx.fillStyle = GOLD
    ctx.font = `700 26px ${FONT}`
    ctx.textAlign = 'center'
    ctx.fillText('→', iconX + icon + gap / 2, iconY + icon / 2 + 9)
    ctx.fillStyle = '#f4f1ff'
    ctx.font = `600 18px ${FONT}`
    const text = wrapLines(ctx, pair.skill ?? pair.name.replace(/\.dds$/i, ''), cellWidth - 16, 1)[0] ?? ''
    ctx.fillText(text, cellX + cellWidth / 2, iconY + icon + label)
    ctx.textAlign = 'left'
  })
  if (card.count > count) {
    ctx.fillStyle = '#b9b4cc'
    ctx.font = `20px ${FONT}`
    ctx.textAlign = 'right'
    ctx.fillText(t('+{count} ícones', { count: card.count - count }), left + inner, y + 98)
    ctx.textAlign = 'left'
  }
  ctx.restore()
}

/** Desenha a capa num canvas 1280×768 e devolve o PNG (data URL): as janelas escolhidas onde o
 * jogo as põe, sobre o fundo do jogo; num kit de textos, o cartão de texto; num pacote de
 * ícones, a grade antes → depois. */
export async function renderCover(scenes: CoverScene[], card: TextCard | null, icons: IconCard | null = null): Promise<string> {
  const canvas = document.createElement('canvas')
  canvas.width = COVER_WIDTH
  canvas.height = COVER_HEIGHT
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('canvas 2d indisponível')
  const cache = new TextureCache()
  try {
    const screen: CanvasRect = [0, 0, COVER_WIDTH, COVER_HEIGHT]
    drawScreen(ctx, screen, await background(cache, card || icons ? [] : scenes), 1, PALETTE)
    if (icons) await drawIconCard(ctx, icons)
    else if (card) drawTextCard(ctx, card)
    else for (const scene of scenes) drawReferenceLayer(ctx, scene.scene, await sceneImages(cache, scene), screen, OPTIONS)
    return canvas.toDataURL('image/png')
  } finally {
    cache.dispose()
  }
}

/** Desenha a capa automática (1280×768) a partir da cena do Cover studio com sombra leve atrás das janelas. */
export async function renderStudioCover(
  scene: CoverStudioScene,
  elements: CoverStudioElement[] = scene.elements,
): Promise<string> {
  const canvas = document.createElement('canvas')
  canvas.width = COVER_WIDTH
  canvas.height = COVER_HEIGHT
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('canvas 2d indisponível')
  const [sceneW, sceneH] = scene.size
  const scaleX = COVER_WIDTH / Math.max(1, sceneW)
  const scaleY = COVER_HEIGHT / Math.max(1, sceneH)

  const bg = await loadImage(scene.background)
  if (bg) {
    ctx.drawImage(bg, 0, 0, COVER_WIDTH, COVER_HEIGHT)
  } else {
    ctx.fillStyle = '#0c0e12'
    ctx.fillRect(0, 0, COVER_WIDTH, COVER_HEIGHT)
  }

  const visible = elements.filter((item) => item.visible)
  const images = await Promise.all(visible.map((item) => loadImage(item.image)))
  ctx.save()
  ctx.imageSmoothingEnabled = true
  ctx.imageSmoothingQuality = 'high'
  ctx.shadowColor = 'rgba(0, 0, 0, 0.55)'
  ctx.shadowBlur = 10
  ctx.shadowOffsetX = 3
  ctx.shadowOffsetY = 4
  for (let index = 0; index < visible.length; index += 1) {
    const item = visible[index]
    const image = images[index]
    if (!image) continue
    ctx.drawImage(image, item.x * scaleX, item.y * scaleY, item.w * scaleX, item.h * scaleY)
  }
  ctx.restore()

  const url = canvas.toDataURL('image/png')
  if (!url.startsWith('data:image/png;base64,') || url.length > COVER_MAX_BYTES) {
    throw new Error('cover_too_large')
  }
  return url
}
