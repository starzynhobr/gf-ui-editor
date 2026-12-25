// Catálogo de UIs flutuante sobre o editor (como o visualizador de .dds): Explorar (tela B),
// detalhe de um pacote (tela C), Instalados e Enviar UI. Tudo que vem do servidor é texto puro;
// imagens só da base do catálogo; links externos só no navegador do sistema.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useT } from '../i18n'
import { Icon } from '../ui/Icon'
import { Select } from '../ui/Select'
import {
  catalogApi, catalogImage, isError, type Badge, type PackageDetail, type PackageSummary, type PackageType, type Rarity, type Sort, type TextSample, type Variant,
} from './catalogApi'
import { closeCatalog, requestCloseCatalog, showDetail, showTab, useCatalog, useSubmitDraft } from './index'
import type { ComponentKind } from '../project/toolsApi'
import { openProject } from '../actions'
import { useShell } from '../store'
import { badgeLabel, errorMessage, pieceLabel, rarityLabel, sortLabel, typeHelp, typeLabel } from './labels'
import { switchPlates, installPackage, updateInstalled, installVariant, usePiece as applyPiece, languageBlocked, languageName, variantFor } from './actions'
import InstalledTab from './InstalledTab'
import { IconChanges } from './IconGrid'
import { cachedExplore, exploreGeneration, keepExplore, type ExplorePage } from './exploreCache'
import { ImageZoom, ZoomButton, type ZoomState } from './ImageZoom'
import SubmitTab from './SubmitTab'
import { LayoutPicker } from './BottomVersion'
import type { InstalledRow, LayoutId } from './catalogApi'
import ModerationTab from './ModerationTab'
import './catalog.css'

const SORTS: Sort[] = ['recent', 'trending', 'downloads', 'likes']
const TYPE_PILLS: Array<'' | PackageType> = ['', 'ui', 'partial', 'component', 'texts', 'icons']
const PIECES: ComponentKind[] = ['plate', 'target', 'character']

function formatDate(iso: string | undefined): string {
  if (!iso) return ''
  try {
    return new Date(iso).toLocaleDateString()
  } catch {
    return ''
  }
}

/** Imagem do catálogo; qualquer URL fora da base vira um quadro vazio. */
export function CatalogImage({ url, alt, className = '' }: { url: string | null | undefined; alt: string; className?: string }) {
  const filesBase = useCatalog((state) => state.state?.files_base)
  const safe = catalogImage(url, filesBase)
  const [failed, setFailed] = useState(false)
  if (!safe || failed) return <div className={`gf-catalog-noimage ${className}`} aria-label={alt}><Icon name="image" size={28} /></div>
  return <img className={className} src={safe} alt={alt} referrerPolicy="no-referrer" draggable={false} onError={() => setFailed(true)} />
}

export function Badges({ badges, rarity }: { badges: Badge[]; rarity?: Rarity | null }) {
  const t = useT()
  return (
    <span className="gf-catalog-badges">
      {rarity && (
        <span className={`gf-catalog-badge gf-catalog-rarity-${rarity}`} title={t('Raridade dada pela STZ Labs')} data-testid="catalog-rarity">
          {rarityLabel(rarity)}
        </span>
      )}
      {badges.map((badge) => (
        <span key={badge} className={`gf-catalog-badge gf-catalog-badge-${badge}`} title={t('Selo do catálogo')}>
          {badge === 'official' ? <Icon name="sparkles" size={11} /> : <Icon name="check" size={11} />}
          {badgeLabel(badge)}
        </span>
      ))}
    </span>
  )
}

function Stat({ icon, value, title }: { icon: string; value: number; title: string }) {
  return (
    <span className="gf-catalog-stat" title={title}>
      <Icon name={icon} size={12} />
      {value.toLocaleString()}
    </span>
  )
}

function Card({ item, gameLanguage }: { item: PackageSummary; gameLanguage: string | null }) {
  const t = useT()
  const installed = item.installed?.[0]
  const dateLabel = formatDate(item.updated_at)
  return (
    <button className="gf-catalog-card" data-testid="catalog-card" onClick={() => showDetail(item.id)}>
      <CatalogImage url={item.cover_url} alt={item.name} className="gf-catalog-cover" />
      <div className="gf-catalog-card-body">
        <span className="gf-catalog-name">{item.name}</span>
        {(item.badges.length > 0 || item.rarity) && <Badges badges={item.badges} rarity={item.rarity} />}
        <div className="gf-catalog-meta">
          {item.author.name} ·{' '}
          <span className="gf-catalog-type" title={typeHelp(item.type)}>{item.component ? pieceLabel(item.component) : typeLabel(item.type)}</span>
          {item.language ? ` · ${languageName(item.language)}` : ''}
          {(item.variant_count ?? 1) > 1 && (
            <span className="gf-catalog-more-languages" data-testid="catalog-card-variants">
              {' · '}
              {t('+{count} idiomas', { count: (item.variant_count ?? 1) - 1 })}
            </span>
          )}
        </div>
        {item.summary && <p className="gf-catalog-summary">{item.summary}</p>}
        <div className="gf-catalog-card-foot">
          <Stat icon="arrow-down" value={item.stats.downloads} title={t('Downloads')} />
          <Stat icon="sparkles" value={item.stats.likes} title={t('Curtidas')} />
          {installed && <span className="chip">{t('Instalado {version}', { version: installed.version ?? '' })}</span>}
          {languageBlocked(item, gameLanguage) && <span className="chip chip-warning">{t('Outro idioma')}</span>}
          {dateLabel && <span className="gf-catalog-card-date">{dateLabel}</span>}
        </div>
      </div>
    </button>
  )
}

