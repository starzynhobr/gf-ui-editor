// UI oficial de referência (OfficialUIDialog) e os controles do oficial que o XML não tem
// (OfficialControlsDialog), como na clássica.
import { useEffect, useMemo, useRef, useState } from 'react'
import { kindLabel } from '../elements/kinds'
import { t, useT } from '../i18n'
import { Modal, openDialog } from '../ui/dialogs'
import { refreshOfficialStatus } from './official'
import { toolsApi, type FileDiff, type OfficialControls, type OfficialStatus } from './toolsApi'
import { useListAnimation } from '../ui/animate'

const LAUNCHER_NAME = 'UI Padrão'

function statusText(status: OfficialStatus | null): string {
  if (!status) return ''
  if (status.total === 0) return t('Não encontrei o GameDataFileList.txt do launcher nesta pasta do jogo.')
  return status.ready
    ? t('Guardada: {cached} de {total} arquivos da UI oficial atual.', { cached: status.cached, total: status.total })
    : t('Ainda não guardada: {cached} de {total} arquivos da UI oficial atual.', { cached: status.cached, total: status.total })
}

function OfficialReference({ onClose }: { onClose: () => void }) {
  useT()
  const [status, setStatus] = useState<OfficialStatus | null>(null)
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => {
    void refreshOfficialStatus().then(setStatus)
    return () => window.clearInterval(timer.current)
  }, [])

  const download = async () => {
    setBusy(true)
    let failed = true
    try {
      const next = await toolsApi.officialDownload()
      setStatus(next)
      failed = !next.ready
      void refreshOfficialStatus()
    } catch {
      // Sem internet: segue para o caminho pelo launcher.
    } finally {
      setBusy(false)
    }
    setTried(true)
    if (failed) void snapshot()
  }

  const snapshot = async () => {
    setBusy(true)
    try {
      const next = await toolsApi.officialSnapshot()
      setStatus(next)
      setTried(true)
      void refreshOfficialStatus()
      if (next.ready) window.clearInterval(timer.current)
      // Até o launcher deixar a UI oficial na pasta, tenta de novo sozinho a cada 3 s.
      else if (!timer.current) timer.current = window.setInterval(() => void snapshot(), 3000)
    } finally {
      setBusy(false)
    }
  }

  const ready = Boolean(status?.ready)
  return (
    <Modal
      title={t('UI oficial de referência')}
      width={560}
      onClose={onClose}
      footer={
        <button className="btn" onClick={onClose}>
          {t('Fechar')}
        </button>
      }
    >
      <div className="space-y-3" data-testid="official-dialog">
        <p className="text-[12.5px] leading-snug text-muted">
          {t('O editor guarda uma cópia da UI oficial do jogo para comparar com a sua: é assim que ele sabe quais controles faltam e quais vieram de uma atualização. Ela é baixada do site do jogo, e nada muda na sua pasta do jogo.')}
        </p>
        <div className="font-semibold text-bright" data-testid="official-status">
          {statusText(status)}
        </div>
        <button className="btn btn-primary" disabled={busy || ready || !status?.total} onClick={() => void download()} data-testid="official-save">
          {ready ? t('Pronto') : busy ? t('Baixando…') : t('Baixar UI oficial agora')}
        </button>
        {tried && !ready && (
          <div className="card space-y-2 px-3.5 py-3">
            <div className="font-semibold text-bright">{t('Não deu para baixar. Você pode tentar de novo ou usar o launcher:')}</div>
            <p className="whitespace-pre-wrap text-[12.5px] leading-snug text-text">
              {t('1. No launcher, escolha "{name}" na lista de UIs.\n2. Clique em Jogar uma vez (pode fechar o jogo logo depois).\n3. Volte aqui: o editor tenta de novo sozinho a cada poucos segundos.\n\nDepois você pode voltar a escolher a sua UI no launcher.', { name: LAUNCHER_NAME })}
            </p>
            <div className="text-[12px] text-muted">{t('No launcher agora: {name}', { name: status?.launcher_ui ?? '' })}</div>
            <button className="btn h-7" onClick={() => void snapshot()}>
              {t('Já fiz, tentar de novo')}
            </button>
          </div>
        )}
      </div>
    </Modal>
  )
}

