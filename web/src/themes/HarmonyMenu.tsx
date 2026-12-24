/** Ajudante opcional: monta as cores do tema a partir de uma cor e de um padrão da roda. */
import { useEffect, useRef, useState } from 'react'
import { useT } from '../i18n'
import { HARMONY_IDS, harmonyRecipe, type HarmonyId, type HarmonyTone } from './harmony'
import { luminance } from './shapes'
import type { ModuleId, RecipeV2 } from './recipe'

interface HarmonyMenuProps {
  recipe: RecipeV2
  locks: Partial<Record<ModuleId, boolean>>
  disabled: boolean
  /** `first` é falso enquanto a mesma cor é arrastada: um Desfazer só para o gesto inteiro. */
  onApply: (next: RecipeV2, first: boolean) => void
}

export function HarmonyMenu({ recipe, locks, disabled, onApply }: HarmonyMenuProps) {
  const t = useT()
  const rootRef = useRef<HTMLDivElement>(null)
  const dragging = useRef(false)
  const [open, setOpen] = useState(false)
  const [base, setBase] = useState('#ffc729')
  const [tone, setTone] = useState<HarmonyTone>('dark')
  const [chosen, setChosen] = useState<HarmonyId | null>(null)

  useEffect(() => {
    if (!open) return
    const onDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      event.stopPropagation()
      setOpen(false)
    }
    window.addEventListener('pointerdown', onDown, true)
    window.addEventListener('keydown', onKey, true)
    return () => {
      window.removeEventListener('pointerdown', onDown, true)
      window.removeEventListener('keydown', onKey, true)
    }
  }, [open])

  const names: Record<HarmonyId, [string, string]> = {
    mono: [t('Uma cor só'), t('Tons da mesma cor')],
    analogous: [t('Análogas'), t('Vizinhas: suave')],
    complementary: [t('Complementar'), t('Opostas: contraste forte')],
    split: [t('Complementar dividida'), t('Contraste mais leve')],
    triad: [t('Tríade'), t('Três cores distantes')],
    square: [t('Quadrado'), t('Quatro cores: mais colorido')],
  }

  const toggle = () => {
    if (!open) {
      setBase(recipe.title.lineColor)
      setTone(luminance(recipe.window.color) > 0.35 ? 'light' : 'dark')
      setChosen(null)
      dragging.current = false
    }
    setOpen(!open)
  }
  const apply = (id: HarmonyId | null, color: string, nextTone: HarmonyTone, first = true) => {
    if (id) onApply(harmonyRecipe(recipe, color, id, nextTone, locks), first)
  }

  return (
    <div ref={rootRef} className="gf-ts-harmony">
      <button
        type="button"
        className={`gf-ts-btn ${open ? 'is-active' : ''}`}
        disabled={disabled}
        aria-expanded={open}
        onClick={toggle}
        data-testid="studio-harmony"
      >
        {t('Combinar cores')}
      </button>
      {open && (
        <div className="gf-ts-harmony-pop" role="dialog" aria-label={t('Combinar cores')} data-testid="studio-harmony-pop">
          <div className="gf-ts-harmony-top">
            <label className="gf-ts-harmony-base">
              <input
                type="color"
                value={base}
                aria-label={t('Cor de destaque')}
                onChange={(event) => {
                  const color = event.target.value
                  setBase(color)
                  apply(chosen, color, tone, !dragging.current)
                  dragging.current = Boolean(chosen)
                }}
              />
              <span>{t('Cor de destaque')}</span>
            </label>
            <div className="gf-ts-seg gf-ts-seg-2">
              {(['dark', 'light'] as const).map((value) => (
                <button
                  key={value}
                  type="button"
                  className={tone === value ? 'is-active' : ''}
                  onClick={() => {
                    setTone(value)
                    dragging.current = false
                    apply(chosen, base, value)
                  }}
                >
                  {value === 'dark' ? t('Escuro') : t('Claro')}
                </button>
              ))}
            </div>
          </div>
          <div className="gf-ts-harmony-list">
            {HARMONY_IDS.map((id) => {
              const sample = harmonyRecipe(recipe, base, id, tone)
              return (
                <button
                  key={id}
                  type="button"
                  className={chosen === id ? 'is-active' : ''}
                  aria-pressed={chosen === id}
                  data-harmony={id}
                  onClick={() => {
                    setChosen(id)
                    dragging.current = false
                    apply(id, base, tone)
                  }}
                >
                  <span className="gf-ts-harmony-swatch" aria-hidden="true">
                    <i style={{ flex: 5, background: sample.window.color }} />
                    <i style={{ flex: 3, background: sample.title.top }} />
                    <i style={{ flex: 2, background: sample.buttons.color }} />
                    <i style={{ flex: 1, background: sample.title.lineColor }} />
                  </span>
                  <strong>{names[id][0]}</strong>
                  <small>{names[id][1]}</small>
                </button>
              )
            })}
          </div>
          <p className="gf-ts-harmony-note">{t('Muda só as cores. Formas e partes travadas ficam como estão.')}</p>
        </div>
      )}
    </div>
  )
}
