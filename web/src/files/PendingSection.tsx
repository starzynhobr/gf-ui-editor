// Topo da lista de XMLs: o que ainda pede um olhar (controles importados e achados do Verificar UI).
import { useEffect, useState } from 'react'
import { useT } from '../i18n'
import { openControls, openUiUpdate } from '../project/flows'
import { toolsApi, type PendingFile, type PendingFiles } from '../project/toolsApi'
import { kindText } from '../project/UiCheckDialog'
import { showStatus } from '../store'
import { Icon } from '../ui/Icon'

/** O que aparece quebrado no jogo; o resto da lista é só para conferir. */
const BROKEN = new Set(['broken_xml', 'missing_texture'])
const isBroken = (item: PendingFile) => item.issues.some((issue) => BROKEN.has(issue.kind))

const EMPTY: PendingFiles = { files: [], missing: 0 }

export default function PendingSection({
  directory,
  filter,
  openPath,
  refresh,
}: {
  directory: string
  filter: string
  /** Caminho do XML aberto, normalizado (minúsculas e barras invertidas). */
  openPath: string | null
  refresh: unknown
}) {
  const t = useT()
  const [data, setData] = useState<PendingFiles>(EMPTY)
  const [open, setOpen] = useState(true)
  useEffect(() => {
    let alive = true
    void toolsApi
      .pendingFiles()
      .catch(() => EMPTY)
      .then((value) => alive && setData(value))
    return () => {
      alive = false
    }
  }, [directory, refresh])

  const shown = filter ? data.files.filter((item) => item.file.toLowerCase().includes(filter)) : data.files
  const files = [...shown.filter(isBroken), ...shown.filter((item) => !isBroken(item))]
  const missing = filter ? 0 : data.missing
  if (!files.length && !missing) return null

  const broken = files.filter(isBroken).length

  const pathOf = (item: PendingFile) => `${directory.replace(/[\\/]+$/, '')}\\${item.file.replace(/\//g, '\\')}`
  const detail = (item: PendingFile) =>
    [
      item.controls.length ? t('{count} controle(s) importado(s) ainda sem ajuste: {ids}', { count: item.controls.length, ids: item.controls.join(', ') }) : '',
      ...item.issues.map((issue) => `${kindText(issue.kind)[0]}${issue.ids.length ? `: ${issue.ids.join(', ')}` : ''}`),
    ]
      .filter(Boolean)
      .join('\n')
  const review = async (item: PendingFile) => {
    try {
      setData(await toolsApi.pendingReviewed(item.file))
    } catch (error) {
      showStatus(error instanceof Error ? error.message : String(error), 6)
    }
  }

  return (
    <div className="mb-1 shrink-0 border-t border-border" data-testid="files-pending-section">
      <button className="flex h-7 w-full items-center gap-1 px-3 text-left" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="section-label flex-1 text-muted">{t('PARA CONFERIR · {count}', { count: files.length })}</span>
        <Icon name={open ? 'chevron-down' : 'chevron-right'} size={13} className="text-disabled" />
      </button>
      {open && (
        <div className="max-h-48 overflow-y-auto">
          <p className={`px-3 pb-1 text-[11px] leading-snug ${broken ? 'text-warning' : 'text-muted'}`} data-testid="files-pending-hint">
            {broken
              ? t('{count} arquivo(s) com algo faltando (⚠). O resto não é erro: olhe no jogo e ajuste só o que incomodar.', { count: broken })
              : t('Não são erros: olhe no jogo e ajuste só o que incomodar.')}
          </p>
          {missing > 0 && (
            <button
              className="flex h-6 w-full items-center gap-2 px-3 text-left text-text hover:bg-hover"
              title={kindText('missing_window')[1]}
              onClick={() => void openUiUpdate()}
              data-testid="files-pending-missing"
            >
              <Icon name="info" size={13} className="shrink-0 text-muted" />
              <span className="min-w-0 flex-1 truncate text-[12.5px]">{t('{count} janela(s) que esta UI não tem', { count: missing })}</span>
            </button>
          )}
          {files.map((item) => {
            const path = pathOf(item)
            const isOpen = openPath === path.toLowerCase()
            const count = item.controls.length + item.issues.length
            return (
              <div
                key={item.file}
                className={`group flex h-6 items-center gap-2 px-3 ${isOpen ? 'bg-selected font-semibold text-bright' : 'text-text hover:bg-hover'}`}
                title={detail(item)}
              >
                <button
                  className="flex min-w-0 flex-1 items-center gap-2 text-left"
                  onClick={() => void openControls(path, [...item.controls, ...item.issues.flatMap((issue) => issue.ids)])}
                >
                  <Icon name={isBroken(item) ? 'alert' : 'file'} size={13} className={`shrink-0 ${isBroken(item) ? 'text-warning' : 'text-muted'}`} />
                  <span className="min-w-0 flex-1 truncate text-[12.5px]">{item.file}</span>
                  <span className="font-mono text-[10.5px] text-muted">{count}</span>
                </button>
                <button
                  className="icon-button h-5 w-5 opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
                  aria-label={t('Marcar {file} como revisado', { file: item.file })}
                  title={t('Já conferi: tirar da lista')}
                  onClick={() => void review(item)}
                >
                  <Icon name="check" size={13} />
                </button>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