function Explore() {
  const t = useT()
  const gameLanguage = useCatalog((state) => state.state?.game_language ?? null)
  const ready = useCatalog((state) => state.state !== null)
  // Por padrão só o idioma do jogo (uma linha por família, já na variante certa); "Todos os
  // idiomas" tira o filtro e o servidor devolve o principal de cada família.
  const [allLanguages, setAllLanguages] = useState(false)
  const lang = allLanguages ? undefined : (gameLanguage ?? undefined)
  const [query, setQuery] = useState('')
  const [type, setType] = useState<'' | PackageType>('')
  const [piece, setPiece] = useState<'' | ComponentKind>('')
  const [sort, setSort] = useState<Sort>('recent')
  // Quando a lista inteira cabe na primeira página (next === null), filtragem e ordenação
  // acontecem em memória (0 ms, sem recarregar do servidor).
  const [fullList, setFullList] = useState<PackageSummary[] | null>(null)
  const [serverItems, setServerItems] = useState<PackageSummary[] | null>(null)
  const [next, setNext] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [remoteFallback, setRemoteFallback] = useState<PackageSummary[] | null>(null)
  const request = useRef(0)

  const showBase = (page: ExplorePage) => {
    setError(null)
    setFullList(page.next === null ? page.items : null)
    setServerItems(page.next === null ? null : page.items)
    setNext(page.next)
  }

  const loadBase = async () => {
    const id = ++request.current
    const cached = cachedExplore(lang)
    if (cached) {
      showBase(cached)
      setLoading(false)
      if (cached.fresh) return
    } else {
      setLoading(true)
    }
    const started = exploreGeneration()
    try {
      const result = await catalogApi.list({ lang, sort: 'recent', cursor: null })
      if (!isError(result)) keepExplore(lang, result, started)
      if (id !== request.current) return
      if (isError(result)) {
        if (cached) return // sem internet agora: fica a lista que já estava na tela
        setError(errorMessage(result))
        setFullList(null)
        setServerItems([])
        setNext(null)
        return
      }
      showBase(result)
    } catch (reason) {
      if (id === request.current && !cached) setError(String(reason))
    } finally {
      if (id === request.current) setLoading(false)
    }
  }

  const loadServer = async (cursor: string | null) => {
    const id = ++request.current
    setLoading(true)
    try {
      const result = await catalogApi.list({ q: query.trim() || undefined, type: type || undefined, component: piece || undefined, lang, sort, cursor })
      if (id !== request.current) return
      if (isError(result)) {
        setError(errorMessage(result))
        if (!cursor) setServerItems([])
        return
      }
      setError(null)
      setServerItems((current) => (cursor && current ? [...current, ...result.items] : result.items))
      setNext(result.next)
    } catch (reason) {
      if (id === request.current) setError(String(reason))
    } finally {
      if (id === request.current) setLoading(false)
    }
  }

  useEffect(() => {
    if (!ready) return // espera o idioma do jogo para a primeira busca
    setRemoteFallback(null)
    void loadBase()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang, ready])

  const localItems = useMemo(() => {
    if (fullList === null) return null
    const needle = query.trim().toLowerCase()
    const filtered = fullList.filter((item) => {
      if (type && item.type !== type) return false
      if (piece && item.component !== piece) return false
      if (!needle) return true
      return (
        item.name.toLowerCase().includes(needle)
        || item.author.name.toLowerCase().includes(needle)
        || item.summary.toLowerCase().includes(needle)
      )
    })
    return [...filtered].sort((a, b) => {
      if (sort === 'downloads') return b.stats.downloads - a.stats.downloads
      if (sort === 'likes') return b.stats.likes - a.stats.likes
      if (sort === 'trending') return b.stats.downloads_30d - a.stats.downloads_30d
      return (b.updated_at || '').localeCompare(a.updated_at || '')
    })
  }, [fullList, type, piece, query, sort])

  const typeCounts = useMemo(() => {
    if (fullList === null) return null
    const counts: Record<string, number> = { '': fullList.length, ui: 0, partial: 0, component: 0, texts: 0, icons: 0 }
    for (const item of fullList) counts[item.type] = (counts[item.type] ?? 0) + 1
    return counts
  }, [fullList])

  // Se o catálogo couber na memória mas a busca não achar nada localmente (ex.: nome de XML como BasicChar),
  // consulta o servidor depois de um pequeno debounce.
  useEffect(() => {
    if (!ready || fullList === null) return
    const q = query.trim()
    if (q.length < 2 || (localItems && localItems.length > 0)) {
      setRemoteFallback(null)
      return
    }
    const id = ++request.current
    const timer = window.setTimeout(() => {
      setLoading(true)
      void catalogApi.list({ q, type: type || undefined, component: piece || undefined, lang, sort, cursor: null }).then((result) => {
        if (id !== request.current) return
        setLoading(false)
        if (!isError(result)) setRemoteFallback(result.items)
      })
    }, 300)
    return () => window.clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, fullList, localItems?.length, query, type, piece, lang, sort])

  // Catálogo grande (> 1 página): filtra e ordena no servidor.
  const firstRun = useRef(true)
  useEffect(() => {
    // Ao abrir, quem busca é o loadBase: sem isto sairiam dois pedidos iguais.
    if (firstRun.current) {
      firstRun.current = false
      return
    }
    if (!ready || fullList !== null) return
    const timer = window.setTimeout(() => void loadServer(null), query ? 300 : 0)
    return () => window.clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, type, piece, sort])

  const items = fullList !== null ? (remoteFallback ?? localItems) : serverItems

  return (
    <div className="gf-catalog-explore">
      <div className="gf-catalog-filters">
        <label className="gf-catalog-search">
          <Icon name="search" size={15} />
          <input
            className="field"
            value={query}
            placeholder={t('Buscar por nome, autor ou janela (ex.: BasicChar)')}
            onChange={(event) => setQuery(event.currentTarget.value)}
            data-testid="catalog-search"
          />
        </label>
        <Select value={sort} onChange={(value) => setSort(value as Sort)} options={SORTS.map((value) => ({ value, label: sortLabel(value) }))} />
        {gameLanguage && (
          <label
            className="gf-catalog-check gf-catalog-all-languages"
            title={allLanguages
              ? t('Mostrando cada pacote no idioma principal dele.')
              : t('Mostrando os pacotes em {language} (o idioma do jogo), quando houver.', { language: languageName(gameLanguage) })}
          >
            <input
              type="checkbox"
              checked={allLanguages}
              onChange={(event) => setAllLanguages(event.currentTarget.checked)}
              data-testid="catalog-all-languages"
            />
            {t('Todos os idiomas')}
          </label>
        )}
      </div>
      <div className="gf-catalog-type-pills" role="group" data-testid="catalog-type-pills">
        {TYPE_PILLS.map((value) => {
          const active = type === value
          const count = typeCounts ? typeCounts[value] ?? 0 : null
          return (
            <button
              key={value || 'all'}
              type="button"
              className={`gf-catalog-pill ${active ? 'is-active' : ''}`}
              aria-pressed={active}
              title={value ? typeHelp(value) : undefined}
              onClick={() => {
                setType(value)
                setPiece('')
              }}
              data-testid={`catalog-pill-${value || 'all'}`}
            >
              <span>{value === 'component' ? t('Componentes') : value ? typeLabel(value) : t('Todos')}</span>
              {count !== null && <span className="gf-catalog-pill-count">{count}</span>}
            </button>
          )
        })}
      </div>
      {type && (
        <p className="gf-catalog-type-help" data-testid="catalog-type-help">
          <strong>{typeLabel(type)}:</strong> {typeHelp(type)}
        </p>
      )}
      {type === 'component' && (
        <div className="gf-catalog-type-pills" role="group" aria-label={t('Peça')} data-testid="catalog-piece-pills">
          {(['', ...PIECES] as const).map((value) => (
            <button
              key={value || 'all'}
              type="button"
              className={`gf-catalog-pill ${piece === value ? 'is-active' : ''}`}
              aria-pressed={piece === value}
              onClick={() => setPiece(value)}
              data-testid={`catalog-piece-${value || 'all'}`}
            >
              {value ? pieceLabel(value) : t('Todas')}
            </button>
          ))}
        </div>
      )}
      {error && <div className="hint-warning gf-catalog-error" role="alert">{error}</div>}
      {items && items.length === 0 && !error && !loading && <div className="gf-catalog-empty">{t('Nenhum pacote encontrado.')}</div>}
      <div className="gf-catalog-grid" data-testid="catalog-grid">
        {items?.map((item) => <Card key={item.id} item={item} gameLanguage={gameLanguage} />)}
      </div>
      {(next || loading) && (
        <div className="gf-catalog-more">
          <button className="btn" disabled={loading} onClick={() => void loadServer(next)}>
            {loading ? t('Carregando…') : t('Mostrar mais')}
          </button>
        </div>
      )}
    </div>
  )
}

