// Aba de Moderação do catálogo (visível apenas para role === 'moderator').
// Permite revisar a fila com galeria de DDS (Novo / Lado a lado sincronizado / Diferenças com
// destaque em vermelho de áreas fora de UVs usados), inspecionar ícones, XMLs e textos,
// aprovar com selos, recusar com motivo, gerenciar denúncias e banir autores.
import { useEffect, useMemo, useRef, useState, type PointerEvent, type WheelEvent } from 'react'
import { useT } from '../i18n'
import { on } from '../bridge'
import { withProgress } from '../actions'
import { Icon } from '../ui/Icon'
import { confirm, message, prompt } from '../ui/dialogs'
import {
  catalogApi, catalogImage, isError,
  type Badge, type IconPair, type ModDdsImages, type ModDdsSummary, type ModPrepareStatus, type ModQueueItem, type ModReportItem, type ModReviewOpen,
} from './catalogApi'
import { showDetail, showTab, useCatalog } from './index'
import { badgeLabel, errorMessage, reportCategoryLabel, typeLabel } from './labels'
import { languageName } from './actions'
import { ImageZoom, ZoomButton, type ZoomState } from './ImageZoom'

type SubTab = 'queue' | 'reports'
type DdsMode = 'new' | 'side' | 'diff'
type ReviewEntry =
  | { kind: 'cover'; key: string; url: string | null }
  | { kind: 'shot'; key: string; index: number; url: string | null }
  | { kind: 'dds'; key: string; dds: ModDdsSummary }
  | { kind: 'icons'; key: string }
  | { kind: 'xml'; key: string }
  | { kind: 'texts'; key: string }

const ICON_PAGE_SIZE = 48

function formatDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString()
  } catch {
    return iso
  }
}

function flagLabel(flag: string, t: ReturnType<typeof useT>): string {
  if (flag.startsWith('similar_to:')) {
    return t('Similar a {id}', { id: flag.slice('similar_to:'.length) })
  }
  return flag
}

function buildEntries(review: ModReviewOpen): ReviewEntry[] {
  const entries: ReviewEntry[] = []
  if (review.links.cover) entries.push({ kind: 'cover', key: 'cover', url: review.links.cover })
  review.links.screenshots.forEach((url, index) => {
    entries.push({ kind: 'shot', key: `shot-${index}`, index: index + 1, url })
  })
  for (const dds of review.review.dds) {
    entries.push({ kind: 'dds', key: `dds:${dds.name}`, dds })
  }
  if (review.review.icons.length > 0) entries.push({ kind: 'icons', key: 'icons' })
  if (review.review.xml.length > 0) entries.push({ kind: 'xml', key: 'xml' })
  if (review.review.texts.length > 0) entries.push({ kind: 'texts', key: 'texts' })
  return entries
}

function DdsViewport({
  data,
  mode,
  zoom,
  pan,
  onZoomChange,
  onPanChange,
}: {
  data: ModDdsImages
  mode: DdsMode
  zoom: number
  pan: { x: number; y: number }
  onZoomChange: (next: number) => void
  onPanChange: (next: { x: number; y: number }) => void
}) {
  const t = useT()
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(null)

  const handleWheel = (event: WheelEvent<HTMLDivElement>) => {
    event.preventDefault()
    const factor = event.deltaY < 0 ? 1.2 : 1 / 1.2
    const next = Math.min(8, Math.max(0.5, Number((zoom * factor).toFixed(2))))
    onZoomChange(next)
  }

  const handleDown = (event: PointerEvent<HTMLDivElement>) => {
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { x: event.clientX, y: event.clientY, px: pan.x, py: pan.y }
  }

  const handleMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return
    onPanChange({
      x: drag.current.px + (event.clientX - drag.current.x),
      y: drag.current.py + (event.clientY - drag.current.y),
    })
  }

  const handleUp = () => {
    drag.current = null
  }

  const imgStyle = {
    transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
    imageRendering: zoom >= 2 ? ('pixelated' as const) : ('auto' as const),
  }

  const renderPane = (src: string | null, label: string, testId: string) => (
    <div
      className="gf-mod-pane"
      onWheel={handleWheel}
      onPointerDown={handleDown}
      onPointerMove={handleMove}
      onPointerUp={handleUp}
      onPointerCancel={handleUp}
      data-testid={testId}
    >
      <span className="gf-mod-pane-label">{label}</span>
      {src ? (
        <img src={src} alt={label} draggable={false} style={imgStyle} />
      ) : (
        <span className="gf-mod-pane-empty">{t('Sem imagem disponível')}</span>
      )}
    </div>
  )

  if (mode === 'side') {
    return (
      <div className="gf-mod-panes">
        {renderPane(data.official, t('Oficial'), 'mod-pane-official')}
        {renderPane(data.new, t('Novo'), 'mod-pane-new')}
      </div>
    )
  }
  if (mode === 'diff') {
    return <div className="gf-mod-panes is-single">{renderPane(data.diff, t('Diferenças'), 'mod-pane-diff')}</div>
  }
  return <div className="gf-mod-panes is-single">{renderPane(data.new, t('Novo'), 'mod-pane-new')}</div>
}

