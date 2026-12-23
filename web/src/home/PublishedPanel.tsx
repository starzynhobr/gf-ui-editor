// Coluna da direita da tela inicial: as UIs que a pessoa publicou no catálogo, com a capa, o estado
// do envio e o projeto deste PC. Sem o projeto (excluído, outro PC), dá para baixar de volta.
import { useEffect, useState } from 'react'
import { openProject } from '../actions'
import { installPackage } from '../catalog/actions'
import { catalogApi, catalogImage, isError, type PackageSummary, type PublishedItem } from '../catalog/catalogApi'
import { ImageZoom, type ZoomState } from '../catalog/ImageZoom'
import { openCatalog, showDetail, useCatalog } from '../catalog'
import { useT } from '../i18n'
import { useShell } from '../store'
import { message } from '../ui/dialogs'
import { Icon } from '../ui/Icon'
import { openMenuAt, type MenuItem } from '../ui/Menu'

const SHORT = 5

export default function PublishedPanel() {
  const t = useT()
  const visible = useCatalog((state) => state.visible)
  const catalogOpen = useCatalog((state) => state.open)
  const loggedOut = useCatalog((state) => state.state?.logged_in === false)
  const revision = useShell((state) => state.revision)
  const items = useCatalog((state) => state.published)
  const [all, setAll] = useState(false)
  const [zoom, setZoom] = useState<ZoomState | null>(null)
  const filesBase = useCatalog((state) => state.state?.files_base)
  const [signedOut, setSignedOut] = useState(false)

  useEffect(() => {
    if (!visible || catalogOpen) return // ao fechar o catálogo relê: pode ter saído um envio
    let alive = true
    void (async () => {
      try {
        if (!useCatalog.getState().state) {
          const state = await catalogApi.state()
          if (!useCatalog.getState().state) useCatalog.setState({ state })
        }
        const show = (result: Awaited<ReturnType<typeof catalogApi.published>>) => {
          if (!isError(result)) {
            useCatalog.setState({ published: result.items })
            setSignedOut(!result.logged_in)
          } else if (result.error === 'unauthorized' || result.error === 'login_required') {
            useCatalog.setState({ published: [] }) // a sessão venceu: o servidor não aceita mais o login guardado
            setSignedOut(true)
          } // sem internet: fica o que já estava
        }
        const saved = await catalogApi.published() // do PC, sem rede
        if (!alive) return
        show(saved)
        if (isError(saved) || !saved.stale) return
        const fresh = await catalogApi.published(true)
        if (alive) show(fresh)
      } catch {
        // o painel é só um atalho
      }
    })()
    return () => {
      alive = false
    }
  }, [visible, catalogOpen, loggedOut, revision])

  if (visible && signedOut)
    return (
      <section className="card px-3.5 py-3" data-testid="home-published-login">
        <div className="section-label mb-2">{t('SUAS UIS PUBLICADAS')}</div>
        <p className="mb-2 text-[12.5px] text-muted">{t('Entre no catálogo para ver aqui as UIs que você publicou.')}</p>
        <button className="link text-[12.5px]" onClick={() => openCatalog('submit')}>
          {t('Entrar com o Discord')}
        </button>
      </section>
    )
  if (!visible || !items.length) return null

  const showInCatalog = (item: PublishedItem) => {
    openCatalog('explore')
    showDetail(item.id)
  }
  const bringBack = (item: PublishedItem) =>
    void installPackage({ ...item, type: item.type ?? 'ui', language: item.language ?? null } as unknown as PackageSummary, 'edit')
  const newVersion = async (root: string) => {
    await openProject(root)
    openCatalog('submit')
  }

  const menu = (element: HTMLElement, item: PublishedItem) => {
    const hasProject = item.type == null || item.type === 'ui' || item.type === 'partial'
    const entries: MenuItem[] = [
      ...item.projects.map((project) => ({
        label: t('Abrir projeto {name}', { name: project.title }), icon: 'folder-open', onClick: () => void openProject(project.root),
      })),
      ...(item.projects.length
        ? [{ label: t('Enviar nova versão…'), icon: 'send', onClick: () => void newVersion(item.projects[0].root) }]
        : []),
      ...(item.version && hasProject
        ? [{ label: item.projects.length ? t('Baixar outra cópia para editar…') : t('Baixar de volta para editar…'), icon: 'file-import', onClick: () => bringBack(item) }]
        : []),
      ...(item.version ? [{ label: t('Ver no catálogo'), icon: 'package', onClick: () => showInCatalog(item) }] : []),
      ...(item.submission.status === 'rejected'
        ? [{ label: t('Ver o motivo da recusa'), icon: 'alert', onClick: () => void message('info', item.name, item.submission.reason || t('Sem motivo informado.')) }]
        : []),
    ]
    openMenuAt(element, entries, true)
  }

  const note = (item: PublishedItem): [string, string] => {
    const { status, version } = item.submission
    if (status === 'queued') return [t('{version} em análise', { version: version ?? '' }), 'text-warning']
    if (status === 'rejected') return [t('{version} recusada', { version: version ?? '' }), 'text-danger']
    if (item.projects.length) return [item.projects[0].title, 'text-muted']
    return [t('Sem projeto'), 'text-muted']
  }

  const shown = all ? items : items.slice(0, SHORT)
  const covers = shown.filter((item) => catalogImage(item.cover_url, filesBase))
  return (
    <section className="card px-3.5 py-3" data-testid="home-published">
      <div className="section-label mb-2">{t('SUAS UIS PUBLICADAS · {count}', { count: items.length })}</div>
      <div className="-mx-1.5 space-y-0.5">
        {shown.map((item) => {
          const project = item.projects[0]
          const [text, tone] = note(item)
          return (
            <div
              key={item.id}
              role="button"
              tabIndex={0}
              data-testid="published-row"
              title={project ? t('Abrir o projeto {name}', { name: project.title }) : t('Ver no catálogo')}
              className="group flex items-center gap-1.5 rounded-md px-1.5 py-1.5 hover:bg-hover"
              onClick={() => (project ? void openProject(project.root) : item.version ? showInCatalog(item) : undefined)}
              onKeyDown={(event) => event.key === 'Enter' && event.target === event.currentTarget && event.currentTarget.click()}
            >
              <button
                className="mr-1 block h-[41px] w-[68px] shrink-0 cursor-zoom-in overflow-hidden rounded border border-border hover:border-accent focus-visible:border-accent disabled:cursor-default"
                title={t('Ver maior')}
                aria-label={`${t('Ver maior')}: ${item.name}`}
                data-testid="published-cover"
                disabled={!covers.includes(item)}
                onClick={(event) => {
                  event.stopPropagation()
                  setZoom({
                    index: covers.indexOf(item),
                    images: covers.map((other) => ({ src: catalogImage(other.cover_url, filesBase), alt: other.name })),
                  })
                }}
              >
                {item.thumb ? (
                  <img src={item.thumb} alt="" className="block h-full w-full object-cover" draggable={false} />
                ) : (
                  <span className="flex h-full w-full items-center justify-center bg-input text-disabled"><Icon name="image" size={18} /></span>
                )}
              </button>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[12.5px] font-medium text-bright">{item.name}</span>
                <span className={`block truncate text-[11.5px] ${tone}`}>{text}</span>
                {item.version && (
                  <span className="flex items-center gap-1 font-mono text-[11px] text-muted">
                    {item.version} · <Icon name="arrow-down" size={10} />
                    {item.downloads.toLocaleString()}
                  </span>
                )}
              </span>
              {!project && item.version && (item.type == null || item.type === 'ui' || item.type === 'partial') && (
                <button
                  className="icon-button h-6 w-6 text-accent-text"
                  title={t('Baixar de volta para editar…')}
                  aria-label={t('Baixar de volta para editar…')}
                  data-testid="published-download"
                  onClick={(event) => {
                    event.stopPropagation()
                    bringBack(item)
                  }}
                >
                  <Icon name="arrow-down" size={16} />
                </button>
              )}
              <button
                className="icon-button h-6 w-6 opacity-60 group-hover:opacity-100"
                title={t('Mais ações')}
                aria-label={t('Mais ações')}
                onClick={(event) => {
                  event.stopPropagation()
                  menu(event.currentTarget, item)
                }}
              >
                <Icon name="dots" size={16} />
              </button>
            </div>
          )
        })}
      </div>
      {items.length > SHORT && (
        <button className="link mt-2 text-[12.5px]" data-testid="published-all" onClick={() => setAll(!all)}>
          {all ? t('Mostrar menos') : t('Mostrar todas ({count})', { count: items.length })}
        </button>
      )}
      {zoom && <ImageZoom zoom={zoom} onClose={() => setZoom(null)} />}
    </section>
  )
}