export function openOfficialReferenceDialog(): Promise<void> {
  return new Promise((resolve) =>
    openDialog((close) => (
      <OfficialReference
        onClose={() => {
          close()
          resolve()
        }}
      />
    )),
  )
}

function Controls({
  controls,
  focusId,
  onDone,
}: {
  controls: OfficialControls
  focusId: string | null
  onDone: (ids: string[] | null) => void
}) {
  useT()
  const animate = useListAnimation()
  const newIds = useMemo(() => controls.new_ids ?? [], [controls])
  const otherIds = useMemo(() => controls.other_ids ?? [], [controls])
  const [checked, setChecked] = useState<Set<string>>(() => new Set(focusId != null ? [focusId] : newIds))
  const [search, setSearch] = useState(focusId ?? '')
  const toggle = (id: string) =>
    setChecked((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  const sections: [string, string[]][] = [
    [t('NOVOS NA ATUALIZAÇÃO DO JOGO'), newIds],
    [t('OUTROS QUE O OFICIAL TEM (PODEM TER SIDO REMOVIDOS DE PROPÓSITO)'), otherIds],
  ]
  const columns = 'grid grid-cols-[20px_70px_120px_minmax(0,1fr)_110px] items-center gap-2.5'
  return (
    <Modal
      title={t('Controles da UI oficial')}
      width={640}
      onClose={() => onDone(null)}
      footer={
        <>
          <button className="btn" onClick={() => onDone(null)}>
            {t('Cancelar')}
          </button>
          <button className="btn btn-primary" disabled={!checked.size} onClick={() => onDone([...checked])} data-testid="controls-add">
            {t('Adicionar {count}', { count: checked.size })}
          </button>
        </>
      }
    >
      <div className="space-y-3" data-testid="official-controls">
        <div className="font-semibold text-bright">{t('Controles do oficial que {file} não tem', { file: controls.file })}</div>
        <input className="field w-full" placeholder={t('Buscar WindowID, ex.: 8301')} value={search} onChange={(event) => setSearch(event.target.value)} />
        <div className={`${columns} section-label px-2.5`}>
          <span />
          <span>{t('ID')}</span>
          <span>{t('TIPO')}</span>
          <span>{t('TEXTURA DO OFICIAL')}</span>
          <span>{t('POSIÇÃO')}</span>
        </div>
        <div ref={animate} className="max-h-[320px] space-y-1.5 overflow-y-auto">
          {sections.map(([heading, ids]) => {
            const shown = ids.filter((id) => !search.trim() || id.startsWith(search.trim()))
            if (!shown.length) return null
            return (
              <div key={heading} className="space-y-1.5">
                <div className="section-label pt-1">{heading}</div>
                {shown.map((id) => {
                  const info = controls.infos?.[id]
                  return (
                    <label key={id} data-testid="control-row" className={`${columns} rounded-md border px-2.5 py-1.5 ${checked.has(id) ? 'border-accent-border/60 bg-accent-soft' : 'border-border hover:bg-hover'}`}>
                      <input type="checkbox" checked={checked.has(id)} onChange={() => toggle(id)} />
                      <span className="font-mono text-[12px]">{id}</span>
                      <span className="truncate">{info ? kindLabel(info.kind, null) : '—'}</span>
                      <span className="truncate font-mono text-[12px]">{info?.texture || '—'}</span>
                      <span className="font-mono text-[12px]">{info ? `${info.position[0]}, ${info.position[1]}` : '—'}</span>
                    </label>
                  )
                })}
              </div>
            )
          })}
        </div>
        <p className="text-[12px] leading-snug text-muted">
          {t('Entram na mesma posição do arquivo oficial e o resto do arquivo não muda. Dá para desfazer (Ctrl+Z); nada é gravado até você salvar.')}
        </p>
      </div>
    </Modal>
  )
}

export function openOfficialControlsDialog(controls: OfficialControls, focusId: string | null): Promise<string[] | null> {
  return new Promise((resolve) =>
    openDialog((close) => (
      <Controls
        controls={controls}
        focusId={focusId}
        onDone={(ids) => {
          close()
          resolve(ids)
        }}
      />
    )),
  )
}

function FixAllControls({
  items,
  onDone,
  onResolveError,
}: {
  items: FileDiff[]
  onDone: (files: string[] | null) => void
  onResolveError: () => void
}) {
  const animate = useListAnimation()
  useT()
  const [checked, setChecked] = useState<Set<string>>(() => new Set(items.map((item) => item.relative)))
  const toggle = (relative: string, on: boolean) =>
    setChecked((prev) => {
      const next = new Set(prev)
      if (on) next.add(relative)
      else next.delete(relative)
      return next
    })
  const selected = items.filter((item) => checked.has(item.relative))
  const totalControls = selected.reduce((sum, item) => sum + item.new_ids.length, 0)

  return (
    <Modal
      title={t('Atualizar controles da UI')}
      onClose={() => onDone(null)}
      width={560}
      footer={
        <>
          <button className="btn shrink-0 whitespace-nowrap" onClick={() => onDone(null)}>
            {t('Cancelar')}
          </button>
          <button
            className="btn btn-primary shrink-0 whitespace-nowrap"
            disabled={!selected.length}
            onClick={() => onDone(selected.map((item) => item.relative))}
            data-testid="official-fix-all-confirm"
          >
            {t('Corrigir {count} arquivo(s)', { count: selected.length })}
          </button>
        </>
      }
    >
      <div className="flex flex-col gap-2.5" data-testid="official-fix-all-dialog">
        <p className="text-[12.5px] leading-snug text-text">
          {t('Estes arquivos estão sem {count} controle(s) novo(s) da atualização do jogo. Controles que a UI removeu de propósito não entram aqui.', { count: totalControls })}
        </p>
        <div ref={animate} className="max-h-72 overflow-y-auto rounded-md border border-border bg-card">
          {items.map((item) => (
            <label
              key={item.relative}
              className="flex cursor-pointer items-start gap-2.5 border-b border-border/60 px-3 py-2 text-[12.5px] last:border-b-0 hover:bg-hover"
            >
              <input
                type="checkbox"
                checked={checked.has(item.relative)}
                onChange={(event) => toggle(item.relative, event.target.checked)}
                className="mt-0.5"
              />
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="flex items-center gap-2">
                  <span className="truncate font-semibold text-bright">{item.relative}</span>
                  <span className="font-mono text-[10.5px] text-warning">+{item.new_ids.length}</span>
                </span>
                <span className="truncate font-mono text-[11px] text-muted">
                  ID: {item.new_ids.slice(0, 8).join(', ')}{item.new_ids.length > 8 ? '…' : ''}
                </span>
              </span>
            </label>
          ))}
        </div>
        <p className="text-[12px] leading-snug text-muted">
          {t('Um backup automático é salvo em Versões antes de alterar os arquivos. Depois de corrigir, clique em Enviar para o jogo.')}
        </p>
        <button
          type="button"
          className="self-start text-left text-[12px] text-accent-text hover:underline"
          onClick={() => {
            onDone(null)
            onResolveError()
          }}
        >
          {t('Ainda deu erro no jogo? Colar mensagem de erro')}
        </button>
      </div>
    </Modal>
  )
}

export function openOfficialFixAllDialog(items: FileDiff[], onResolveError: () => void): Promise<string[] | null> {
  return new Promise((resolve) =>
    openDialog((close) => (
      <FixAllControls
        items={items}
        onDone={(files) => {
          close()
          resolve(files)
        }}
        onResolveError={onResolveError}
      />
    )),
  )
}
