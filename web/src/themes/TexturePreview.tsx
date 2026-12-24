// Visão "Texturas": prévia real DDS (recorte/atlas/lado a lado/zoom/proteger área) + "Janelas" reais do pintor.
import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react'
import { errorText } from '../api'
import { useNavigationStyle } from '../canvas/navigationStyle'
import { wheelAction } from '../canvas/wheel'
import { useT } from '../i18n'
import { Icon } from '../ui/Icon'
import type { RecipeV2 } from './recipe'
import {
  themeApi,
  type ThemeAtlasOption,
  type ThemeBase,
  type ThemeMaskRect,
  type ThemePreviewResult,
  type ThemeRecipe,
  type ThemeWindowsPreviewResult,
} from './themeApi'

type CompareView = 'after' | 'before' | 'split'
type PreviewSurfaceMode = 'crop' | 'full' | 'windows'

export const PAINTER_PREVIEW_WINDOWS: string[] = [
  'Inventory',
  'ItemMallHot',
  'SelfEquipment',
  'Diary_QuestLog',
  'MailSend',
]

const ZOOM_MIN = 0.25
const ZOOM_MAX = 6.0
const ZOOM_STEP = 1.18

function clampZoom(value: number): number {
  return Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, value))
}

interface TexturePreviewProps {
  active: boolean
  activeBase: ThemeBase
  baseReady: boolean
  atlases: readonly ThemeAtlasOption[]
  selectedAtlas: string | null
  recipe: ThemeRecipe | null
  recipeV2: RecipeV2
  currentMasks: readonly ThemeMaskRect[]
  onSelectAtlas: (file: string) => void
  onCommitMasks: (nextMasks: ThemeMaskRect[]) => void
  onImportBaseFolder: () => void
}