function Detail({ id }: { id: string }) {
  const t = useT()
  const state = useCatalog((store) => store.state)
  const hasProject = useShell((store) => !!store.shell?.project)
  const [item, setItem] = useState<(PackageDetail & { installed: PackageSummary['installed'] }) | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [shot, setShot] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [zoom, setZoom] = useState<ZoomState | null>(null)
  const [reload, setReload] = useState(0)
  const [layout, setLayout] = useState<LayoutId | null>(null)

  useEffect(() => {
    let active = true
    void catalogApi.detail(id).then((result) => {
      if (!active) return
      if (isError(result)) setError(errorMessage(result))
      else setItem(result)
    })
    return () => {
      active = false
    }
  }, [id, reload])

  const gameLanguage = state?.game_language ?? null
  const blocked = item ? languageBlocked(item, gameLanguage) : false
  const rightVariant = item && blocked ? variantFor(item.variants, gameLanguage) : null
  const layouts = item?.layouts ?? []
  const openRoot = useShell((store) => store.shell?.project?.root)?.toLowerCase()
  const inPlace = item?.type === 'icons' || item?.type === 'texts' // sem projeto: instalar regrava no lugar
  // Uma UI é um projeto só: com HP e MP em cima ou embaixo, é a placa dele que muda. O aberto vem primeiro.
  const mine = [...(item?.installed ?? [])].sort((a, b) => Number(b.root.toLowerCase() === openRoot) - Number(a.root.toLowerCase() === openRoot))
  const chosenLayout = layout ?? (layouts.length > 1 ? mine[0]?.layout : null) ?? item?.layout ?? 'top'
  const target = layouts.find((option) => option.layout === chosenLayout)
  const version = target?.version ?? item?.version
  // O projeto que já veio desta disposição do pacote: instalar de novo só criaria uma cópia.
  const copies = layouts.length > 1 ? mine.filter((row) => row.layout === chosenLayout) : mine
  const current = (row: InstalledRow) => !!row.mine || row.version === version
  const copy = copies.find(current) ?? copies[0]
  const project = copy && !inPlace ? copy : null
  const toSwitch = !project && !inPlace && layouts.length > 1 ? (mine[0] ?? null) : null
  const installedNote = copy ?? mine[0]
  const run = async (mode: 'install' | 'edit') => {
    if (!item) return
    setBusy(true)
    try {
      // Ícones não viram projeto: o catálogo fica aberto e o detalhe mostra "instalado".
      if (await installPackage(target ? { ...item, id: target.id } : item, mode)) setReload((value) => value + 1)
    } finally {
      setBusy(false)
    }
  }

  const update = async () => {
    if (!project || !version) return
    setBusy(true)
    try {
      if (await updateInstalled(project.root, project.name ?? project.project ?? '', version)) setReload((value) => value + 1)
    } finally {
      setBusy(false)
    }
  }

  const runVariant = async (variantId: string) => {
    setBusy(true)
    try {
      await installVariant(variantId)
    } finally {
      setBusy(false)
    }
  }

  const like = async () => {
    if (!item) return
    const result = await catalogApi.like(item.id, !item.liked_by_me)
    if (isError(result)) setError(errorMessage(result))
    else setItem({ ...item, liked_by_me: result.liked_by_me, stats: { ...item.stats, likes: result.likes } })
  }

  return (
    <div className="gf-catalog-detail" data-testid="catalog-detail">
      <button className="btn btn-ghost gf-catalog-back" onClick={() => showDetail(null)}>
        <Icon name="chevron-right" size={14} className="rotate-180" />
        {t('Voltar')}
      </button>
      {error && <div className="hint-warning gf-catalog-error" role="alert">{error}</div>}
      {item && (
        <div className="gf-catalog-detail-layout">
          <div className="gf-catalog-detail-media">
            <ZoomButton
              label={item.name}
              className="gf-catalog-detail-zoom"
              testId="catalog-detail-zoom"
              onOpen={() => {
                const urls = [item.cover_url, ...item.screenshots]
                setZoom({
                  images: urls.map((url, index) => ({
                    src: catalogImage(url, state?.files_base),
                    alt: index ? t('Captura {number}', { number: index }) : t('Capa'),
                  })),
                  index: Math.max(0, urls.indexOf(shot ?? item.cover_url)),
                })
              }}
            >
              <CatalogImage url={shot ?? item.cover_url} alt={item.name} className="gf-catalog-detail-cover" />
            </ZoomButton>
            {zoom && <ImageZoom zoom={zoom} onClose={() => setZoom(null)} />}
            {item.screenshots.length > 0 && (
              <div className="gf-catalog-shots">
                {[item.cover_url, ...item.screenshots].map((url, index) => (
                  <button key={`${url}-${index}`} className="gf-catalog-shot" aria-pressed={(shot ?? item.cover_url) === url} onClick={() => setShot(url)}>
                    <CatalogImage url={url} alt={index ? t('Captura {number}', { number: index }) : t('Capa')} />
                  </button>
                ))}
              </div>
            )}
            {/* Descrição de terceiros: texto puro, quebras de linha preservadas pelo CSS. */}
            {(item.description || item.summary) && <div className="gf-catalog-description selectable">{item.description || item.summary}</div>}
            {item.type === 'texts' && <TextChanges files={item.files.texts} samples={item.text_samples ?? []} />}
            {item.type === 'icons' && (
              <IconChanges id={item.id} names={item.files.icons ?? []} count={item.changes.icons ?? item.files.icons?.length ?? 0} />
            )}
          </div>
          <aside className="gf-catalog-detail-side">
            <div>
              <h2 className="gf-catalog-detail-title">{item.name}</h2>
              <div className="gf-catalog-meta">
                {t('por {author}', { author: item.author.name })} · {t('versão {version}', { version: item.version })}
              </div>
              {(item.created_at || item.updated_at) && (
                <div className="gf-catalog-meta" data-testid="catalog-detail-dates">
                  {item.created_at && formatDate(item.created_at) !== formatDate(item.updated_at)
                    ? `${t('Publicado em {date}', { date: formatDate(item.created_at) })} · ${t('Atualizado em {date}', { date: formatDate(item.updated_at) })}`
                    : t('Atualizado em {date}', { date: formatDate(item.updated_at || item.created_at) })}
                </div>
              )}
              <Badges badges={item.badges} rarity={item.rarity} />
            </div>
            {item.variants && item.variants.length > 1 && (
              <VariantPicker current={item.id} variants={item.variants} gameLanguage={gameLanguage} />
            )}
            <div className="gf-catalog-facts">
              <span className="gf-catalog-type" title={typeHelp(item.type)}>{typeLabel(item.type)}</span>
              {item.component && <span>{pieceLabel(item.component)}</span>}
              {item.language && <span>{languageName(item.language)}</span>}
              {item.type === 'icons' ? (
                <span>{t('{count} ícones de skill', { count: item.changes.icons ?? item.files.icons?.length ?? 0 })}</span>
              ) : (
                <>
                  <span>{t('{count} XML', { count: item.changes.xml })}</span>
                  <span>{t('{count} texturas', { count: item.changes.dds })}</span>
                </>
              )}
              {item.changes.texts > 0 && <span>{t('{count} textos', { count: item.changes.texts })}</span>}
              <span>{t('{count} downloads', { count: item.stats.downloads })}</span>
            </div>
            {blocked && (
              <div className="hint-warning gf-catalog-language-note" data-testid="catalog-language-note">
                {rightVariant
                  ? t('Este kit é em {kit} e o launcher está em {game}. Instale a versão em {game}.', {
                      kit: languageName(item.language),
                      game: languageName(gameLanguage),
                    })
                  : t('Este kit é em {kit} e o launcher está em {game}, e ainda não há versão em {game}. Troque o idioma no launcher para instalar.', {
                      kit: languageName(item.language),
                      game: languageName(gameLanguage),
                    })}
                {rightVariant && (
                  <button
                    className="btn btn-primary"
                    disabled={busy || !state?.has_game}
                    onClick={() => void runVariant(rightVariant.id)}
                    data-testid="catalog-install-variant"
                  >
                    <Icon name="arrow-down" size={14} />
                    {t('Instalar a versão em {language}', { language: languageName(gameLanguage) })}
                  </button>
                )}
              </div>
            )}
            {installedNote && (
              <div className="gf-catalog-installed-note">
                {installedNote.type === 'icons'
                  ? t('Instalado {version} por cima da UI (pasta UI/skillicon).', { version: installedNote.version ?? '' })
                  : installedNote.root.startsWith('texts:')
                    ? t('Instalado {version} direto no jogo (data/Translate).', { version: installedNote.version ?? '' })
                    : installedNote.mine
                      ? t('Este é o seu projeto "{project}".', { project: installedNote.project ?? '' })
                    : t('Instalado {version} no projeto "{project}".', {
                      version: installedNote.version ?? '',
                      project: installedNote.project ?? '',
                    })}
              </div>
            )}
            {layouts.length > 1 && <LayoutPicker layouts={layouts} value={chosenLayout} onChange={setLayout} />}
            <div className="gf-catalog-actions">
              {toSwitch && (
                <button
                  className="btn btn-primary gf-catalog-wide"
                  disabled={busy}
                  onClick={() => void switchPlates(toSwitch.root, chosenLayout, target?.id)}
                  data-testid="catalog-switch-layout"
                >
                  {chosenLayout === 'bottom' ? t('Trocar para HP e MP embaixo') : t('Trocar para HP e MP em cima')}
                </button>
              )}
              {project && !current(project) && (
                <button className="btn btn-primary" disabled={busy} title={t('Atualizar para {version}', { version: version ?? '' })} onClick={() => void update()} data-testid="catalog-detail-update">
                  <Icon name="arrow-down" size={14} />
                  {t('Atualizar')}
                </button>
              )}
              {project && (
                <button
                  className={`btn ${current(project) ? 'btn-primary gf-catalog-wide' : ''}`}
                  disabled={busy}
                  onClick={() => {
                    closeCatalog()
                    void openProject(project.root)
                  }}
                  data-testid="catalog-open-project"
                >
                  <Icon name="pencil" size={14} />
                  {t('Abrir projeto')}
                </button>
              )}
              {item.type !== 'component' && !project && !toSwitch && (
                <button className="btn btn-primary" disabled={busy || blocked || !state?.has_game} onClick={() => void run('install')} data-testid="catalog-install">
                  <Icon name="arrow-down" size={14} />
                  {copy ? t('Reinstalar') : t('Instalar')}
                </button>
              )}
              {!inPlace && item.type !== 'component' && !project && !toSwitch && (
                <button className="btn" disabled={busy || !state?.has_game} onClick={() => void run('edit')}>
                  <Icon name="pencil" size={14} />
                  {t('Abrir para editar')}
                </button>
              )}
              {!!item.pieces?.length && (
                <button
                  className={`btn gf-catalog-wide ${item.type === 'component' ? 'btn-primary' : ''}`}
                  disabled={busy || !hasProject}
                  title={hasProject ? undefined : t('Abra o projeto que vai receber a peça.')}
                  onClick={() => applyPiece(item, layouts.find((option) => option.layout === chosenLayout)?.id)}
                  data-testid="catalog-use-piece"
                >
                  <Icon name="puzzle" size={14} />
                  {item.type === 'component' ? t('Usar no meu projeto') : t('Usar só uma peça…')}
                </button>
              )}
              {state?.logged_in && (
                <button className="btn btn-ghost" aria-pressed={!!item.liked_by_me} onClick={() => void like()}>
                  <Icon name="sparkles" size={14} />
                  {item.liked_by_me ? t('Curtido') : t('Curtir')} · {item.stats.likes}
                </button>
              )}
              {state?.logged_in && <ReportButton id={item.id} />}
            </div>
            {state?.user?.role === 'moderator' && <ModeratorPackageBar id={item.id} name={item.name} rarity={item.rarity ?? null} onChanged={() => setReload((value) => value + 1)} />}
            {item.type === 'component' && !hasProject && <div className="hint-warning">{t('Abra o projeto que vai receber a peça.')}</div>}
            {!state?.has_game && item.type !== 'component' && <div className="hint-warning">{t('Escolha a pasta do jogo antes de instalar.')}</div>}
            <FileList title={t('Janelas (XML)')} names={item.files.xml} />
            <FileList title={t('Texturas')} names={item.files.dds} />
            {!!item.files.extras?.length && <FileList title={t('Imagens fora da UI')} names={item.files.extras.map((name) => name.slice(7))} />}
            {item.type !== 'texts' && (
              <FileList title={t('Textos')} names={Object.entries(item.files.texts).map(([name, count]) => `${name} · ${count}`)} />
            )}
            {item.based_on && <div className="gf-catalog-meta">{t('Baseada em {name}', { name: item.based_on.name })}</div>}
            <div className="gf-catalog-meta">{item.allows_derivatives ? t('Permite derivados') : t('Não permite derivados')}</div>
          </aside>
        </div>
      )}
    </div>
  )
}

