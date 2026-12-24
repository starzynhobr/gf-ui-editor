/** A mesma UI com HP e MP embaixo: a escolha no envio e as fotinhas na página da UI. */
import { useEffect, useState } from 'react'
import { useT } from '../i18n'
import { HudModelGrid } from '../themes/HudModels'
import type { HudModelItem } from '../themes/themeApi'
import '../themes/themes.css'
import { CatalogImage } from './CatalogHost'
import { catalogApi, isError, type LayoutId, type LayoutOption } from './catalogApi'

const DEFAULT_MODEL = 'faixa'

export function layoutLabel(layout: LayoutId, t: (text: string) => string): string {
  return layout === 'bottom' ? t('HP e MP embaixo') : t('HP e MP em cima')
}

/** Liga a segunda versão e escolhe o modelo da placa. `model` nulo = só a versão do projeto. */
export function BottomVersionField({ model, projectRoot, onChange }: {
  model: string | null
  projectRoot: string | null
  onChange: (model: string | null) => void
}) {
  const t = useT()
  const [items, setItems] = useState<HudModelItem[]>()
  const [photo, setPhoto] = useState<{ model: string; image: string } | null>(null)
  const [failed, setFailed] = useState(false)
  const enabled = model !== null

  useEffect(() => {
    if (!enabled) return
    let active = true
    catalogApi.bottomModels(projectRoot).then(
      (result) => {
        if (!active) return
        if (isError(result)) setFailed(true)
        else setItems(result.models)
      },
      () => active && setFailed(true),
    )
    return () => {
      active = false
    }
  }, [enabled, projectRoot])

  useEffect(() => {
    if (!model) return
    let active = true
    catalogApi.bottomPhoto(model, projectRoot).then(
      (result) => {
        if (active && !isError(result)) setPhoto({ model, image: result.image })
      },
      () => undefined,
    )
    return () => {
      active = false
    }
  }, [model, projectRoot])

  return (
    <div className="gf-catalog-bottom" data-testid="catalog-bottom">
      <label className="gf-catalog-check">
        <input
          type="checkbox"
          checked={enabled}
          onChange={(event) => onChange(event.currentTarget.checked ? DEFAULT_MODEL : null)}
          data-testid="catalog-bottom-toggle"
        />
        {t('Incluir também a versão com HP e MP embaixo')}
      </label>
      <p className="gf-catalog-field-hint">
        {t('O editor monta a segunda versão nas cores da sua UI. No catálogo continua uma UI só, e quem baixa escolhe uma das duas.')}
      </p>
      {enabled && failed && <p className="text-warning">{t('Não foi possível montar a versão com HP e MP embaixo.')}</p>}
      {enabled && !failed && (
        <>
          <div className="gf-catalog-bottom-photo">
            {photo?.model === model ? <img src={photo.image} alt={t('HP e MP embaixo')} /> : <span>{t('Carregando…')}</span>}
          </div>
          <HudModelGrid label={t('Modelo')} items={items} value={model} onSelect={onChange} />
        </>
      )}
    </div>
  )
}

/** Duas fotinhas: a escolhida é a que Instalar e Abrir para editar usam. */
export function LayoutPicker({ layouts, value, onChange }: {
  layouts: LayoutOption[]
  value: LayoutId
  onChange: (layout: LayoutId) => void
}) {
  const t = useT()
  return (
    <div className="gf-catalog-layouts" role="group" aria-label={t('Escolha a versão')} data-testid="catalog-layouts">
      {layouts.map((item) => (
        <button key={item.id} type="button" aria-pressed={value === item.layout} onClick={() => onChange(item.layout)} data-layout={item.layout}>
          <CatalogImage url={item.cover_url} alt="" />
          {layoutLabel(item.layout, t)}
        </button>
      ))}
    </div>
  )
}
