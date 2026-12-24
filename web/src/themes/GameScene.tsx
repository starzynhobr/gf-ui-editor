// Cena "No jogo" (888x640) desenhada ao vivo a partir da RecipeV2, com escala proporcional e hotspots clicáveis.
import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { useT } from '../i18n'
import {
  SCENE_BACKGROUND_URL,
  SCENE_WINDOWS,
  resolveCharacterImageUrl,
  resolveWindowRecipe,
  type ModuleId,
  type RecipeV2,
  type SceneWindowSpec,
} from './recipe'
import {
  BAR_ICON_COLORS,
  BAR_ICON_PATHS,
  ORNAMENT_PATHS,
  PLATE_CLIPS,
  SHAPE_CLIPS,
  contrastRatio,
  cornerClipPath,
  hexToRgba,
  inkColor,
  mixHex,
  sceneButtonStyle,
  sceneFieldStyle,
  sceneMedalStyle,
  sceneSlotStyle,
  sceneTopButtons,
  titleBackgroundCss,
  windowBackgroundCss,
} from './shapes'
import type { ThemeFillDirection } from './themeApi'

export const SCENE_WIDTH = 888
export const SCENE_HEIGHT = 640

interface GameSceneProps {
  recipe: RecipeV2
  uploadImageUrl: string | null
  extraFillStops?: readonly string[] | null
  fillDirection?: ThemeFillDirection
  enabledModules: ReadonlySet<string>
  onPickModule: (moduleId: ModuleId, windowId?: string) => void
}

interface HotspotSpec {
  id: string
  label: string
  module: ModuleId
  windowId?: string
  x: number
  y: number
  w: number
  h: number
}

const STATS_LEFT: readonly [string, string][] = [
  ['STR', '7020'],
  ['VIT', '4755'],
  ['INT', '692'],
  ['VON', '3598'],
  ['AGI', '1614'],
  ['ATQ', '26263'],
  ['DEF', '24441'],
  ['CRIT', '115'],
]

const STATS_RIGHT: readonly [string, string][] = [
  ['MOV', '350'],
  ['EVA', '147'],
  ['CRIT', '81'],
  ['PEN', '100'],
  ['DB-F', '247'],
  ['DB-D', '171'],
  ['DH-F', '262'],
  ['DH-M', '151'],
]

const ELEMENT_VALUES: readonly [string, string][] = [
  ['185', '#f4c542'],
  ['185', '#9a63d8'],
  ['185', '#4fa8f0'],
  ['185', '#f2703a'],
  ['260', '#9adcf5'],
  ['190', '#6cc24a'],
]

const SHOP_ITEMS: readonly [string, string][] = [
  ['Cartão VIP', '3000'],
  ['Pedra Lendária', '5000'],
  ['Cápsula Treino', '199'],
  ['Bênção de Gaia', '150'],
]