/** Idiomas da família (pt · en · es · fr): o atual destacado, o do jogo marcado; trocar abre aquela variante. */
function VariantPicker({ current, variants, gameLanguage }: { current: string; variants: Variant[]; gameLanguage: string | null }) {
  const t = useT()
  return (
    <div className="gf-catalog-variants" role="group" aria-label={t('Idiomas deste pacote')} data-testid="catalog-variants">
      {variants.map((variant) => {
        const active = variant.id === current
        const game = !!gameLanguage && variant.language === gameLanguage
        return (
          <button
            key={variant.id}
            className={`gf-catalog-variant ${active ? 'is-active' : ''}`}
            aria-pressed={active}
            title={game ? t('{language} (idioma do jogo)', { language: languageName(variant.language) }) : languageName(variant.language)}
            onClick={() => !active && showDetail(variant.id)}
            data-testid="catalog-variant"
            data-language={variant.language ?? ''}
          >
            {variant.language ?? '—'}
            {game && <span className="gf-catalog-variant-game" aria-label={t('idioma do jogo')} />}
          </button>
        )
      })}
    </div>
  )
}

/** "O que muda" num kit de textos: registros por arquivo e os exemplos antes → depois. */
function TextChanges({ files, samples }: { files: Record<string, number>; samples: TextSample[] }) {
  const t = useT()
  const entries = Object.entries(files)
  if (!entries.length && !samples.length) return null
  return (
    <section className="gf-catalog-text-changes" data-testid="catalog-text-changes">
      <h3 className="section-label">{t('O que muda')}</h3>
      {entries.length > 0 && (
        <div className="gf-catalog-facts">
          {entries.map(([name, count]) => (
            <span key={name}>{t('{file} · {count} textos', { file: name, count })}</span>
          ))}
        </div>
      )}
      {samples.length > 0 && <SampleList samples={samples} />}
    </section>
  )
}