export function TexturePreview({
  active,
  activeBase,
  baseReady,
  atlases,
  selectedAtlas,
  recipe,
  recipeV2,
  currentMasks,
  onSelectAtlas,
  onCommitMasks,
  onImportBaseFolder,
}: TexturePreviewProps) {
  const t = useT()
  const navigation = useNavigationStyle()
  const painterMode = activeBase === 'modern'

  const [surfaceMode, setSurfaceMode] = useState<PreviewSurfaceMode>('crop')
  const [preview, setPreview] = useState<ThemePreviewResult | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [windowsResult, setWindowsResult] = useState<ThemeWindowsPreviewResult | null>(null)
  const [windowsLoading, setWindowsLoading] = useState(false)
  const [windowsError, setWindowsError] = useState<string | null>(null)
  const [compareChoice, setCompare] = useState<CompareView>('split')
  // No motor novo só o resultado interessa: a base de cores chapadas não diz nada a quem usa.
  const compare = painterMode ? 'after' : compareChoice
  const [maskMode, setMaskMode] = useState(false)
  const [maskDraft, setMaskDraft] = useState<ThemeMaskRect | null>(null)
  const [fit, setFit] = useState(true)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [panning, setPanning] = useState(false)

  const stageRef = useRef<HTMLDivElement>(null)
  const paneRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<{ x: number; y: number; px: number; py: number } | null>(null)
  const maskDragRef = useRef<{ rect: DOMRect; startX: number; startY: number } | null>(null)
  const previewSeq = useRef(0)
  const previewRunning = useRef<Promise<unknown>>(Promise.resolve())
  const windowsSeq = useRef(0)
  const windowsRunning = useRef<Promise<unknown>>(Promise.resolve())

  const cropMode = surfaceMode === 'crop'
  const narrow = cropMode && compare === 'split'

  // Se sair da base Moderna, "Janelas" (exclusivo do pintor) volta para recorte DDS.
  useEffect(() => {
    if (!painterMode && surfaceMode === 'windows') {
      setSurfaceMode('crop')
    }
  }, [painterMode, surfaceMode])

  const computeFitScale = (): number => {
    const pane = paneRef.current ?? stageRef.current
    if (!pane || !preview?.width || !preview?.height) return 1
    const rect = pane.getBoundingClientRect()
    const availW = Math.max(64, rect.width - 24)
    const availH = Math.max(64, rect.height - 24)
    return Math.min(1, availW / preview.width, availH / preview.height)
  }

  const viewRef = useRef({ fit, zoom, pan, preview, navigation, computeFitScale })
  viewRef.current = { fit, zoom, pan, preview, navigation, computeFitScale }

  // Prévia DDS com debounce e fila única: pedido novo descarta o anterior sem empilhar.
  useEffect(() => {
    if (!active || surfaceMode === 'windows' || !baseReady || !recipe || !selectedAtlas) return
    const seq = ++previewSeq.current
    const timer = window.setTimeout(() => {
      setPreviewLoading(true)
      setPreviewError(null)
      const ask = previewRunning.current.then(() =>
        seq === previewSeq.current
          ? themeApi.preview(recipe, selectedAtlas, cropMode, narrow, painterMode ? recipeV2 : null)
          : null,
      )
      previewRunning.current = ask.catch(() => null)
      void ask.then(
        (result) => {
          if (seq !== previewSeq.current || !result || result.stale) return
          setPreview(result)
          setPreviewLoading(false)
        },
        (err) => {
          if (seq !== previewSeq.current) return
          setPreviewError(errorText(err))
          setPreviewLoading(false)
        },
      )
    }, 180)
    return () => window.clearTimeout(timer)
  }, [active, surfaceMode, baseReady, recipe, recipeV2, painterMode, selectedAtlas, cropMode, narrow])

  // Prévia de "Janelas" reais via painter.preview(), fora da linha da interface, descartando pedidos velhos.
  useEffect(() => {
    if (!active || surfaceMode !== 'windows' || !painterMode) return
    const seq = ++windowsSeq.current
    const timer = window.setTimeout(() => {
      setWindowsLoading(true)
      setWindowsError(null)
      const ask = windowsRunning.current.then(() =>
        seq === windowsSeq.current ? themeApi.previewWindows(recipeV2, PAINTER_PREVIEW_WINDOWS) : null,
      )
      windowsRunning.current = ask.catch(() => null)
      void ask.then(
        (result) => {
          if (seq !== windowsSeq.current || !result || result.stale) return
          setWindowsResult(result)
          setWindowsLoading(false)
        },
        (err) => {
          if (seq !== windowsSeq.current) return
          setWindowsError(errorText(err))
          setWindowsLoading(false)
        },
      )
    }, 180)
    return () => window.clearTimeout(timer)
  }, [active, surfaceMode, painterMode, recipeV2])

  useEffect(() => {
    setFit(true)
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }, [selectedAtlas, cropMode, narrow])

  useEffect(() => {
    if (!active || surfaceMode === 'windows') return
    const node = stageRef.current
    if (!node) return
    const onWheel = (event: WheelEvent) => {
      const v = viewRef.current
      if (!v.preview?.ready) return
      const action = wheelAction(v.navigation, event)
      if (!action) return
      event.preventDefault()
      const z0 = v.fit ? v.computeFitScale() : v.zoom
      const p0 = v.fit ? { x: 0, y: 0 } : v.pan
      if (action.kind === 'pan') {
        if (v.fit) {
          setFit(false)
          setZoom(z0)
        }
        setPan({ x: p0.x + action.dx, y: p0.y + action.dy })
        return
      }
      const target = event.target as HTMLElement | null
      const pane = target?.closest('.gf-ts-pane') ?? paneRef.current ?? node
      const rect = pane.getBoundingClientRect()
      const mx = event.clientX - (rect.left + rect.width / 2)
      const my = event.clientY - (rect.top + rect.height / 2)
      const z1 = clampZoom(z0 * (action.zoomIn ? ZOOM_STEP : 1 / ZOOM_STEP))
      const ratio = z1 / z0
      setFit(false)
      setZoom(z1)
      setPan({ x: mx - (mx - p0.x) * ratio, y: my - (my - p0.y) * ratio })
    }
    node.addEventListener('wheel', onWheel, { passive: false })
    return () => node.removeEventListener('wheel', onWheel)
  }, [active, surfaceMode])

  const effectiveZoom = fit ? computeFitScale() : zoom
  const displayPct = Math.round(effectiveZoom * 100)

  const handleZoomBy = (factor: number) => {
    const z0 = fit ? computeFitScale() : zoom
    const p0 = fit ? { x: 0, y: 0 } : pan
    const z1 = clampZoom(z0 * factor)
    const ratio = z1 / z0
    setFit(false)
    setZoom(z1)
    setPan({ x: p0.x * ratio, y: p0.y * ratio })
  }

  const handleZoomOneToOne = () => {
    setFit(false)
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }

  const handleZoomFit = () => {
    setFit(true)
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }

  const toDdsCoords = (rect: DOMRect, clientX: number, clientY: number): [number, number] => {
    const w = preview?.width ?? 1
    const h = preview?.height ?? 1
    const x = Math.max(0, Math.min(w, Math.round(((clientX - rect.left) / Math.max(1, rect.width)) * w)))
    const y = Math.max(0, Math.min(h, Math.round(((clientY - rect.top) / Math.max(1, rect.height)) * h)))
    return [x, y]
  }

  const handlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!preview?.ready || surfaceMode === 'windows') return
    const isPanButton = event.button === 1 || (event.button === 0 && event.altKey)
    if (event.button !== 0 && event.button !== 1) return
    const target = event.target as HTMLElement
    if (target.closest('.gf-ts-zoom-bar') || target.closest('.gf-ts-mask-del')) return
    if (event.button === 1) event.preventDefault()
    if (maskMode && !isPanButton) {
      const box = target.closest('.gf-ts-canvas-box') as HTMLElement | null
      if (!box) return
      const rect = box.getBoundingClientRect()
      const [sx, sy] = toDdsCoords(rect, event.clientX, event.clientY)
      maskDragRef.current = { rect, startX: sx, startY: sy }
      setMaskDraft([sx, sy, 0, 0])
      event.currentTarget.setPointerCapture(event.pointerId)
      return
    }
    const startZoom = fit ? computeFitScale() : zoom
    if (fit) {
      setFit(false)
      setZoom(startZoom)
    }
    dragRef.current = { x: event.clientX, y: event.clientY, px: pan.x, py: pan.y }
    setPanning(true)
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const mDrag = maskDragRef.current
    if (mDrag) {
      const [cx, cy] = toDdsCoords(mDrag.rect, event.clientX, event.clientY)
      const x = Math.min(mDrag.startX, cx)
      const y = Math.min(mDrag.startY, cy)
      setMaskDraft([x, y, Math.abs(cx - mDrag.startX), Math.abs(cy - mDrag.startY)])
      return
    }
    const drag = dragRef.current
    if (!drag) return
    setPan({ x: drag.px + (event.clientX - drag.x), y: drag.py + (event.clientY - drag.y) })
  }

  const handlePointerEnd = () => {
    if (maskDragRef.current) {
      const draft = maskDraft
      maskDragRef.current = null
      setMaskDraft(null)
      if (draft && draft[2] >= 6 && draft[3] >= 6) {
        onCommitMasks([...currentMasks, draft])
      }
      return
    }
    dragRef.current = null
    setPanning(false)
  }

  const handleDoubleClick = (event: ReactMouseEvent<HTMLDivElement>) => {
    if (!preview?.ready || surfaceMode === 'windows' || maskMode || (event.target as HTMLElement).closest('.gf-ts-zoom-bar')) {
      return
    }
    if (fit) {
      setFit(false)
      setZoom(2)
      setPan({ x: 0, y: 0 })
    } else {
      handleZoomFit()
    }
  }

  return (
    <div className="gf-ts-textures" data-testid="studio-textures-view">
      <div className="gf-ts-preview-bar">
        {surfaceMode !== 'windows' && (
          <select
            className="field min-w-0 max-w-[240px] flex-1 text-[12.5px]"
            value={selectedAtlas ?? ''}
            disabled={!atlases.length || !baseReady}
            onChange={(e) => onSelectAtlas(e.target.value)}
            aria-label={t('Textura do preview')}
          >
            {atlases.map((atlas) => (
              <option key={atlas.file} value={atlas.file}>
                {atlas.label}
              </option>
            ))}
          </select>
        )}

        <div className={`gf-ts-seg ${painterMode ? 'gf-ts-seg-3' : 'gf-ts-seg-2'} shrink-0`}>
          <button
            type="button"
            className={surfaceMode === 'crop' ? 'is-active' : ''}
            onClick={() => setSurfaceMode('crop')}
          >
            {t('Recorte 1:1')}
          </button>
          <button
            type="button"
            className={surfaceMode === 'full' ? 'is-active' : ''}
            onClick={() => setSurfaceMode('full')}
          >
            {t('Atlas inteiro')}
          </button>
          {painterMode && (
            <button
              type="button"
              className={surfaceMode === 'windows' ? 'is-active' : ''}
              onClick={() => setSurfaceMode('windows')}
              data-testid="studio-textures-windows-btn"
            >
              {t('Janelas')}
            </button>
          )}
        </div>

        {surfaceMode !== 'windows' && (
          <>
            {!painterMode && <div className="gf-ts-seg gf-ts-seg-3 shrink-0">
              {(
                [
                  ['after', t('Depois')],
                  ['before', t('Antes')],
                  ['split', t('Lado a lado')],
                ] as [CompareView, string][]
              ).map(([val, label]) => (
                <button
                  key={val}
                  type="button"
                  className={compare === val ? 'is-active' : ''}
                  onClick={() => setCompare(val)}
                >
                  {label}
                </button>
              ))}
            </div>}

            <button
              type="button"
              className={`gf-ts-mask-btn ${maskMode ? 'is-active' : ''}`}
              disabled={!preview?.ready || !baseReady}
              onClick={() => setMaskMode((on) => !on)}
              title={t('Desenhe retângulos sobre áreas que o Estúdio não deve pintar')}
              data-testid="theme-studio-mask-toggle"
            >
              <Icon name="lock" size={14} />
              {t('Proteger área')}
              {currentMasks.length > 0 && <span className="gf-ts-mask-count">{currentMasks.length}</span>}
            </button>

            {currentMasks.length > 0 && (
              <button
                type="button"
                className="btn h-8 px-2.5 text-[11.5px]"
                onClick={() => onCommitMasks([])}
                title={t('Remover todas as máscaras deste atlas')}
              >
                {t('Limpar')}
              </button>
            )}
          </>
        )}

        <div className="flex-1" />
        {surfaceMode === 'windows' && windowsResult?.ready && (
          <span className="shrink-0 font-mono text-[11.5px] text-muted">
            {windowsResult.windows.length} · {windowsResult.ms ?? 0} ms
          </span>
        )}
        {surfaceMode !== 'windows' && preview?.ready && preview.width && preview.height && (
          <span className="shrink-0 font-mono text-[11.5px] text-muted">
            {preview.width}×{preview.height} · {preview.ms} ms
          </span>
        )}
      </div>

      {surfaceMode === 'windows' ? (
        <div className="gf-ts-windows-stage" data-testid="studio-windows-preview">
          {windowsError ? (
            <div className="rounded-lg border border-danger/40 bg-card px-5 py-4 text-center text-[13px] text-danger">
              {windowsError}
            </div>
          ) : !windowsResult?.ready ? (
            <div className="rounded-lg border border-border bg-card px-5 py-4 text-center text-[13px] text-muted">
              {t('Gerando janelas…')}
            </div>
          ) : (
            <div className={`gf-ts-win-grid ${windowsLoading ? 'is-loading' : ''}`}>
              {windowsResult.windows.map((win) => (
                <figure key={win.id} className="gf-ts-win-card" data-preview-window={win.id}>
                  <figcaption className="gf-ts-win-head">
                    <span>{win.label}</span>
                    <span className="font-mono text-[11px] text-muted">
                      {win.width}×{win.height}
                    </span>
                  </figcaption>
                  <div className="gf-ts-win-body">
                    <img src={win.image} alt={win.label} draggable={false} />
                  </div>
                </figure>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div
          ref={stageRef}
          className={`gf-ts-stage ${compare === 'split' ? 'is-split' : ''} ${preview?.ready ? (maskMode ? 'is-masking' : panning ? 'is-panning' : 'is-pannable') : ''}`}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerEnd}
          onPointerCancel={handlePointerEnd}
          onDoubleClick={handleDoubleClick}
        >
          {!baseReady ? (
            <div className="flex max-w-md flex-col items-center gap-3 rounded-xl border border-warning/40 bg-card px-6 py-5 text-center shadow-lg">
              <Icon name="info" size={24} className="text-warning" />
              <h2 className="m-0 text-[15px] font-semibold text-bright">
                {activeBase === 'modern'
                  ? t('Precisamos da base UI Violet uma vez')
                  : t('Precisamos da base UI Padrão uma vez')}
              </h2>
              <p className="m-0 text-[12.5px] leading-relaxed text-muted">
                {activeBase === 'modern'
                  ? t('No launcher do jogo, selecione UI Violet e clique em Jogar uma vez — detectamos automaticamente.')
                  : t('No launcher do jogo, selecione UI Padrão e clique em Jogar uma vez — detectamos automaticamente.')}
              </p>
              <span className="text-[11.5px] text-accent-text">{t('Aguardando o launcher aplicar a UI…')}</span>
              {activeBase === 'modern' && (
                <button type="button" className="btn mt-1" onClick={onImportBaseFolder}>
                  {t('Escolher pasta com UI Violet…')}
                </button>
              )}
            </div>
          ) : previewError ? (
            <div className="rounded-lg border border-danger/40 bg-card px-5 py-4 text-center text-[13px] text-danger">
              {previewError}
            </div>
          ) : !preview?.ready || !preview.before || !preview.after ? (
            <div className="rounded-lg border border-border bg-card px-5 py-4 text-center text-[13px] text-muted">
              {t('Gerando preview…')}
            </div>
          ) : (() => {
            const pw = preview.width ?? 1
            const ph = preview.height ?? 1
            const boxStyle = fit
              ? ({ '--ts-scale': effectiveZoom } as CSSProperties)
              : ({
                  width: pw,
                  height: ph,
                  maxWidth: 'none',
                  maxHeight: 'none',
                  transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                  transformOrigin: 'center center',
                  '--ts-scale': zoom,
                } as CSSProperties)

            const renderMaskLayer = (interactive: boolean) => (
              <div className="gf-ts-mask-layer">
                {currentMasks.map(([mx, my, mw, mh], idx) => (
                  <div
                    key={idx}
                    className="gf-ts-mask-rect"
                    style={{
                      left: `${(mx / pw) * 100}%`,
                      top: `${(my / ph) * 100}%`,
                      width: `${(mw / pw) * 100}%`,
                      height: `${(mh / ph) * 100}%`,
                    }}
                  >
                    {interactive && (
                      <button
                        type="button"
                        className="gf-ts-mask-del"
                        title={t('Remover máscara')}
                        aria-label={t('Remover máscara')}
                        onClick={(e) => {
                          e.stopPropagation()
                          onCommitMasks(currentMasks.filter((_, i) => i !== idx))
                        }}
                      >
                        ×
                      </button>
                    )}
                  </div>
                ))}
                {maskDraft && maskDraft[2] > 0 && maskDraft[3] > 0 && (
                  <div
                    className="gf-ts-mask-draft"
                    style={{
                      left: `${(maskDraft[0] / pw) * 100}%`,
                      top: `${(maskDraft[1] / ph) * 100}%`,
                      width: `${(maskDraft[2] / pw) * 100}%`,
                      height: `${(maskDraft[3] / ph) * 100}%`,
                    }}
                  />
                )}
              </div>
            )

            const renderBox = (src: string, alt: string, interactive: boolean) => (
              <div className={`gf-ts-canvas-box ${fit ? 'is-fit' : ''}`} style={boxStyle}>
                <img
                  src={src}
                  alt={alt}
                  draggable={false}
                  className={`gf-ts-img ${!fit && zoom >= 1.5 ? 'is-pixelated' : ''} ${previewLoading ? 'is-loading' : ''}`}
                  style={fit ? undefined : { width: pw, height: ph }}
                />
                {renderMaskLayer(interactive)}
              </div>
            )

            return compare === 'split' ? (
              <>
                <div ref={paneRef} className="gf-ts-pane">
                  <span className="gf-ts-img-tag">{t('Antes')}</span>
                  {renderBox(preview.before, t('Antes'), true)}
                </div>
                <div className="gf-ts-pane">
                  <span className="gf-ts-img-tag">{t('Depois')}</span>
                  {renderBox(preview.after, t('Depois'), true)}
                </div>
              </>
            ) : (
              <div ref={paneRef} className="gf-ts-pane">
                {!painterMode && <span className="gf-ts-img-tag">{compare === 'before' ? t('Antes') : t('Depois')}</span>}
                {renderBox(
                  compare === 'before' ? preview.before : preview.after,
                  compare === 'before' ? t('Antes') : t('Depois'),
                  true,
                )}
              </div>
            )
          })()}

          {preview?.ready && baseReady && (
            <div className="gf-ts-zoom-bar" role="toolbar" aria-label={t('Controles de zoom')}>
              <button type="button" title={t('Reduzir zoom')} aria-label={t('Reduzir zoom')} onClick={() => handleZoomBy(1 / ZOOM_STEP)}>
                −
              </button>
              <span className="gf-ts-zoom-pct">{displayPct}%</span>
              <button type="button" title={t('Aumentar zoom')} aria-label={t('Aumentar zoom')} onClick={() => handleZoomBy(ZOOM_STEP)}>
                +
              </button>
              <button
                type="button"
                className={!fit && Math.abs(zoom - 1) < 0.02 ? 'is-active' : ''}
                title={t('Tamanho real (1:1)')}
                onClick={handleZoomOneToOne}
              >
                1:1
              </button>
              <button type="button" className={fit ? 'is-active' : ''} onClick={handleZoomFit}>
                {t('Enquadrar')}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