function HudFrame({ recipe, isTarget, name }: { recipe: RecipeV2; isTarget: boolean; name: string }) {
  const frameSize = 78
  const photoShape = isTarget ? recipe.hud.targetPhoto : recipe.hud.photo
  const plateShape = isTarget ? recipe.hud.targetPlate : recipe.hud.plate
  const width = isTarget ? 246 : 266
  const hpPct = isTarget ? 55 : 82
  const mpPct = isTarget ? 90 : 70
  const border = Math.max(2, recipe.window.borderWidth)
  const labelInk = inkColor(recipe.window.panel)

  const barBox = (top: number): CSSProperties => ({
    position: 'absolute',
    left: frameSize + 6,
    right: 30,
    top,
    height: 15,
    background: 'rgba(0,0,0,0.55)',
    fontSize: 12,
    lineHeight: '15px',
    textAlign: 'center',
    color: '#ffffff',
    textShadow: '0 1px 2px #000, 0 0 2px #000',
  })

  const barFill = (hex: string, pct: number): CSSProperties => ({
    position: 'absolute',
    left: 0,
    top: 0,
    bottom: 0,
    width: `${pct}%`,
    background: `linear-gradient(${mixHex(hex, '#ffffff', 0.18)}, ${mixHex(hex, '#000000', 0.22)})`,
  })

  return (
    <div
      style={{
        position: 'absolute',
        left: isTarget ? 318 : 14,
        top: 12,
        width,
        height: frameSize,
        filter: 'drop-shadow(0 4px 7px rgba(0,0,0,0.5))',
        fontFamily: 'Verdana, Tahoma, sans-serif',
      }}
    >
      <div
        style={{
          position: 'absolute',
          left: frameSize / 2,
          right: 0,
          top: 5,
          height: 64,
          clipPath: PLATE_CLIPS[plateShape],
          background: recipe.window.border,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: frameSize / 2,
          right: border,
          top: 5 + border,
          height: 64 - border * 2,
          clipPath: PLATE_CLIPS[plateShape],
          background: `linear-gradient(${mixHex(recipe.window.panel, '#ffffff', 0.08)}, ${recipe.window.panel})`,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          width: frameSize,
          height: frameSize,
          clipPath: SHAPE_CLIPS[photoShape],
          background: `linear-gradient(135deg, ${mixHex(recipe.title.lineColor, '#ffffff', 0.25)}, ${recipe.window.border})`,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: 5,
          top: 5,
          width: frameSize - 10,
          height: frameSize - 10,
          clipPath: SHAPE_CLIPS[photoShape],
          background: mixHex(recipe.window.color, '#8fa0c0', 0.25),
        }}
      >
        <svg viewBox="0 0 60 60" width="100%" height="100%" role="img" aria-label={name}>
          <circle cx="30" cy="24" r="11" fill="#cfd6e6" />
          <path d="M8 62c2-18 12-25 22-25s20 7 22 25z" fill="#cfd6e6" />
        </svg>
      </div>
      <div
        style={{
          position: 'absolute',
          left: frameSize + 8,
          top: 8,
          display: 'flex',
          gap: 10,
          fontSize: 12,
          lineHeight: '16px',
          color: labelInk,
        }}
      >
        <span>100</span>
        <span>{name}</span>
      </div>
      <div style={barBox(25)}>
        <div style={barFill(recipe.hud.hp, hpPct)} />
        <span style={{ position: 'relative' }}>{isTarget ? '218060/396472' : '325472/396472'}</span>
      </div>
      <div style={barBox(42)}>
        <div style={barFill(recipe.hud.mp, mpPct)} />
        <span style={{ position: 'relative' }}>{isTarget ? '69780/77534' : '54274/77534'}</span>
      </div>
      {!isTarget && (
        <div style={{ position: 'absolute', left: frameSize + 6, top: 70, display: 'flex', gap: 3 }}>
          {Array.from({ length: 5 }, (_, i) => (
            <div
              key={i}
              style={{
                width: 13,
                height: 13,
                flex: 'none',
                clipPath: SHAPE_CLIPS[recipe.hud.charges],
                background: i < 3 ? recipe.title.lineColor : mixHex(recipe.window.panel, '#8a93a6', 0.45),
              }}
            />
          ))}
        </div>
      )}
    </div>
  )
}

