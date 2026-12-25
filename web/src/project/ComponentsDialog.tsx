// Importar componentes: modelos prontos ou a peça de outro projeto, já com as cores da UI aberta.
import { useEffect, useRef, useState } from 'react'
import { api, errorText } from '../api'
import { t, useT } from '../i18n'
import { HudModelGrid } from '../themes/HudModels'
import '../themes/themes.css'
import { Modal, openDialog } from '../ui/dialogs'
import { toolsApi, type ComponentKind, type ComponentList, type ComponentPreview, type ComponentSpec } from './toolsApi'

const KINDS: ComponentKind[] = ['plate', 'target', 'character']

function kindLabel(kind: ComponentKind): string {
  if (kind === 'plate') return t('HP e MP')
  return kind === 'target' ? t('Alvo') : t('Personagem (C)')
}

function placeLabel(place: string): string {
  if (place === 'top') return t('Modelos em cima')
  if (place === 'character') return t('Modelos prontos')
  return place === 'bottom' ? t('Modelos embaixo') : t('Modelos prontos')
}

function Components({ onDone }: { onDone: (spec: ComponentSpec | null) => void }) {
  useT()
  const [kind, setKind] = useState<ComponentKind>('plate')
  const [lists, setLists] = useState<Partial<Record<ComponentKind, ComponentList>>>({})
  const [spec, setSpec] = useState<ComponentSpec | null>(null)
  const [recolor, setRecolor] = useState(true)
  const [view, setView] = useState<'detail' | 'screen'>('detail')
  const [preview, setPreview] = useState<{ key: string; images: ComponentPreview } | null>(null)
  const [error, setError] = useState<{ key: string; text: string } | null>(null)
  const [zip, setZip] = useState<{ path: string; name: string } | null>(null)
  const request = useRef(0)
  const list = lists[kind]
  const chosen: ComponentSpec | null = spec && (spec.source || spec.zip) ? { ...spec, recolor } : spec
  const key = chosen ? JSON.stringify(chosen) : ''

  useEffect(() => {
    if (lists[kind]) return
    let active = true
    toolsApi.componentsList(kind).then(
      (result) => active && setLists((current) => ({ ...current, [kind]: result })),
      (reason) => active && setError({ key: '', text: errorText(reason) }),
    )
    return () => {
      active = false
    }
  }, [kind, lists])

  useEffect(() => {
    if (!key) return
    const id = ++request.current
    toolsApi.componentsPreview(JSON.parse(key) as ComponentSpec).then(
      (images) => id === request.current && setPreview({ key, images }),
      (reason) => id === request.current && setError({ key, text: errorText(reason) }),
    )
  }, [key])

  const pickZip = async () => {
    const picked = await api.pickSource('zip').catch(() => null)
    if (!picked) return
    setZip({ path: picked.path, name: picked.path.split(/[\\/]/).pop() ?? picked.path })
    setSpec({ kind, zip: picked.path })
  }

  const ready = preview?.key === key ? preview.images : null
  const failed = error?.key === key ? error.text : ''
  return (
    <Modal
      title={t('Importar componentes')}
      width={1080}
      onClose={() => onDone(null)}
      footer={
        <>
          <button className="btn" onClick={() => onDone(null)}>
            {t('Cancelar')}
          </button>
          <button className="btn btn-primary" disabled={!ready} onClick={() => chosen && onDone(chosen)} data-testid="components-import">
            {t('Importar')}
          </button>
        </>
      }
    >
      <div className="grid grid-cols-[340px_minmax(0,1fr)] gap-5" data-testid="components-dialog">
        <div className="flex max-h-[62vh] min-h-0 flex-col gap-3">
          <div className="flex gap-1" role="tablist">
            {KINDS.map((item) => (
              <button
                key={item}
                role="tab"
                aria-selected={kind === item}
                className={`btn h-8 flex-1 px-2 ${kind === item ? 'border-accent-border bg-accent-soft text-accent-text' : ''}`}
                onClick={() => {
                  setKind(item)
                  setSpec(null)
                }}
                data-testid={`components-${item}`}
              >
                {kindLabel(item)}
              </button>
            ))}
          </div>
          <div className="gf-components-list min-h-0 flex-1 space-y-4 overflow-y-auto pr-1">
            {!list && <p className="text-muted">{t('Carregando…')}</p>}
            {list?.models.map(({ place, items }) => (
              <HudModelGrid
                key={place}
                label={placeLabel(place)}
                items={items}
                value={spec?.place === place ? (spec.model ?? '') : ''}
                onSelect={(model) => setSpec({ kind, place, model })}
              />
            ))}
            {list && (
              <section data-testid="components-sources">
                <div className="font-semibold text-text">{t('De outra UI')}</div>
                <p className="mb-2 text-[12px] leading-snug text-muted">{t('Traz a peça no formato e na posição da outra UI: um projeto seu ou um .zip baixado.')}</p>
                <div className="mb-2 flex items-center gap-2">
                  <button className="btn h-8 shrink-0" onClick={() => void pickZip()} data-testid="components-zip">
                    {t('Escolher .zip…')}
                  </button>
                  {zip && (
                    <button
                      className={`min-w-0 truncate rounded px-2 py-1 text-[12.5px] ${spec?.zip === zip.path ? 'bg-selected font-semibold text-bright' : 'text-text hover:bg-hover'}`}
                      aria-pressed={spec?.zip === zip.path}
                      title={zip.path}
                      onClick={() => setSpec({ kind, zip: zip.path })}
                    >
                      {zip.name}
                    </button>
                  )}
                </div>
                {!list.sources.length && <p className="text-[12.5px] text-muted">{t('Nenhum outro projeto tem esta janela.')}</p>}
                <div className="rounded-md border border-border bg-card">
                  {list.sources.map((item) => (
                    <button
                      key={item.root}
                      className={`block w-full truncate border-b border-border/60 px-3 py-1.5 text-left text-[12.5px] last:border-b-0 ${
                        spec?.source === item.root ? 'bg-selected font-semibold text-bright' : 'text-text hover:bg-hover'
                      }`}
                      aria-pressed={spec?.source === item.root}
                      onClick={() => setSpec({ kind, source: item.root })}
                    >
                      {item.name}
                    </button>
                  ))}
                </div>
              </section>
            )}
          </div>
        </div>
        <div className="min-w-0 space-y-3">
          <div className="flex min-h-8 flex-wrap items-center gap-2">
            {(['detail', 'screen'] as const).map((item) => (
              <button key={item} className={`btn h-8 ${view === item ? 'border-accent-border bg-accent-soft text-accent-text' : ''}`} aria-pressed={view === item} onClick={() => setView(item)}>
                {item === 'detail' ? t('De perto') : t('Na tela')}
              </button>
            ))}
            {(spec?.source || spec?.zip) && (
              <label className="ml-auto flex items-center gap-2 text-[12.5px] text-text">
                <input type="checkbox" checked={recolor} onChange={(event) => setRecolor(event.currentTarget.checked)} data-testid="components-recolor" />
                {t('Usar as cores desta UI')}
              </label>
            )}
          </div>
          <div className="grid aspect-video place-items-center overflow-hidden rounded-lg border border-border bg-card text-muted" aria-busy={Boolean(key) && !ready && !failed}>
            {!chosen && <span>{t('Escolha um componente para ver como fica.')}</span>}
            {chosen && failed && <span className="px-6 text-center text-warning">{failed}</span>}
            {chosen && !failed && !ready && <span>{t('Carregando…')}</span>}
            {ready && !failed && <img src={ready[view] ?? ready.screen} alt="" className="max-h-full max-w-full" data-testid="components-preview" />}
          </div>
          <p className="text-[12px] leading-snug text-muted">
            {t('Só esta janela muda. A de antes, com o que você editou nela, fica guardada em Versões do projeto.')}
          </p>
        </div>
      </div>
    </Modal>
  )
}

export function openComponentsDialog(): Promise<ComponentSpec | null> {
  return new Promise((resolve) =>
    openDialog((close) => (
      <Components
        onDone={(spec) => {
          close()
          resolve(spec)
        }}
      />
    )),
  )
}