function ModIconGallery({ names, skills }: { names: string[]; skills: Record<string, string> }) {
  const t = useT()
  const [page, setPage] = useState(0)
  const [pairs, setPairs] = useState<IconPair[]>([])
  const [loading, setLoading] = useState(false)
  const pages = Math.max(1, Math.ceil(names.length / ICON_PAGE_SIZE))
  const slice = useMemo(() => names.slice(page * ICON_PAGE_SIZE, (page + 1) * ICON_PAGE_SIZE), [names, page])

  useEffect(() => {
    let active = true
    setLoading(true)
    void catalogApi.modIconImages(slice).then((rows) => {
      if (!active) return
      setPairs(rows)
      setLoading(false)
    })
    return () => {
      active = false
    }
  }, [slice])

  return (
    <div className="gf-mod-icons">
      {pages > 1 && (
        <div className="gf-mod-pager">
          <button className="btn btn-ghost" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>←</button>
          <span>{page + 1} / {pages}</span>
          <button className="btn btn-ghost" disabled={page >= pages - 1} onClick={() => setPage((p) => p + 1)}>→</button>
        </div>
      )}
      {loading && <div className="gf-catalog-meta">{t('Carregando…')}</div>}
      <div className="gf-icon-grid">
        {pairs.map((pair) => (
          <div key={pair.name} className="gf-icon-pair">
            <div className="gf-icon-images">
              {pair.before ? <img className="gf-icon-img" src={pair.before} alt="" /> : <div className="gf-icon-img gf-icon-missing">—</div>}
              <span className="gf-icon-arrow">→</span>
              {pair.after ? <img className="gf-icon-img gf-icon-after" src={pair.after} alt="" /> : <div className="gf-icon-img gf-icon-missing">—</div>}
            </div>
            <div className="gf-icon-label" title={pair.skill ?? skills[pair.name] ?? pair.name}>{pair.skill ?? skills[pair.name] ?? pair.name}</div>
            <div className="gf-icon-file">{pair.name}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

function ReviewView({
  review,
  authorId,
  onBack,
  onResolved,
}: {
  review: ModReviewOpen
  authorId: string | null
  onBack: () => void
  onResolved: () => void
}) {
  const t = useT()
  const filesBase = useCatalog((state) => state.state?.files_base)
  const me = useCatalog((state) => state.state?.user)
  const entries = useMemo(() => buildEntries(review), [review])
  const [selectedKey, setSelectedKey] = useState<string>(() => entries[0]?.key ?? '')
  const [mode, setMode] = useState<DdsMode>('side')
  const [ddsCache, setDdsCache] = useState<Record<string, ModDdsImages>>({})
  const [ddsError, setDdsError] = useState<string | null>(null)
  const [ddsLoading, setDdsLoading] = useState(false)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [textQuery, setTextQuery] = useState('')
  const [imgZoom, setImgZoom] = useState<ZoomState | null>(null)
  const [badges, setBadges] = useState<Badge[]>(['approved'])
  const [busy, setBusy] = useState(false)

  const selectedIndex = Math.max(0, entries.findIndex((entry) => entry.key === selectedKey))
  const current = entries[selectedIndex] ?? null

  const selectIndex = (nextIndex: number) => {
    const clamped = Math.max(0, Math.min(entries.length - 1, nextIndex))
    const entry = entries[clamped]
    if (!entry) return
    setSelectedKey(entry.key)
    setPan({ x: 0, y: 0 })
    setZoom(1)
    setDdsError(null)
  }

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) return
      if (event.key === 'ArrowLeft') {
        event.preventDefault()
        selectIndex(selectedIndex - 1)
      } else if (event.key === 'ArrowRight') {
        event.preventDefault()
        selectIndex(selectedIndex + 1)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  useEffect(() => {
    if (!current || current.kind !== 'dds') return
    const name = current.dds.name
    if (ddsCache[name]) return
    let active = true
    setDdsLoading(true)
    setDdsError(null)
    void catalogApi.modDds(name).then((res) => {
      if (!active) return
      setDdsLoading(false)
      if (isError(res)) {
        setDdsError(errorMessage(res))
      } else {
        setDdsCache((prev) => ({ ...prev, [name]: res }))
      }
    })
    return () => {
      active = false
    }
  }, [current, ddsCache])

  const filteredTexts = useMemo(() => {
    const q = textQuery.trim().toLowerCase()
    if (!q) return review.review.texts
    return review.review.texts.filter(
      (row) => row.file.toLowerCase().includes(q) || row.id.includes(q) || row.before.toLowerCase().includes(q) || row.after.toLowerCase().includes(q),
    )
  }, [review.review.texts, textQuery])

  const toggleBadge = (badge: Badge) => {
    setBadges((prev) => (prev.includes(badge) ? prev.filter((item) => item !== badge) : [...prev, badge]))
  }

  const approve = async () => {
    setBusy(true)
    try {
      const chosen = badges.length ? badges : (['approved'] as Badge[])
      const res = await catalogApi.modApprove(review.id, chosen)
      if (isError(res)) {
        await message('error', t('Moderação'), errorMessage(res))
        return
      }
      onResolved()
    } finally {
      setBusy(false)
    }
  }

  const reject = async () => {
    const reason = await prompt(t('Recusar envio'), t('Motivo da recusa (visível para o autor)'))
    if (reason === null) return
    if (reason.trim().length < 3) {
      await message('warning', t('Recusar envio'), t('Escreva um motivo com pelo menos 3 caracteres.'))
      return
    }
    setBusy(true)
    try {
      const res = await catalogApi.modReject(review.id, reason.trim())
      if (isError(res)) {
        await message('error', t('Moderação'), errorMessage(res))
        return
      }
      onResolved()
    } finally {
      setBusy(false)
    }
  }

  const ban = async () => {
    if (!authorId) return
    const ok = await confirm(
      t('Banir autor?'),
      t('A conta de {name} será bloqueada de enviar, curtir e denunciar no catálogo.', { name: review.author.name ?? authorId }),
      { yes: t('Banir autor'), no: t('Cancelar') },
    )
    if (!ok) return
    setBusy(true)
    try {
      const res = await catalogApi.modBan(authorId)
      if (isError(res)) await message('error', t('Moderação'), errorMessage(res))
      else await message('info', t('Moderação'), t('Autor bloqueado.'))
    } finally {
      setBusy(false)
    }
  }

  const counts = review.review.counts
  const canBan = !!authorId && authorId !== me?.id
  const activeDds = current?.kind === 'dds' ? ddsCache[current.dds.name] ?? null : null

  return (
    <div className="gf-mod-review" data-testid="mod-review">
      <div className="gf-mod-review-head">
        <button className="btn btn-ghost" onClick={onBack} data-testid="mod-back">
          <Icon name="chevron-right" size={14} className="rotate-180" />
          {t('Voltar à fila')}
        </button>
        <div className="gf-mod-review-title">
          <strong>{review.name}</strong>
          <span className="gf-catalog-meta">
            v{review.version} · {typeLabel(review.type)}
            {review.language ? ` · ${languageName(review.language)}` : ''} ·{' '}
            {t('por {author}', { author: review.author.name ?? '—' })}
            {review.author.discord_id ? ` (${review.author.discord_id})` : ''}
          </span>
        </div>
      </div>

      {review.flags.length > 0 && (
        <div className="hint-warning gf-mod-flags">
          <Icon name="alert" size={14} />
          <span>{review.flags.map((flag) => flagLabel(flag, t)).join(' · ')}</span>
        </div>
      )}

      <div className="gf-mod-review-body">
        <aside className="gf-mod-sidebar">
          {(review.links.cover || review.links.screenshots.length > 0) && (
            <div className="gf-mod-group">
              <div className="gf-mod-group-title">{t('Mídia')}</div>
              {review.links.cover && (
                <button className={`gf-mod-item ${current?.key === 'cover' ? 'is-active' : ''}`} onClick={() => setSelectedKey('cover')}>
                  <Icon name="image" size={13} />
                  <span>{t('Capa gerada')}</span>
                </button>
              )}
              {review.links.screenshots.map((_, idx) => {
                const key = `shot-${idx}`
                return (
                  <button key={key} className={`gf-mod-item ${current?.key === key ? 'is-active' : ''}`} onClick={() => setSelectedKey(key)}>
                    <Icon name="image" size={13} />
                    <span>{t('Captura {number}', { number: idx + 1 })}</span>
                  </button>
                )
              })}
            </div>
          )}

          {review.review.dds.length > 0 && (
            <div className="gf-mod-group">
              <div className="gf-mod-group-title">{t('Texturas')} ({counts.dds_total})</div>
              {review.review.dds.map((dds) => {
                const key = `dds:${dds.name}`
                return (
                  <button
                    key={key}
                    className={`gf-mod-item ${current?.key === key ? 'is-active' : ''}`}
                    onClick={() => {
                      setSelectedKey(key)
                      setPan({ x: 0, y: 0 })
                      setZoom(1)
                    }}
                    data-testid={`mod-dds-item-${dds.name}`}
                  >
                    <span className="gf-mod-item-name">{dds.name}</span>
                    {dds.is_new && <span className="chip">{t('Novo')}</span>}
                    {dds.has_unused_changes && <span className="chip chip-warning">{t('Área n/u')}</span>}
                  </button>
                )
              })}
            </div>
          )}

          {(counts.icons > 0 || counts.xml > 0 || counts.texts > 0) && (
            <div className="gf-mod-group">
              <div className="gf-mod-group-title">{t('Conteúdo')}</div>
              {counts.icons > 0 && (
                <button className={`gf-mod-item ${current?.key === 'icons' ? 'is-active' : ''}`} onClick={() => setSelectedKey('icons')}>
                  <Icon name="sparkles" size={13} />
                  <span>{t('Ícones')} ({counts.icons})</span>
                </button>
              )}
              {counts.xml > 0 && (
                <button className={`gf-mod-item ${current?.key === 'xml' ? 'is-active' : ''}`} onClick={() => setSelectedKey('xml')}>
                  <Icon name="layers" size={13} />
                  <span>{t('Janelas (XML)')} ({counts.xml})</span>
                </button>
              )}
              {counts.texts > 0 && (
                <button className={`gf-mod-item ${current?.key === 'texts' ? 'is-active' : ''}`} onClick={() => setSelectedKey('texts')}>
                  <Icon name="type" size={13} />
                  <span>{t('Textos')} ({counts.texts})</span>
                </button>
              )}
            </div>
          )}
        </aside>

        <section className="gf-mod-stage">
          <div className="gf-mod-toolbar">
            <button className="btn btn-ghost" disabled={selectedIndex <= 0} onClick={() => selectIndex(selectedIndex - 1)} aria-label={t('Anterior')}>←</button>
            <span className="gf-mod-counter" data-testid="mod-gallery-counter">
              {entries.length > 0 ? `${selectedIndex + 1} / ${entries.length}` : '0 / 0'}
              {counts.dds_new > 0 ? ` · ${t('{count} novos', { count: counts.dds_new })}` : ''}
              {counts.dds_unused > 0 ? ` · ${t('{count} em área não usada', { count: counts.dds_unused })}` : ''}
            </span>
            <button className="btn btn-ghost" disabled={selectedIndex >= entries.length - 1} onClick={() => selectIndex(selectedIndex + 1)} aria-label={t('Próximo')}>→</button>
            <div className="flex-1" />
            {current?.kind === 'dds' && (
              <>
                <div className="gf-mod-modes" role="group">
                  {(['new', 'side', 'diff'] as DdsMode[]).map((m) => (
                    <button
                      key={m}
                      className={`gf-catalog-tab ${mode === m ? 'is-active' : ''}`}
                      aria-pressed={mode === m}
                      onClick={() => setMode(m)}
                      data-testid={`mod-mode-${m}`}
                    >
                      {m === 'new' ? t('Novo') : m === 'side' ? t('Lado a lado') : t('Diferenças')}
                    </button>
                  ))}
                </div>
                <div className="gf-mod-zoom">
                  <button className="btn btn-ghost" onClick={() => setZoom((z) => Math.max(0.5, Number((z / 1.25).toFixed(2))))}>−</button>
                  <button className="btn btn-ghost" onClick={() => { setZoom(1); setPan({ x: 0, y: 0 }) }}>{Math.round(zoom * 100)}%</button>
                  <button className="btn btn-ghost" onClick={() => setZoom((z) => Math.min(8, Number((z * 1.25).toFixed(2))))}>+</button>
                </div>
              </>
            )}
          </div>

          <div className="gf-mod-canvas">
            {current?.kind === 'cover' || current?.kind === 'shot' ? (
              <div className="gf-mod-media-view">
                <ZoomButton
                  label={review.name}
                  className="gf-mod-media-zoom"
                  onOpen={() => {
                    const all = [
                      ...(review.links.cover ? [{ src: catalogImage(review.links.cover, filesBase), alt: t('Capa') }] : []),
                      ...review.links.screenshots.map((url, idx) => ({
                        src: catalogImage(url, filesBase),
                        alt: t('Captura {number}', { number: idx + 1 }),
                      })),
                    ]
                    const idx = current.kind === 'cover' ? 0 : (review.links.cover ? current.index : current.index - 1)
                    setImgZoom({ images: all, index: Math.max(0, idx) })
                  }}
                >
                  <img
                    className="gf-catalog-detail-cover"
                    src={catalogImage(current.url, filesBase) ?? ''}
                    alt={current.kind === 'cover' ? t('Capa gerada') : t('Captura {number}', { number: current.index })}
                    referrerPolicy="no-referrer"
                  />
                </ZoomButton>
              </div>
            ) : current?.kind === 'dds' ? (
              <div className="gf-mod-dds-wrap">
                {ddsLoading && <div className="gf-catalog-meta">{t('Carregando…')}</div>}
                {ddsError && <div className="hint-warning">{ddsError}</div>}
                {activeDds && (
                  <>
                    <DdsViewport data={activeDds} mode={mode} zoom={zoom} pan={pan} onZoomChange={setZoom} onPanChange={setPan} />
                    <div className="gf-mod-dds-stats">
                      <span>{activeDds.width}×{activeDds.height}</span>
                      {activeDds.is_new ? (
                        <span className="chip">{t('Textura nova')}</span>
                      ) : (
                        <>
                          <span>{t('{count} pixels alterados', { count: activeDds.changed_pixels.toLocaleString() })}</span>
                          {activeDds.uv_known ? (
                            <span className={activeDds.has_unused_changes ? 'chip chip-warning' : ''}>
                              {t('{count} em área não usada', { count: activeDds.unused_changed_pixels.toLocaleString() })}
                            </span>
                          ) : (
                            <span className="gf-catalog-meta">{t('UVs desconhecidos para este atlas')}</span>
                          )}
                        </>
                      )}
                      {mode === 'diff' && activeDds.uv_known && (
                        <span className="gf-mod-legend">{t('Vermelho: alteração fora dos UVs usados')}</span>
                      )}
                    </div>
                  </>
                )}
              </div>
            ) : current?.kind === 'icons' ? (
              <ModIconGallery names={review.review.icons} skills={review.review.icon_skills} />
            ) : current?.kind === 'xml' ? (
              <ul className="gf-mod-xml-list selectable">
                {review.review.xml.map((name) => <li key={name}>{name}</li>)}
              </ul>
            ) : current?.kind === 'texts' ? (
              <div className="gf-mod-texts">
                <input
                  className="field"
                  value={textQuery}
                  onChange={(event) => setTextQuery(event.currentTarget.value)}
                  placeholder={t('Filtrar textos por arquivo, ID ou conteúdo')}
                />
                <ul className="gf-catalog-samples selectable">
                  {filteredTexts.slice(0, 300).map((row) => (
                    <li key={`${row.file}#${row.id}`}>
                      <div className="gf-catalog-sample-where">{row.file} #{row.id}</div>
                      {row.before && <div className="gf-catalog-sample-before">{row.before}</div>}
                      <div className="gf-catalog-sample-after">{row.after}</div>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <div className="gf-catalog-empty">{t('Nenhum arquivo para visualizar.')}</div>
            )}
          </div>

          {(review.summary || review.description) && (
            <div className="gf-mod-notes selectable">
              {review.summary && <div className="gf-mod-note-summary">{review.summary}</div>}
              {review.description && <div className="gf-catalog-description">{review.description}</div>}
            </div>
          )}
        </section>
      </div>

      {imgZoom && <ImageZoom zoom={imgZoom} onClose={() => setImgZoom(null)} />}

      <footer className="gf-mod-decision">
        <div className="gf-mod-badges-pick">
          <span className="gf-catalog-field-label">{t('Selos')}</span>
          {(['approved', 'tested', 'official'] as Badge[]).map((badge) => (
            <label key={badge} className="gf-catalog-check">
              <input
                type="checkbox"
                checked={badges.includes(badge)}
                onChange={() => toggleBadge(badge)}
                data-testid={`mod-badge-${badge}`}
              />
              {badgeLabel(badge)}
            </label>
          ))}
        </div>
        <div className="gf-mod-decision-actions">
          {canBan && (
            <button className="btn btn-ghost" disabled={busy} onClick={() => void ban()} data-testid="mod-ban">
              {t('Banir autor')}
            </button>
          )}
          <button className="btn" disabled={busy} onClick={() => void reject()} data-testid="mod-reject">
            {t('Recusar…')}
          </button>
          <button className="btn btn-primary" disabled={busy} onClick={() => void approve()} data-testid="mod-approve">
            <Icon name="check" size={14} />
            {t('Aprovar')}
          </button>
        </div>
      </footer>
    </div>
  )
}

export default function ModerationTab({ onCountsChange }: { onCountsChange?: (counts: { queue: number; reports: number }) => void }) {
  const t = useT()
  const [subTab, setSubTab] = useState<SubTab>('queue')
  const [queue, setQueue] = useState<ModQueueItem[]>([])
  const [reports, setReports] = useState<ModReportItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [review, setReview] = useState<{ data: ModReviewOpen; authorId: string | null } | null>(null)
  const [prepareMap, setPrepareMap] = useState<Record<string, ModPrepareStatus>>({})

  const refresh = async () => {
    setLoading(true)
    setError(null)
    try {
      const [qRes, rRes] = await Promise.all([catalogApi.modQueue(), catalogApi.modReports()])
      if (isError(qRes)) {
        setError(errorMessage(qRes))
        return
      }
      if (isError(rRes)) {
        setError(errorMessage(rRes))
        return
      }
      setQueue(qRes.items)
      setReports(rRes.items)
      onCountsChange?.({ queue: qRes.items.length, reports: rRes.items.length })
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void refresh()
    void catalogApi.modPrepareStatus?.().then((res) => {
      if (res && res.statuses) {
        setPrepareMap((prev) => ({ ...prev, ...res.statuses }))
      }
    })
    const offProgress = on('mod_prepare_progress', (payload) => {
      const status = payload as ModPrepareStatus | null
      if (!status || typeof status.version_id !== 'string') return
      setPrepareMap((prev) => ({ ...prev, [status.version_id]: status }))
    })
    return () => {
      offProgress()
      void catalogApi.modClose?.()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const prepareAll = async () => {
    const ids = queue.map((item) => item.id)
    if (ids.length === 0) return
    setError(null)
    const res = await catalogApi.modPrepareQueue(ids)
    if (isError(res)) {
      setError(errorMessage(res))
      return
    }
    if (res.statuses) {
      setPrepareMap((prev) => ({ ...prev, ...res.statuses }))
    }
  }

  const openSubmission = async (item: ModQueueItem) => {
    setLoading(true)
    setError(null)
    try {
      const alreadyReady = prepareMap[item.id]?.status === 'ready'
      const res = alreadyReady
        ? await catalogApi.modOpen(item.id)
        : await withProgress(t('Baixando e analisando pacote…'), () => catalogApi.modOpen(item.id))
      if (isError(res)) {
        setError(errorMessage(res))
        return
      }
      setReview({ data: res, authorId: item.author_id })
    } finally {
      setLoading(false)
    }
  }

  const closeReview = () => {
    setReview(null)
  }

  const packageAction = async (packageId: string, action: 'hide' | 'unhide' | 'remove', name: string | null) => {
    if (action === 'remove') {
      const ok = await confirm(
        t('Remover do catálogo?'),
        t('"{name}" e seus arquivos serão apagados do servidor. Quem já instalou mantém a cópia local.', { name: name ?? packageId }),
        { yes: t('Remover'), no: t('Cancelar') },
      )
      if (!ok) return
    }
    const res = await catalogApi.modPackageStatus(packageId, action)
    if (isError(res)) {
      await message('error', t('Moderação'), errorMessage(res))
      return
    }
    void refresh()
  }

  if (review) {
    return (
      <ReviewView
        review={review.data}
        authorId={review.authorId}
        onBack={closeReview}
        onResolved={() => {
          const resolvedId = review.data.id
          setReview(null)
          setPrepareMap((prev) => {
            if (!(resolvedId in prev)) return prev
            const next = { ...prev }
            delete next[resolvedId]
            return next
          })
          void refresh()
        }}
      />
    )
  }

  const readyCount = queue.filter((item) => prepareMap[item.id]?.status === 'ready').length
  const anyPreparing = queue.some((item) => {
    const st = prepareMap[item.id]?.status
    return st === 'queued' || st === 'preparing'
  })
  const allScheduledOrReady =
    queue.length > 0 &&
    queue.every((item) => {
      const st = prepareMap[item.id]?.status
      return st === 'queued' || st === 'preparing' || st === 'ready'
    })

  return (
    <div className="gf-mod-root" data-testid="mod-tab">
      <div className="gf-mod-subtabs">
        <button
          className={`gf-catalog-tab ${subTab === 'queue' ? 'is-active' : ''}`}
          aria-pressed={subTab === 'queue'}
          onClick={() => setSubTab('queue')}
          data-testid="mod-subtab-queue"
        >
          {t('Fila de aprovação')} ({queue.length})
        </button>
        <button
          className={`gf-catalog-tab ${subTab === 'reports' ? 'is-active' : ''}`}
          aria-pressed={subTab === 'reports'}
          onClick={() => setSubTab('reports')}
          data-testid="mod-subtab-reports"
        >
          {t('Denúncias')} ({reports.length})
        </button>
        <div className="flex-1" />
        {subTab === 'queue' && queue.length > 0 && (
          <button
            className="btn"
            disabled={loading || allScheduledOrReady}
            onClick={() => void prepareAll()}
            data-testid="mod-prepare-all"
          >
            {anyPreparing
              ? t('Preparando… ({done}/{total})', { done: readyCount, total: queue.length })
              : t('Preparar todas')}
          </button>
        )}
        <button className="btn btn-ghost" disabled={loading} onClick={() => void refresh()} data-testid="mod-refresh">
          {loading ? t('Carregando…') : t('Atualizar')}
        </button>
      </div>

      {error && <div className="hint-warning gf-catalog-error" role="alert">{error}</div>}

      {subTab === 'queue' && (
        <div className="gf-catalog-installed" data-testid="mod-queue-list">
          {queue.length === 0 && !loading && (
            <div className="gf-catalog-empty">{t('Nenhum envio aguardando revisão.')}</div>
          )}
          {queue.map((item) => (
            <div key={item.id} className="gf-catalog-row gf-mod-row" data-testid="mod-queue-item">
              <div className="gf-mod-row-main">
                <div className="gf-catalog-card-title">
                  <span className="gf-catalog-name">{item.name}</span>
                  <span className="chip">v{item.version}</span>
                  <span className="gf-catalog-type">{typeLabel(item.type)}</span>
                  {item.language && <span className="gf-catalog-meta">{languageName(item.language)}</span>}
                  {item.layout === 'bottom' && <span className="gf-catalog-meta">{t('HP e MP embaixo')}</span>}
                </div>
                <div className="gf-catalog-meta">
                  {t('por {author}', { author: item.author_name })} · {formatDate(item.created_at)}
                </div>
                {item.flags.length > 0 && (
                  <div className="gf-mod-flag-chips">
                    {item.flags.map((flag) => (
                      <span key={flag} className="chip chip-warning">{flagLabel(flag, t)}</span>
                    ))}
                  </div>
                )}
              </div>
              <div className="gf-mod-row-actions">
                {(() => {
                  const prep = prepareMap[item.id]
                  if (!prep) return null
                  if (prep.status === 'queued') return <span className="chip">{t('Na fila…')}</span>
                  if (prep.status === 'preparing') {
                    return (
                      <span className="chip">
                        {prep.total > 0
                          ? t('Preparando {done}/{total}', { done: prep.done, total: prep.total })
                          : t('Preparando…')}
                      </span>
                    )
                  }
                  if (prep.status === 'ready') {
                    return <span className="chip chip-ready" data-testid={`mod-ready-${item.id}`}>{t('Pronta')}</span>
                  }
                  return <span className="chip chip-warning" title={prep.error ?? undefined}>{t('Falhou')}</span>
                })()}
                <button className="btn btn-primary" disabled={loading} onClick={() => void openSubmission(item)} data-testid="mod-review-btn">
                  {t('Revisar')} →
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {subTab === 'reports' && (
        <div className="gf-catalog-installed" data-testid="mod-reports-list">
          {reports.length === 0 && !loading && (
            <div className="gf-catalog-empty">{t('Nenhuma denúncia aberta.')}</div>
          )}
          {reports.map((rep) => (
            <div key={rep.id} className="gf-catalog-row gf-mod-row" data-testid="mod-report-item">
              <div className="gf-mod-row-main">
                <div className="gf-catalog-card-title">
                  <span className="chip chip-warning">{reportCategoryLabel(rep.category)}</span>
                  <span className="gf-catalog-name">{rep.package_name ?? rep.package_id}</span>
                  <span className="chip">{rep.package_status}</span>
                </div>
                <div className="gf-catalog-meta">
                  {t('Denunciado por {user}', { user: rep.reporter })} · {formatDate(rep.created_at)}
                </div>
                {rep.text && <div className="gf-catalog-description selectable">{rep.text}</div>}
              </div>
              <div className="gf-mod-report-actions">
                {rep.package_status === 'active' && (
                  <button className="btn btn-ghost" onClick={() => { showTab('explore'); showDetail(rep.package_id) }}>
                    {t('Abrir')}
                  </button>
                )}
                {rep.package_status === 'hidden' ? (
                  <button className="btn" onClick={() => void packageAction(rep.package_id, 'unhide', rep.package_name)}>
                    {t('Reexibir')}
                  </button>
                ) : (
                  <button className="btn" onClick={() => void packageAction(rep.package_id, 'hide', rep.package_name)}>
                    {t('Ocultar')}
                  </button>
                )}
                <button className="btn" onClick={() => void packageAction(rep.package_id, 'remove', rep.package_name)}>
                  {t('Remover')}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
