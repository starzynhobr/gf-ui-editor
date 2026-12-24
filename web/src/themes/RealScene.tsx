/** Cena com as janelas reais do jogo, pintadas pelo mesmo motor que cria a UI. */
import { useEffect, useMemo, useRef, useState } from 'react'
import { errorText } from '../api'
import { useT } from '../i18n'
import { useNavigationStyle } from '../canvas/navigationStyle'
import { wheelAction } from '../canvas/wheel'
import { themeApi, type ThemeSceneResult, type ThemeSceneSpot } from './themeApi'
import type { ModuleId, RecipeV2 } from './recipe'
import SCENE_BACKGROUND_URL from './assets/cena.jpg'

const MAX_ZOOM = 6
const STEP = 1.25

interface View {
  zoom: number
  x: number
  y: number
}

interface RealSceneProps {
  recipe: RecipeV2
  /** Janela fora da cena que a pessoa está ajustando. */
  focus?: string | null
  enabledModules: ReadonlySet<string>
  onPickModule: (moduleId: ModuleId) => void
}

export function RealScene({ recipe, focus = null, enabledModules, onPickModule }: RealSceneProps) {
  const t = useT()
  const wrapRef = useRef<HTMLDivElement>(null)
  const [scene, setScene] = useState<ThemeSceneResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [fitScale, setFitScale] = useState(1)
  /** null = enquadrado. x e y são o deslocamento do centro, em pixels da tela. */
  const [view, setView] = useState<View | null>(null)
  const drag = useRef<{ x: number; y: number; from: View; moved: boolean } | null>(null)
  const navigation = useNavigationStyle()
  const scale = view?.zoom ?? fitScale
  const [hover, setHover] = useState<ThemeSceneSpot | null>(null)
  const seq = useRef(0)
  const running = useRef<Promise<unknown>>(Promise.resolve())

  // Um pedido por vez: enquanto o motor pinta, só o ajuste mais novo fica na fila.
  useEffect(() => {
    const mine = ++seq.current
    const timer = window.setTimeout(() => {
      const ask = running.current.then(() => (mine === seq.current ? themeApi.scene(recipe, focus) : null))
      running.current = ask.catch(() => null)
      void ask.then(
        (result) => {
          if (mine !== seq.current || !result?.image) return
          setScene(result)
          setError(null)
        },
        (err) => {
          if (mine === seq.current) setError(errorText(err))
        },
      )
    }, 60)
    return () => window.clearTimeout(timer)
  }, [recipe, focus])

  const width = scene?.width ?? 1200
  const height = scene?.height ?? 658
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const update = () => {
      if (el.clientWidth && el.clientHeight) {
        setFitScale(Math.min(1, (el.clientWidth - 16) / width, (el.clientHeight - 16) / height))
      }
    }
    update()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(update)
    observer.observe(el)
    return () => observer.disconnect()
  }, [width, height])

  /** Aproxima mantendo parado o ponto (mx, my), medido a partir do centro da área. */
  const zoomBy = (factor: number, mx = 0, my = 0) =>
    setView((current) => {
      const from = current ?? { zoom: fitScale, x: 0, y: 0 }
      const zoom = Math.min(MAX_ZOOM, from.zoom * factor)
      if (zoom <= fitScale) return null
      const ratio = zoom / from.zoom
      return { zoom, x: mx - (mx - from.x) * ratio, y: my - (my - from.y) * ratio }
    })

  // O React registra a roda como passiva; aqui ela precisa segurar a rolagem.
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const onWheel = (event: WheelEvent) => {
      const action = wheelAction(navigation, event)
      if (!action) return
      event.preventDefault()
      if (action.kind === 'pan') {
        setView((v) => v && { ...v, x: v.x + action.dx, y: v.y + action.dy })
        return
      }
      const box = el.getBoundingClientRect()
      zoomBy(action.zoomIn ? STEP : 1 / STEP, event.clientX - box.left - box.width / 2, event.clientY - box.top - box.height / 2)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  })

  const spots = useMemo(
    () => (scene?.spots ?? []).filter((spot) => enabledModules.has(spot.module)),
    [scene, enabledModules],
  )
  const labels: Record<string, string> = {
    window: t('Fundo'),
    title: t('Topo'),
    corners: t('Cantos'),
    buttons: t('Botões'),
    topButtons: t('Fechar, ? e config'),
    slots: t('Slots'),
    hud: t('Foto e barras'),
  }

  // As peças vêm da maior para a menor: a última debaixo do mouse é a mais específica.
  const spotAt = (event: React.MouseEvent<HTMLElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    const x = (event.clientX - box.left) / scale
    const y = (event.clientY - box.top) / scale
    return spots.findLast((s) => x >= s.x && y >= s.y && x < s.x + s.w && y < s.y + s.h) ?? null
  }

  return (
    <div
      ref={wrapRef}
      className={`gf-ts-scene-wrap gf-ts-real-wrap ${view ? 'is-zoomed' : ''}`}
      data-testid="studio-real-scene"
      onPointerDown={(event) => {
        if (!view || event.button > 1 || (event.target as HTMLElement).closest('.gf-ts-zoom-bar')) return
        drag.current = { x: event.clientX, y: event.clientY, from: view, moved: false }
      }}
      onPointerMove={(event) => {
        const d = drag.current
        if (!d) return
        if (!event.buttons) {
          drag.current = null
          return
        }
        const dx = event.clientX - d.x
        const dy = event.clientY - d.y
        // Até 4 px ainda é um clique na peça.
        if (!d.moved && Math.hypot(dx, dy) < 4) return
        if (!d.moved) event.currentTarget.setPointerCapture(event.pointerId)
        d.moved = true
        setHover(null)
        setView({ ...d.from, x: d.from.x + dx, y: d.from.y + dy })
      }}
      onPointerUp={() => {
        // O clique vem logo depois do soltar: ele ainda precisa saber se houve arrasto.
        window.setTimeout(() => (drag.current = null))
      }}
    >
      <div
        className="gf-ts-scene-frame gf-ts-real-scene"
        style={{ width: Math.round(width * scale), height: Math.round(height * scale), backgroundImage: `url(${SCENE_BACKGROUND_URL})`, transform: view ? `translate(${view.x}px, ${view.y}px)` : undefined, cursor: hover ? 'pointer' : undefined }}
        onMouseMove={(event) => {
          if (drag.current?.moved) return
          const next = spotAt(event)
          if (next !== hover) setHover(next)
        }}
        onMouseLeave={() => setHover(null)}
        onClick={(event) => {
          if (drag.current?.moved) return
          const spot = spotAt(event)
          if (spot) onPickModule(spot.module as ModuleId)
        }}
      >
        {scene && <img src={scene.image} alt={t('Janelas do jogo com o seu tema')} draggable={false} style={{ imageRendering: scale > 1 ? 'pixelated' : undefined }} />}
        {!scene && !error && <p className="gf-ts-real-note">{t('Pintando as janelas…')}</p>}
        {error && <p className="gf-ts-real-note is-error">{error}</p>}
        {hover && (
          <div
            className="gf-ts-real-hover"
            style={{ left: hover.x * scale, top: hover.y * scale, width: hover.w * scale, height: hover.h * scale }}
          >
            <span className="gf-ts-spot-tag">{labels[hover.module]}</span>
          </div>
        )}
      </div>
      <div className="gf-ts-zoom-bar" data-testid="studio-scene-zoom">
        <button type="button" title={t('Reduzir zoom')} aria-label={t('Reduzir zoom')} onClick={() => zoomBy(1 / STEP)}>
          −
        </button>
        <span className="gf-ts-zoom-pct">{Math.round(scale * 100)}%</span>
        <button type="button" title={t('Aumentar zoom')} aria-label={t('Aumentar zoom')} onClick={() => zoomBy(STEP)}>
          +
        </button>
        <button type="button" className={view ? '' : 'is-active'} onClick={() => setView(null)}>
          {t('Enquadrar')}
        </button>
      </div>
    </div>
  )
}
