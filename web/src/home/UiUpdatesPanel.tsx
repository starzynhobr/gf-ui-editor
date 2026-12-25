// Topo da coluna da direita da tela inicial: UIs instaladas pelo catálogo que têm versão nova.
import { useEffect, useState } from 'react'
import { openCatalog, useCatalog } from '../catalog'
import { updateAllInstalled, updateInstalled } from '../catalog/actions'
import { catalogApi, type InstalledRow } from '../catalog/catalogApi'
import { useT } from '../i18n'
import { useShell } from '../store'
import { Icon } from '../ui/Icon'

const SHORT = 4
const FRESH_MS = 10 * 60_000

type Row = InstalledRow & { update: { version: string } }

/** A última resposta: voltar à tela inicial não pergunta ao catálogo toda vez. */
let last: { at: number; rows: Row[] } | null = null

const keyOf = (row: Row) => `${row.root}@${row.update.version}`

export function forgetUiUpdates(): void {
  last = null
}

export default function UiUpdatesPanel() {
  const t = useT()
  const visible = useCatalog((state) => state.visible)
  const catalogOpen = useCatalog((state) => state.open)
  const revision = useShell((state) => state.revision)
  const [rows, setRows] = useState<Row[]>(last?.rows ?? [])
  const [busy, setBusy] = useState(false)

  const load = async (alive: () => boolean = () => true) => {
    try {
      const result = await catalogApi.installed()
      if (!alive() || result.offline || !Array.isArray(result.items)) return
      const found = result.items.filter((row): row is Row => Boolean(row.update) && !row.update_hidden && !row.removed && !row.other_language)
      last = { at: Date.now(), rows: found }
      setRows(found)
    } catch {
      // o aviso é só um atalho: a aba Instalados mostra o erro
    }
  }

  useEffect(() => {
    if (!visible) return
    if (catalogOpen) {
      last = null // lá dentro dá para instalar, atualizar e remover
      return
    }
    if (last && Date.now() - last.at < FRESH_MS) return
    let alive = true
    void load(() => alive)
    return () => {
      alive = false
    }
  }, [visible, catalogOpen, revision])

  if (!visible || !rows.length) return null

  const update = async (row: Row) => {
    setBusy(true)
    try {
      if (await updateInstalled(row.root, row.name ?? row.project ?? '', row.update.version)) await load()
    } finally {
      setBusy(false)
    }
  }
  const updateAll = async () => {
    setBusy(true)
    try {
      const items = rows.map((row) => ({ root: row.root, name: row.project ?? row.name ?? '', version: row.update.version }))
      if (await updateAllInstalled(items)) await load()
    } finally {
      setBusy(false)
    }
  }
  const later = () => {
    const keys = rows.map(keyOf)
    last = { at: Date.now(), rows: [] }
    setRows([])
    void catalogApi.hideUpdates(keys).catch(() => undefined) // sem gravar: some só até fechar o editor
  }

  return (
    <section className="card border-accent-border px-3.5 py-3" data-testid="home-ui-updates">
      <div className="section-label mb-2">{t('ATUALIZAÇÕES DE UIS · {count}', { count: rows.length })}</div>
      <ul className="space-y-2">
        {rows.slice(0, SHORT).map((row) => (
          <li key={row.root} className="flex items-center gap-2" data-testid="home-ui-update">
            <div className="min-w-0 flex-1">
              <div className="truncate text-[12.5px] font-semibold text-bright" title={row.name ?? row.project ?? ''}>{row.name ?? row.project}</div>
              <div className="truncate text-[11.5px] text-muted" title={row.project ?? ''}>
                {row.version ?? '?'} → {row.update.version}
                {row.project && row.project !== row.name ? ` · ${row.project}` : ''}
              </div>
            </div>
            <button className="btn h-7 shrink-0 px-2 text-[12px]" disabled={busy} onClick={() => void update(row)}>
              <Icon name="arrow-down" size={13} />
              {t('Atualizar')}
            </button>
          </li>
        ))}
      </ul>
      {rows.length > 1 && (
        <button className="btn btn-primary mt-3 w-full justify-center" disabled={busy} onClick={() => void updateAll()} data-testid="home-ui-updates-all">
          <Icon name="arrow-down" size={14} />
          {t('Atualizar todas')}
        </button>
      )}
      <div className="mt-2.5 flex items-center justify-between text-[12.5px]">
        <button className="link" onClick={() => openCatalog('installed')}>
          {rows.length > SHORT ? t('Ver todas ({count})', { count: rows.length }) : t('Ver no catálogo')}
        </button>
        <button className="link text-muted" title={t('Volta a avisar quando sair outra versão.')} onClick={later} data-testid="home-ui-updates-later">
          {t('Agora não')}
        </button>
      </div>
    </section>
  )
}