function SceneWindow({
  spec,
  recipe,
  uploadImageUrl,
  extraFillStops,
  fillDirection,
}: {
  spec: SceneWindowSpec
  recipe: RecipeV2
  uploadImageUrl: string | null
  extraFillStops?: readonly string[] | null
  fillDirection?: ThemeFillDirection
}) {
  const t = useT()
  const resolved = resolveWindowRecipe(recipe, spec.id)
  const { window: win, title, corners, pattern, buttons, topButtons, slots } = resolved
  const clip = cornerClipPath(corners.shape, corners.size, corners.where)
  const bw = win.borderWidth
  const hasTop = spec.kind !== 'bar'
  const isChar = spec.kind === 'character'
  const charImgUrl = isChar ? resolveCharacterImageUrl(recipe.character.image, uploadImageUrl) : null
  const hasCharImg = Boolean(charImgUrl)
  const fullLayout = hasCharImg && recipe.character.layout === 'full'
  const centerImg = hasCharImg && recipe.character.layout !== 'full'

  const panelBg = hexToRgba(win.panel, fullLayout ? 0.72 : 1)
  const panelColor = contrastRatio(recipe.text.color, win.panel) >= 3.5 ? recipe.text.color : inkColor(win.panel)
  const panelStyle: CSSProperties = { background: panelBg, color: panelColor }
  const colStyle: CSSProperties = {
    ...panelStyle,
    boxSizing: 'border-box',
    width: 92,
    flex: 'none',
    padding: '7px 8px',
    display: 'flex',
    flexDirection: 'column',
    justifyContent: 'space-between',
    fontSize: 12,
  }

  const allTopButtons = sceneTopButtons(topButtons)
  const shownTopButtons =
    spec.kind === 'alert' ? allTopButtons.slice(2) : isChar ? allTopButtons : allTopButtons.slice(1)

  const ornamentPath = corners.ornament !== 'none' ? ORNAMENT_PATHS[corners.ornament] : null
  const ornamentSize = spec.kind === 'alert' || spec.kind === 'bar' ? 20 : 26
  const ornamentOffset = ornamentPath && corners.ornament !== 'rivet' ? -3 : 0
  const ornamentStroke = mixHex(corners.ornamentColor, '#000000', 0.55)

  const hasWindowOverride = Boolean(recipe.windows[spec.id]?.window)
  const bgCss = windowBackgroundCss(
    win,
    pattern,
    hasWindowOverride ? null : extraFillStops,
    fillDirection,
  )

  const imgStyle: CSSProperties = {
    position: 'absolute',
    inset: 0,
    width: '100%',
    height: '100%',
    objectFit: 'cover',
    opacity: recipe.character.opacity / 100,
  }
  const veilStyle: CSSProperties = {
    position: 'absolute',
    inset: 0,
    background: `radial-gradient(ellipse at 50% 45%, transparent 35%, ${hexToRgba(win.color2, recipe.character.veil / 100)} 100%), ${hexToRgba(win.color2, recipe.character.veil / 250)}`,
  }

  const normalBtn = sceneButtonStyle(buttons, recipe.text.color, 'normal')
  const hoverBtn = sceneButtonStyle(buttons, recipe.text.color, 'hover')
  const fieldCss = sceneFieldStyle(slots)

  return (
    <div
      data-scene-window={spec.id}
      style={{
        position: 'absolute',
        left: spec.x,
        top: spec.y,
        width: spec.w,
        height: spec.h,
        filter: 'drop-shadow(0 5px 9px rgba(0,0,0,0.5))',
        color: recipe.text.color,
        fontFamily: 'Verdana, Tahoma, sans-serif',
        fontSize: 12,
      }}
    >
      {/* Contorno externo recortado */}
      <div style={{ position: 'absolute', inset: 0, clipPath: clip, background: win.border }} />

      {/* Corpo com fundo, trama e topo */}
      <div style={{ position: 'absolute', inset: bw, overflow: 'hidden', clipPath: clip, background: bgCss }}>
        {fullLayout && charImgUrl && (
          <>
            <img src={charImgUrl} alt="" style={imgStyle} />
            <div style={veilStyle} />
          </>
        )}
        {hasTop && (
          <>
            <div
              style={{
                position: 'absolute',
                top: 0,
                height: 28,
                left: title.style === 'plate' ? '18%' : 0,
                right: title.style === 'plate' ? '18%' : 0,
                clipPath: title.style === 'plate' ? 'polygon(0 0, 100% 0, calc(100% - 16px) 100%, 16px 100%)' : undefined,
                background: titleBackgroundCss(title, pattern),
              }}
            />
            <div
              style={{
                position: 'absolute',
                left: title.style === 'plate' ? '26%' : 0,
                right: title.style === 'plate' ? '26%' : 0,
                top: 27,
                height: title.line ? 2 : 0,
                background: title.lineColor,
              }}
            />
          </>
        )}
      </div>

      {/* Título e botões do topo */}
      {hasTop && (
        <>
          <div
            style={{
              position: 'absolute',
              left: 16,
              right: title.align === 'center' ? 16 : 70,
              top: bw,
              height: 27,
              lineHeight: '27px',
              textAlign: title.align,
              fontSize: 12,
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              color: recipe.text.titleColor,
            }}
          >
            {spec.title}
          </div>
          <div
            style={{
              position: 'absolute',
              right: corners.shape === 'square' ? 6 : Math.max(8, corners.size),
              top: bw + 5,
              display: 'flex',
              gap: 3,
            }}
          >
            {shownTopButtons.map((btn, idx) => (
              <div key={idx} style={btn.style}>
                {btn.symbol}
              </div>
            ))}
          </div>
        </>
      )}

      {/* Conteúdo específico de cada janela */}
      <div
        style={{
          position: 'absolute',
          left: bw + 9,
          right: bw + 9,
          bottom: bw + 9,
          top: spec.kind === 'bar' ? bw + 7 : bw + 37,
          display: 'flex',
          flexDirection: 'column',
          gap: 8,
        }}
      >
        {spec.kind === 'character' && (
          <>
            <div style={{ display: 'flex', gap: 6, justifyContent: 'center' }}>
              <div style={hoverBtn}>{t('Equip.')}</div>
              <div style={normalBtn}>{t('Fantasia')}</div>
            </div>
            <div style={{ flex: 1, display: 'flex', gap: 8, minHeight: 0 }}>
              <div style={colStyle}>
                {STATS_LEFT.map(([k, v]) => (
                  <div key={k} style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span>{k}</span>
                    <span>{v}</span>
                  </div>
                ))}
              </div>
              <div
                style={{
                  position: 'relative',
                  flex: 1,
                  minWidth: 0,
                  overflow: 'hidden',
                  background: fullLayout ? 'none' : win.panel,
                }}
              >
                {centerImg && charImgUrl && (
                  <>
                    <img src={charImgUrl} alt="" style={imgStyle} />
                    <div style={veilStyle} />
                  </>
                )}
                <div style={{ position: 'absolute', left: 6, top: 6, bottom: 6, display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
                  {Array.from({ length: 6 }, (_, i) => (
                    <div key={i} style={sceneSlotStyle(slots, 32)} />
                  ))}
                </div>
                <div style={{ position: 'absolute', right: 6, top: 6, bottom: 6, display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
                  {Array.from({ length: 6 }, (_, i) => (
                    <div key={i} style={sceneSlotStyle(slots, 32)} />
                  ))}
                </div>
              </div>
              <div style={{ ...colStyle, order: recipe.character.layout === 'side' ? -1 : 0 }}>
                {STATS_RIGHT.map(([k, v]) => (
                  <div key={k} style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span>{k}</span>
                    <span>{v}</span>
                  </div>
                ))}
              </div>
            </div>
            <div style={{ ...panelStyle, display: 'flex', justifyContent: 'space-around', padding: '6px 4px', fontSize: 12 }}>
              {ELEMENT_VALUES.map(([val, dotColor], idx) => (
                <span key={idx} style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                  <span style={{ width: 10, height: 10, borderRadius: '50%', background: dotColor }} />
                  {val}
                </span>
              ))}
            </div>
          </>
        )}

        {spec.kind === 'shop' && (
          <div style={{ flex: 1, display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 8 }}>
            {SHOP_ITEMS.map(([itemName, price]) => (
              <div
                key={itemName}
                style={{ ...panelStyle, display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px', minWidth: 0 }}
              >
                <div style={sceneSlotStyle(slots, 34)} />
                <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 5 }}>
                  <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{itemName}</span>
                  <span style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <span>{price}</span>
                    <span style={normalBtn}>{t('Comprar')}</span>
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}

        {spec.kind === 'bag' && (
          <>
            <div style={{ flex: 1, display: 'grid', gridTemplateColumns: 'repeat(9, 28px)', gap: 3, justifyContent: 'center', alignContent: 'start' }}>
              {Array.from({ length: 27 }, (_, i) => (
                <div key={i} style={sceneSlotStyle(slots, 28)} />
              ))}
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <span style={fieldCss}>999999</span>
              <span style={fieldCss}>99</span>
              <span style={{ flex: 1 }} />
              <span style={normalBtn}>{t('Organizar')}</span>
              <span style={normalBtn}>{t('Fechar')}</span>
            </div>
          </>
        )}

        {spec.kind === 'alert' && (
          <>
            <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', textAlign: 'center' }}>
              {t('Vender 3 itens?')}
            </div>
            <div style={{ display: 'flex', justifyContent: 'center', gap: 6 }}>
              <span style={normalBtn}>{t('Sim')}</span>
              <span style={normalBtn}>{t('Não')}</span>
            </div>
          </>
        )}

        {spec.kind === 'bar' && (
          <>
            <div style={{ height: 6, flex: 'none', background: slots.color }}>
              <div style={{ height: '100%', width: '62%', background: recipe.hud.exp }} />
            </div>
            <div style={{ flex: 1, display: 'flex', alignItems: 'center', gap: 3 }}>
              {Array.from({ length: 8 }, (_, i) => (
                <div key={i} style={sceneSlotStyle(slots, 30)} />
              ))}
              <span style={{ flex: 1 }} />
              {BAR_ICON_PATHS.map((d, idx) => (
                <span
                  key={idx}
                  style={{
                    display: 'flex',
                    padding: '0 2px',
                    color: recipe.icons.mode === 'multi' ? BAR_ICON_COLORS[idx] : recipe.icons.color,
                  }}
                >
                  <svg width="18" height="18" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">
                    <path d={d} />
                  </svg>
                </span>
              ))}
              {[0, 1, 2].map((i) => (
                <div key={i} style={sceneMedalStyle(recipe.icons.medal, i)} />
              ))}
            </div>
          </>
        )}
      </div>

      {/* Ornamentos nos 4 cantos */}
      {ornamentPath &&
        [0, 1, 2, 3].map((cornerIdx) => (
          <svg
            key={cornerIdx}
            width={ornamentSize}
            height={ornamentSize}
            viewBox="0 0 26 26"
            aria-hidden="true"
            style={{
              position: 'absolute',
              left: cornerIdx === 0 || cornerIdx === 3 ? ornamentOffset : undefined,
              right: cornerIdx === 1 || cornerIdx === 2 ? ornamentOffset : undefined,
              top: cornerIdx < 2 ? ornamentOffset : undefined,
              bottom: cornerIdx >= 2 ? ornamentOffset : undefined,
              transform: `rotate(${cornerIdx * 90}deg)`,
              pointerEvents: 'none',
            }}
          >
            <path d={ornamentPath} fill={corners.ornamentColor} stroke={ornamentStroke} strokeWidth="1" />
          </svg>
        ))}
    </div>
  )
}

export function GameScene({
  recipe,
  uploadImageUrl,
  extraFillStops,
  fillDirection,
  enabledModules,
  onPickModule,
}: GameSceneProps) {
  const t = useT()
  const wrapRef = useRef<HTMLDivElement>(null)
  const [scale, setScale] = useState(1)

  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const update = () => {
      const width = el.clientWidth || el.getBoundingClientRect().width
      const height = el.clientHeight || el.getBoundingClientRect().height
      if (!width || !height) return
      const availW = Math.max(200, width - 16)
      const availH = Math.max(160, height - 16)
      setScale(Math.min(1, availW / SCENE_WIDTH, availH / SCENE_HEIGHT))
    }
    update()
    const raf = window.requestAnimationFrame(update)
    window.addEventListener('resize', update)
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(update) : null
    ro?.observe(el)
    return () => {
      window.cancelAnimationFrame(raf)
      window.removeEventListener('resize', update)
      ro?.disconnect()
    }
  }, [])

  const hasSign = Boolean(recipe.text.sign)
  const hotspots = useMemo(() => {
    const raw: HotspotSpec[] = [
      { id: 'hud-player', label: t('Personagem'), module: 'hud', x: 14, y: 10, w: 268, h: 82 },
      { id: 'hud-target', label: t('Alvo'), module: 'hud', x: 318, y: 10, w: 248, h: 82 },
      ...(hasSign ? [{ id: 'sign', label: t('Letreiro'), module: 'text' as const, x: 580, y: 20, w: 296, h: 70 }] : []),
    ]
    for (const win of SCENE_WINDOWS) {
      raw.push({ id: `win-${win.id}`, label: t('Fundo'), module: 'window', windowId: win.id, x: win.x, y: win.y, w: win.w, h: win.h })
      if (win.title) {
        raw.push({ id: `top-${win.id}`, label: t('Topo'), module: 'title', windowId: win.id, x: win.x, y: win.y, w: win.w, h: 30 })
        const tbWidth = win.kind === 'character' ? 66 : win.kind === 'alert' ? 28 : 46
        raw.push({ id: `tb-${win.id}`, label: t('Fechar, ? e config'), module: 'topButtons', windowId: win.id, x: win.x + win.w - tbWidth - 8, y: win.y, w: tbWidth + 8, h: 30 })
      }
    }
    raw.push(
      { id: 'char-img', label: t('Imagem da tela C'), module: 'character', x: 118, y: 182, w: 194, h: 306 },
      { id: 'btn-tabs', label: t('Botões'), module: 'buttons', windowId: 'SelfEquipment', x: 140, y: 149, w: 150, h: 24 },
      { id: 'pattern-strip', label: t('Trama'), module: 'pattern', windowId: 'SelfEquipment', x: 24, y: 496, w: 382, h: 30 },
      { id: 'bag-slots', label: t('Slots'), module: 'slots', windowId: 'Inventory', x: 444, y: 356, w: 280, h: 96 },
      { id: 'btn-bag', label: t('Botões'), module: 'buttons', windowId: 'Inventory', x: 566, y: 464, w: 162, h: 30 },
      { id: 'btn-alert', label: t('Botões'), module: 'buttons', windowId: 'MessageBox', x: 764, y: 412, w: 100, h: 30 },
      { id: 'bar-slots', label: t('Slots'), module: 'slots', windowId: 'Menu', x: 180, y: 580, w: 268, h: 38 },
      { id: 'bar-icons', label: t('Ícones'), module: 'icons', x: 455, y: 580, w: 262, h: 38 },
      { id: 'btn-shop-1', label: t('Botões'), module: 'buttons', windowId: 'ItemMallHot', x: 596, y: 178, w: 62, h: 30 },
      { id: 'btn-shop-2', label: t('Botões'), module: 'buttons', windowId: 'ItemMallHot', x: 806, y: 178, w: 62, h: 30 },
      { id: 'exp-bar', label: t('Experiência'), module: 'hud', x: 180, y: 562, w: 540, h: 14 },
    )
    for (const win of SCENE_WINDOWS) {
      for (const [rx, ry] of [[0, 0], [1, 0], [0, 1], [1, 1]] as const) {
        if (rx && !ry && win.title) continue
        raw.push({
          id: `corner-${win.id}-${rx}-${ry}`,
          label: t('Cantos'),
          module: 'corners',
          windowId: win.id,
          x: rx ? win.x + win.w - 20 : win.x - 2,
          y: ry ? win.y + win.h - 20 : win.y - 2,
          w: 22,
          h: 22,
        })
      }
    }
    return raw.filter((spot) => enabledModules.has(spot.module))
  }, [enabledModules, hasSign, t])

  const signText = recipe.text.sign
  const signSize = signText.length > 13 ? 26 : signText.length > 9 ? 36 : 44

  return (
    <div ref={wrapRef} className="gf-ts-scene-wrap" data-testid="studio-scene-wrap">
      <div
        className="gf-ts-scene-frame"
        style={{
          width: Math.round(SCENE_WIDTH * scale),
          height: Math.round(SCENE_HEIGHT * scale),
        }}
      >
        <div
          className="gf-ts-scene-canvas"
          data-testid="studio-scene-canvas"
          style={{
            width: SCENE_WIDTH,
            height: SCENE_HEIGHT,
            transform: `scale(${scale})`,
            transformOrigin: 'top left',
          }}
        >
          <img
            src={SCENE_BACKGROUND_URL}
            alt=""
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }}
          />

          <HudFrame recipe={recipe} isTarget={false} name={t('Jogador')} />
          <HudFrame recipe={recipe} isTarget name={t('Alvo')} />

          {signText && (
            <div
              style={{
                position: 'absolute',
                left: 580,
                width: 296,
                top: 26,
                textAlign: 'center',
                fontFamily: 'Georgia, serif',
                fontWeight: 700,
                fontSize: signSize,
                lineHeight: 1.2,
                whiteSpace: 'nowrap',
                color: mixHex(recipe.title.lineColor, '#ffffff', 0.35),
                textShadow: `0 2px 0 ${mixHex(recipe.title.lineColor, '#000000', 0.6)}, 0 4px 14px #000`,
              }}
            >
              {signText}
            </div>
          )}

          {SCENE_WINDOWS.map((win) => (
            <SceneWindow
              key={win.id}
              spec={win}
              recipe={recipe}
              uploadImageUrl={uploadImageUrl}
              extraFillStops={extraFillStops}
              fillDirection={fillDirection}
            />
          ))}

          {hotspots.map((spot) => (
            <button
              key={spot.id}
              type="button"
              className="gf-ts-spot"
              aria-label={spot.label}
              data-spot-module={spot.module}
              onClick={() => onPickModule(spot.module, spot.windowId)}
              style={{
                left: spot.x,
                top: spot.y,
                width: spot.w,
                height: spot.h,
              }}
            >
              <span className="gf-ts-spot-tag">{spot.label}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