/** Exemplos "antes → depois" (texto puro de terceiros). */
export function SampleList({ samples }: { samples: TextSample[] }) {
  const t = useT()
  return (
    <ul className="gf-catalog-samples selectable">
      {samples.map((sample) => (
        <li key={`${sample.file}#${sample.id}`}>
          <div className="gf-catalog-sample-where">{sample.file} #{sample.id}</div>
          {sample.before && (
            <div className="gf-catalog-sample-before">
              <span className="gf-catalog-sample-tag">{t('Antes')}</span>
              {sample.before}
            </div>
          )}
          <div className="gf-catalog-sample-after">
            <span className="gf-catalog-sample-tag">{t('Depois')}</span>
            {sample.after}
          </div>
        </li>
      ))}
    </ul>
  )
}

function ReportButton({ id }: { id: string }) {
  const t = useT()
  const [sent, setSent] = useState(false)
  const report = async () => {
    const { ask, prompt, message } = await import('../ui/dialogs')
    const { choice } = await ask({
      tone: 'warning',
      title: t('Denunciar pacote'),
      text: t('Qual é o problema?'),
      choices: [
        { id: 'cancel', label: t('Cancelar') },
        { id: 'scam', label: t('Golpe') },
        { id: 'mine', label: t('É meu') },
        { id: 'inappropriate', label: t('Impróprio'), kind: 'primary' },
      ],
    })
    if (!choice || choice === 'cancel') return
    const text = await prompt(t('Denunciar pacote'), t('Conte o que aconteceu (opcional)'))
    if (text === null) return
    const result = await catalogApi.report(id, choice, text)
    if (isError(result)) await message('error', t('Denunciar pacote'), errorMessage(result))
    else setSent(true)
  }
  return (
    <button className="btn btn-ghost" disabled={sent} onClick={() => void report()}>
      <Icon name="alert" size={14} />
      {sent ? t('Denúncia enviada') : t('Denunciar')}
    </button>
  )
}

