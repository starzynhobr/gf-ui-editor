// Faixa inferior "Pontos de partida": mini-janelas desenhadas com a própria receita de cada preset.
import { useEffect, useRef, useState } from 'react'
import { useT } from '../i18n'
import { Icon } from '../ui/Icon'
import type { RecipeV2 } from './recipe'
import { BUTTON_CLIPS, cornerClipPath, mixHex, titleBackgroundCss, windowBackgroundCss } from './shapes'

export interface PresetCardItem {
  id: string
  name: string
  recipe: RecipeV2
  extraFillStops?: readonly string[] | null
  fillDirection?: 'diagonal' | 'horizontal' | 'vertical'
}

interface PresetStripProps {
  items: readonly PresetCardItem[]
  activeId: string | null
  onSelect: (item: PresetCardItem) => void
}

export function PresetStrip({ items, activeId, onSelect }: PresetStripProps) {
  const t = useT()
  const row = useRef<HTMLDivElement>(null)
  // Quanto da lista está escondido em cada lado: liga as setas e o esmaecido da borda.
  const [more, setMore] = useState({ left: false, right: false })

  useEffect(() => {
    const element = row.current
    if (!element) return
    const update = () => {
      const left = element.scrollLeft > 2
      const right = element.scrollLeft + element.clientWidth < element.scrollWidth - 2
      setMore((prev) => (prev.left === left && prev.right === right ? prev : { left, right }))
    }
    // A roda do mouse anda a lista para o lado.
    const wheel = (event: WheelEvent) => {
      if (event.deltaY === 0 || event.shiftKey || element.scrollWidth <= element.clientWidth) return
      event.preventDefault()
      element.scrollLeft += event.deltaY
    }
    update()
    element.addEventListener('scroll', update, { passive: true })
    element.addEventListener('wheel', wheel, { passive: false })
    globalThis.addEventListener('resize', update)
    return () => {
      element.removeEventListener('scroll', update)
      element.removeEventListener('wheel', wheel)
      globalThis.removeEventListener('resize', update)
    }
  }, [items.length])

  const page = (direction: 1 | -1) => {
    const element = row.current
    element?.scrollBy({ left: direction * element.clientWidth * 0.8, behavior: 'smooth' })
  }

  return (
    <section aria-label={t('Pontos de partida')} className="gf-ts-presets-bar">
      <div className="gf-ts-presets-head">
        <h2 className="gf-ts-presets-heading">
          {t('Pontos de partida')} <span>{items.length}</span>
        </h2>
        {(more.left || more.right) && (
          <span className="gf-ts-presets-arrows">
            <button type="button" className="is-back" aria-label={t('Anterior')} disabled={!more.left} onClick={() => page(-1)}>
              <Icon name="chevron-right" size={16} />
            </button>
            <button type="button" aria-label={t('Próximo')} disabled={!more.right} onClick={() => page(1)}>
              <Icon name="chevron-right" size={16} />
            </button>
          </span>
        )}
      </div>
      <div ref={row} className={`gf-ts-presets-row ${more.left ? 'has-left' : ''} ${more.right ? 'has-right' : ''}`}>
        {items.map((item) => {
          const r = item.recipe
          const clip = cornerClipPath(r.corners.shape, Math.min(8, r.corners.size * 0.7), r.corners.where)
          const active = activeId === item.id
          return (
            <button
              key={item.id}
              type="button"
              className={`gf-ts-preset-card ${active ? 'is-active' : ''}`}
              aria-pressed={active}
              data-preset-id={item.id}
              title={t(item.name)}
              onClick={() => onSelect(item)}
            >
              <span className="gf-ts-preset-thumb" aria-hidden="true">
                <span
                  style={{
                    position: 'absolute',
                    inset: 0,
                    clipPath: clip,
                    background: r.window.border,
                  }}
                />
                <span
                  style={{
                    position: 'absolute',
                    inset: 1.5,
                    clipPath: clip,
                    background: windowBackgroundCss(r.window, r.pattern, item.extraFillStops, item.fillDirection),
                  }}
                >
                  <span
                    style={{
                      position: 'absolute',
                      left: 0,
                      right: 0,
                      top: 0,
                      height: 12,
                      borderBottom: `1px solid ${r.title.lineColor}`,
                      background: titleBackgroundCss(r.title, r.pattern),
                    }}
                  />
                  <span
                    style={{
                      position: 'absolute',
                      right: 8,
                      bottom: 7,
                      width: 30,
                      height: 10,
                      clipPath: BUTTON_CLIPS[r.buttons.shape],
                      background: mixHex(r.buttons.color, '#ffffff', 0.15),
                    }}
                  />
                </span>
              </span>
              <span className="gf-ts-preset-title">{item.name}</span>
            </button>
          )
        })}
      </div>
    </section>
  )
}
