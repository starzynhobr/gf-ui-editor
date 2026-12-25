// Importar componentes: modelos prontos ou a peça de outro projeto, já com as cores da UI aberta.
import { useEffect, useRef, useState } from 'react'
import { api, errorText } from '../api'
import { t, useT } from '../i18n'
import { HudModelGrid } from '../themes/HudModels'
import '../themes/themes.css'
import { Modal, openDialog } from '../ui/dialogs'
import { useCatalog } from '../catalog'
import { isError } from '../catalog/catalogApi'
import { errorMessage, typeLabel } from '../catalog/labels'
import { toolsApi, type CatalogPiece, type ComponentKind, type ComponentList, type ComponentPreview, type ComponentSpec } from './toolsApi'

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

/** Pacote do catálogo já escolhido ao abrir ("Usar no meu projeto"). */
export interface StartPiece {
  id: string
  name: string
  type: string
  author: string
  kinds: ComponentKind[]
}

function Components({ start, onDone }: { start?: StartPiece; onDone: (spec: ComponentSpec | null) => void }) {
  useT()
  const [kind, setKind] = useState<ComponentKind>(start?.kinds[0] ?? 'plate')
  const [lists, setLists] = useState<Partial<Record<ComponentKind, ComponentList>>>({})
  const [spec, setSpec] = useState<ComponentSpec | null>(start ? { kind: start.kinds[0], package: start.id } : null)
  const [recolor, setRecolor] = useState(true)
  const [view, setView] = useState<'detail' | 'screen'>('detail')
  const [preview, setPreview] = useState<{ key: string; images: ComponentPreview } | null>(null)
  const [error, setError] = useState<{ key: string; text: string } | null>(null)
  const [zip, setZip] = useState<{ path: string; name: string } | null>(null)
  const [shelf, setShelf] = useState<Partial<Record<ComponentKind, CatalogPiece[] | string>>>({})
  const catalogOn = useCatalog((state) => state.visible)
  const request = useRef(0)
  const list = lists[kind]
  const chosen: ComponentSpec | null = spec && (spec.source || spec.zip || spec.package) ? { ...spec, recolor } : spec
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

  const pieces = shelf[kind]
  useEffect(() => {
    if (!catalogOn || pieces !== undefined) return
    let active = true
    toolsApi.componentsCatalog(kind).then(
      (result) => active && setShelf((current) => ({ ...current, [kind]: isError(result) ? errorMessage(result) : result.items })),
      (reason) => active && setShelf((current) => ({ ...current, [kind]: errorText(reason) })),
    )
    return () => {
      active = false
    }
  }, [kind, pieces, catalogOn])
  // O que a pessoa abriu no catálogo aparece mesmo que a lista ainda não tenha chegado.
  const fetched = Array.isArray(pieces) ? pieces : []
  const catalogItems = start && start.kinds.includes(kind) && !fetched.some((item) => item.id === start.id)
    ? [{ id: start.id, name: start.name, type: start.type, author: start.author, cover_url: null }, ...fetched]
    : fetched

  useEffect(() => {
    if (!key) return
    const id = ++request.current
    toolsApi.componentsPreview(JSON.parse(key) as ComponentSpec).then(
      (images) => {
        if (id !== request.current) return
        if (isError(images)) setError({ key, text: errorMessage(images) })
        else setPreview({ key, images })
      },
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
                  setSpec(start?.kinds.includes(item) ? { kind: item, package: start.id } : null)
                }}
                data-testid={`components-${item}`}
              >
                {kindLabel(item)}
              </button>
            ))}
          </div>
          <div className="gf-components-list min-h-0 flex-1 space-y-4 overflow-y-auto pr-1">
            {start && <CatalogShelf items={catalogItems} loading={catalogOn && pieces === undefined} error={typeof pieces === 'string' ? pieces : ''} value={spec?.package} onSelect={(id) => setSpec({ kind, package: id })} />}
            {!list && <p className="text-muted">{t('Carregando…')}</p>}
            {list?.saved && (
              <section data-testid="components-saved">
                <div className="font-semibold text-text">{t('Deste projeto')}</div>
                <p className="mb-2 text-[12px] leading-snug text-muted">{t('O projeto guarda as duas placas, com o que você editou em cada uma.')}</p>
                <button className="btn w-full" onClick={() => onDone({ kind: 'plate', saved: list.saved! })} data-testid="components-switch">
                  {list.saved === 'bottom' ? t('Trocar para HP e MP embaixo') : t('Trocar para HP e MP em cima')}
                </button>
              </section>
            )}
            {list?.models.map(({ place, items }) => (
              <HudModelGrid
                key={place}
                label={placeLabel(place)}
                items={items}
                value={spec?.place === place ? (spec.model ?? '') : ''}
                onSelect={(model) => setSpec({ kind, place, model })}
              />
            ))}
            {!start && catalogOn && <CatalogShelf items={catalogItems} loading={pieces === undefined} error={typeof pieces === 'string' ? pieces : ''} value={spec?.package} onSelect={(id) => setSpec({ kind, package: id })} />}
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
            {(spec?.source || spec?.zip || spec?.package) && (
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

function CatalogShelf({ items, loading, error, value, onSelect }: {
  items: CatalogPiece[]
  loading: boolean
  error: string
  value?: string
  onSelect: (id: string) => void
}) {
  useT()
  return (
    <section data-testid="components-catalog">
      <div className="font-semibold text-text">{t('Do catálogo')}</div>
      <p className="mb-2 text-[12px] leading-snug text-muted">{t('Componentes publicados e peças das UIs que o autor deixa usar.')}</p>
      {loading && !items.length && <p className="text-[12.5px] text-muted">{t('Carregando…')}</p>}
      {error && <p className="text-[12.5px] text-warning">{error}</p>}
      {!loading && !error && !items.length && <p className="text-[12.5px] text-muted">{t('Nada no catálogo para esta peça ainda.')}</p>}
      {items.length > 0 && (
        <div className="rounded-md border border-border bg-card">
          {items.map((item) => (
            <button
              key={item.id}
              className={`flex w-full items-center gap-2 border-b border-border/60 px-2 py-1.5 text-left text-[12.5px] last:border-b-0 ${
                value === item.id ? 'bg-selected font-semibold text-bright' : 'text-text hover:bg-hover'
              }`}
              aria-pressed={value === item.id}
              onClick={() => onSelect(item.id)}
              data-testid="components-catalog-item"
            >
              {item.cover_url && <img src={item.cover_url} alt="" referrerPolicy="no-referrer" draggable={false} className="h-9 w-15 shrink-0 rounded object-cover" />}
              <span className="min-w-0 flex-1">
                <span className="block truncate">{item.name}</span>
                <span className="block truncate text-[11.5px] font-normal text-muted">{item.author} · {typeLabel(item.type as 'component' | 'ui')}</span>
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  )
}

export function openComponentsDialog(start?: StartPiece): Promise<ComponentSpec | null> {
  return new Promise((resolve) =>
    openDialog((close) => (
      <Components
        start={start}
        onDone={(spec) => {
          close()
          resolve(spec)
        }}
      />
    )),
  )
}