const RARITIES: (Rarity | null)[] = [null, 'rare', 'epic', 'legendary']

function ModeratorPackageBar({ id, name, rarity, onChanged }: { id: string; name: string; rarity: Rarity | null; onChanged: () => void }) {
  const t = useT()
  const [busy, setBusy] = useState(false)
  const changeRarity = async (value: Rarity | null) => {
    setBusy(true)
    try {
      const res = await catalogApi.modRarity(id, value)
      if (isError(res)) {
        const { message } = await import('../ui/dialogs')
        await message('error', t('Moderação'), errorMessage(res))
        return
      }
      onChanged()
    } finally {
      setBusy(false)
    }
  }
  const act = async (action: 'hide' | 'unhide' | 'remove') => {
    const { confirm, message } = await import('../ui/dialogs')
    if (action === 'remove') {
      const ok = await confirm(
        t('Remover do catálogo?'),
        t('"{name}" e seus arquivos serão apagados do servidor. Quem já instalou mantém a cópia local.', { name }),
        { yes: t('Remover'), no: t('Cancelar') },
      )
      if (!ok) return
    }
    setBusy(true)
    try {
      const res = await catalogApi.modPackageStatus(id, action)
      if (isError(res)) {
        await message('error', t('Moderação'), errorMessage(res))
        return
      }
      if (action === 'remove' || action === 'hide') showDetail(null)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="gf-mod-detail-bar" data-testid="catalog-mod-bar">
      <span className="gf-catalog-field-label">{t('Moderação')}</span>
      <div className="gf-mod-detail-actions" role="group" aria-label={t('Raridade')}>
        {RARITIES.map((value) => (
          <button
            key={value ?? 'none'}
            className={`btn ${value === rarity ? 'btn-primary' : 'btn-ghost'}`}
            aria-pressed={value === rarity}
            disabled={busy}
            onClick={() => void changeRarity(value)}
            data-testid={`mod-rarity-${value ?? 'none'}`}
          >
            {value ? rarityLabel(value) : t('Sem raridade')}
          </button>
        ))}
      </div>
      <div className="gf-mod-detail-actions">
        <button className="btn btn-ghost" disabled={busy} onClick={() => void act('hide')}>{t('Ocultar')}</button>
        <button className="btn btn-ghost" disabled={busy} onClick={() => void act('unhide')}>{t('Reexibir')}</button>
        <button className="btn btn-ghost" disabled={busy} onClick={() => void act('remove')}>{t('Remover do catálogo')}</button>
      </div>
    </div>
  )
}

function FileList({ title, names }: { title: string; names: string[] }) {
  if (!names.length) return null
  return (
    <details className="gf-catalog-files">
      <summary>
        {title} ({names.length})
      </summary>
      <ul>{names.slice(0, 200).map((name) => <li key={name}>{name}</li>)}</ul>
    </details>
  )
}

function Tab({ active, onClick, children, testid }: { active: boolean; onClick: () => void; children: ReactNode; testid: string }) {
  return (
    <button className={`gf-catalog-tab ${active ? 'is-active' : ''}`} aria-pressed={active} onClick={onClick} data-testid={testid}>
      {children}
    </button>
  )
}

function CatalogDialog() {
  const t = useT()
  const tab = useCatalog((state) => state.tab)
  const detail = useCatalog((state) => state.detail)
  const catalogState = useCatalog((state) => state.state)
  const isModerator = catalogState?.user?.role === 'moderator'
  const [modPending, setModPending] = useState(0)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    void catalogApi.state().then(async (nextState) => {
      useCatalog.setState({ state: nextState })
      if (nextState.logged_in && !nextState.user) {
        const me = await catalogApi.me()
        if (!isError(me)) {
          useCatalog.setState((prev) => (prev.state ? { state: { ...prev.state, user: me.user } } : prev))
        }
      }
    })
    box.current?.focus()
  }, [])

  useEffect(() => {
    if (!isModerator) {
      setModPending(0)
      return
    }
    let active = true
    void Promise.all([catalogApi.modQueue(), catalogApi.modReports()]).then(([qRes, rRes]) => {
      if (!active) return
      const qCount = isError(qRes) ? 0 : qRes.items.length
      const rCount = isError(rRes) ? 0 : rRes.items.length
      setModPending(qCount + rCount)
    })
    return () => {
      active = false
    }
  }, [isModerator])

  useEffect(() => {
    // Esc: volta do detalhe, senão fecha. Diálogos da casca (z-50) abertos por cima pegam o Esc antes.
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || document.querySelectorAll('[role="dialog"][aria-modal="true"]').length > 1) return
      event.preventDefault()
      if (useCatalog.getState().detail) showDetail(null)
      else void requestCloseCatalog()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Div fixa (não <dialog> modal): as perguntas da casca (confirmar, avisos, progresso) ficam por cima.
  return (
    // Clicar fora fecha, menos com um envio preenchido (aí só pelo X/Esc, que perguntam antes).
    <div
      className="gf-catalog-overlay"
      onMouseDown={(event) => event.target === event.currentTarget && !useSubmitDraft.getState().dirty && closeCatalog()}
    >
    <div
      ref={box}
      tabIndex={-1}
      role="dialog"
      aria-modal="true"
      className="gf-catalog-dialog"
      aria-labelledby="gf-catalog-title"
      data-testid="catalog"
    >
      <header className="gf-catalog-header">
        <div className="gf-catalog-brand">
          <Icon name="package" size={18} />
          <h1 id="gf-catalog-title">{t('Catálogo de UIs')}</h1>
        </div>
        <nav className="gf-catalog-tabs">
          <Tab active={tab === 'explore'} onClick={() => showTab('explore')} testid="catalog-tab-explore">{t('Explorar')}</Tab>
          <Tab active={tab === 'installed'} onClick={() => showTab('installed')} testid="catalog-tab-installed">{t('Instalados')}</Tab>
          {isModerator && (
            <Tab active={tab === 'moderation'} onClick={() => showTab('moderation')} testid="catalog-tab-moderation">
              {t('Moderação')}
              {modPending > 0 && <span className="chip gf-mod-count">{modPending}</span>}
            </Tab>
          )}
        </nav>
        <div className="flex-1" />
        <button
          className={tab === 'submit' ? 'gf-catalog-tab is-active flex items-center gap-1.5' : 'btn'}
          aria-pressed={tab === 'submit'}
          onClick={() => showTab('submit')}
          data-testid="catalog-tab-submit"
        >
          <Icon name="send" size={14} />
          {t('Enviar UI')}
        </button>
        <button className="icon-button h-8 w-8" title={t('Fechar')} aria-label={t('Fechar')} onClick={() => void requestCloseCatalog()}>
          <Icon name="x" size={16} />
        </button>
      </header>
      <div className="gf-catalog-body">
        {tab === 'explore' && (detail ? <Detail key={detail} id={detail} /> : <Explore />)}
        {tab === 'installed' && <InstalledTab />}
        {tab === 'submit' && <SubmitTab />}
        {tab === 'moderation' && isModerator && (
          <ModerationTab onCountsChange={({ queue, reports }) => setModPending(queue + reports)} />
        )}
      </div>
    </div>
    </div>
  )
}

export default function CatalogHost() {
  const open = useCatalog((state) => state.open)
  if (!open) return null
  return createPortal(<CatalogDialog />, document.body)
}
