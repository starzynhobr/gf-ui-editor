// Ícones de skill lado a lado (antes → depois), ampliados sem suavizar (pixel art): "O que muda"
// no detalhe de um pacote de ícones e a escolha dos ícones da capa no envio.
import { useEffect, useState } from 'react'
import { useT } from '../i18n'
import { Icon } from '../ui/Icon'
import { catalogApi, isError, type IconPair } from './catalogApi'
import { errorMessage } from './labels'

const BATCH = 60 // ícones por chamada da ponte (o Python corta no mesmo número)
export const DETAIL_FIRST = 24 // o detalhe mostra estes e "Ver todos"

/** Carrega os pares de `names` (em lotes) de uma fonte; recarrega quando a fonte muda. */
export function useIconPairs(names: string[], source: string | null, projectRoot?: string | null): Record<string, IconPair> {
  const [pairs, setPairs] = useState<Record<string, IconPair>>({})
  const key = names.join('|')
  useEffect(() => {
    setPairs({})
    if (!source || !names.length) return
    let active = true
    void (async () => {
      for (let start = 0; start < names.length && active; start += BATCH) {
        const slice = names.slice(start, start + BATCH)
        const batch = projectRoot
          ? await catalogApi.iconImages(slice, source, projectRoot)
          : await catalogApi.iconImages(slice, source)
        if (!active) return
        setPairs((current) => ({ ...current, ...Object.fromEntries(batch.map((pair) => [pair.name, pair])) }))
      }
    })()
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, source, projectRoot])
  return pairs
}

function IconImage({ src, label, kind }: { src: string | null | undefined; label: string; kind: 'before' | 'after' }) {
  if (!src) return <span className={`gf-icon-img gf-icon-missing gf-icon-${kind}`} aria-label={label}>?</span>
  return <img className={`gf-icon-img gf-icon-${kind}`} src={src} alt={label} draggable={false} />
}

/** Um ícone: oficial → novo, e o nome da skill (ou do arquivo). */
export function IconPairCell({ name, pair, skill }: { name: string; pair?: IconPair; skill?: string | null }) {
  const t = useT()
  const label = skill ?? pair?.skill ?? null
  return (
    <div className="gf-icon-pair" title={label ? `${label}\n${name}` : name} data-testid="icon-pair">
      <div className="gf-icon-images">
        <IconImage src={pair?.before} label={t('Antes')} kind="before" />
        <Icon name="chevron-right" size={14} className="gf-icon-arrow" />
        <IconImage src={pair?.after} label={t('Depois')} kind="after" />
      </div>
      <span className="gf-icon-label">{label ?? name}</span>
      {label && <span className="gf-icon-file">{name}</span>}
    </div>
  )
}

/** "O que muda" num pacote de ícones: contagem e a grade antes → depois. O "antes" vem do jogo
 * de quem olha; o "depois" pede baixar o pacote (pequeno) e só então aparece. */
export function IconChanges({ id, names, count }: { id: string; names: string[]; count: number }) {
  const t = useT()
  const [all, setAll] = useState(false)
  const [preview, setPreview] = useState<'idle' | 'loading' | 'ready'>('idle')
  const [error, setError] = useState<string | null>(null)
  const shown = all ? names : names.slice(0, DETAIL_FIRST)
  const before = useIconPairs(shown, 'game')
  const after = useIconPairs(shown, preview === 'ready' ? `package:${id}` : null)

  const load = async () => {
    setPreview('loading')
    setError(null)
    const result = await catalogApi.iconPreview(id)
    if (isError(result)) {
      setError(errorMessage(result))
      setPreview('idle')
    } else setPreview('ready')
  }

  return (
    <section className="gf-catalog-text-changes" data-testid="catalog-icon-changes">
      <h3 className="section-label">{t('O que muda')}</h3>
      <div className="gf-catalog-facts">
        <span>{t('{count} ícones de skill', { count })}</span>
        <span>{t('Vai por cima de qualquer UI')}</span>
      </div>
      {preview !== 'ready' && (
        <div className="gf-icon-preview-row">
          <button className="btn" disabled={preview === 'loading'} onClick={() => void load()} data-testid="catalog-icon-preview">
            <Icon name="image" size={14} />
            {preview === 'loading' ? t('Baixando…') : t('Ver os ícones novos')}
          </button>
          <span className="gf-catalog-field-hint">{t('Baixa o pacote só para mostrar (não instala nada).')}</span>
        </div>
      )}
      {error && <div className="hint-warning">{error}</div>}
      <div className="gf-icon-grid">
        {shown.map((name) => (
          <IconPairCell key={name} name={name} pair={after[name] ?? before[name]} />
        ))}
      </div>
      {!all && names.length > DETAIL_FIRST && (
        <button className="btn btn-ghost" onClick={() => setAll(true)} data-testid="catalog-icon-all">
          {t('Ver todos ({count})', { count: names.length })}
        </button>
      )}
    </section>
  )
}
