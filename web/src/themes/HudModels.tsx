/** Escolha do modelo da placa e do alvo, com miniaturas nas cores do tema. */
import { useEffect, useRef, useState } from 'react'
import { useT } from '../i18n'
import type { RecipeV2 } from './recipe'
import { themeApi, type HudModelItem, type HudPlaceId } from './themeApi'

const DELAY_MS = 350

export function useHudModels(recipe: RecipeV2, enabled: boolean): Partial<Record<HudPlaceId, HudModelItem[]>> {
  const [models, setModels] = useState<Partial<Record<HudPlaceId, HudModelItem[]>>>({})
  const request = useRef(0)
  // Só o que pinta os modelos: trocar de modelo ou de imagem não refaz as miniaturas.
  const { window, title, corners, text, hud, buttons, slots } = recipe
  const key = JSON.stringify([window, title, corners, text, hud.hp, hud.mp, hud.exp, buttons, slots])
  useEffect(() => {
    if (!enabled) return
    const id = ++request.current
    const timer = globalThis.setTimeout(() => {
      themeApi.hudModels(recipe).then(
        (result) => id === request.current && setModels(result.models),
        () => undefined,
      )
    }, DELAY_MS)
    return () => globalThis.clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled])
  return models
}

export function HudModelGrid({ label, items, value, wide = false, onSelect }: {
  label: string
  items: HudModelItem[] | undefined
  value: string
  wide?: boolean
  onSelect: (id: string) => void
}) {
  const t = useT()
  return (
    <div role="group" aria-label={label} className="gf-ts-ctrl-group">
      <span className="gf-ts-ctrl-label">{label}</span>
      {!items && <span className="gf-ts-base-help">{t('Carregando…')}</span>}
      <div className={`gf-ts-models ${wide ? 'is-wide' : ''}`}>
        {items?.map((item) => (
          <button
            key={item.id}
            type="button"
            className={value === item.id ? 'is-active' : ''}
            aria-pressed={value === item.id}
            data-hud-model={item.id}
            onClick={() => onSelect(item.id)}
          >
            <span><img src={item.image} alt="" draggable={false} /></span>
            {t(item.name)}
          </button>
        ))}
      </div>
    </div>
  )
}
