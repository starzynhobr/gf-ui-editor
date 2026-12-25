// Atualizar UI: só o que o jogo ganhou e esta UI ainda não tem. Nada do que ela já tem muda.
import { useState } from 'react'
import { t, useT } from '../i18n'
import { Modal, openDialog } from '../ui/dialogs'
import type { UiNews } from './toolsApi'

export type UiUpdateChoice = { controls: string[]; windows: string[] } | 'repair'

/** Tanta janela sem controle assim é UI antiga: só acrescentar deixaria botões por cima da arte dela. */
const OLD_UI_FILES = 8

export function looksOld(news: UiNews): boolean {
  return news.controls.length >= OLD_UI_FILES
}

function useChecks(files: string[]) {
  const [checked, setChecked] = useState(() => new Set(files))
  const toggle = (file: string) =>
    setChecked((current) => {
      const next = new Set(current)
      if (!next.delete(file)) next.add(file)
      return next
    })
  return { checked, toggle }
}

function Rows({ items, checked, toggle }: { items: { file: string; note?: string }[]; checked: Set<string>; toggle: (file: string) => void }) {
  return (
    <div className="rounded-md border border-border bg-card">
      {items.map((item) => (
        <label key={item.file} className="flex items-center gap-2.5 border-b border-border/60 px-3 py-1.5 text-[12.5px] last:border-b-0">
          <input type="checkbox" aria-label={item.file} checked={checked.has(item.file)} onChange={() => toggle(item.file)} />
          <span className="min-w-0 flex-1 truncate text-text">
            {item.file}
            {item.note && <span className="ml-2 font-mono text-[11px] text-muted">{item.note}</span>}
          </span>
        </label>
      ))}
    </div>
  )
}

function Update({ news, onDone }: { news: UiNews; onDone: (choice: UiUpdateChoice | null) => void }) {
  useT()
  const ready = news.windows.filter((item) => item.paintable)
  const manual = news.windows.filter((item) => !item.paintable)
  const controls = useChecks(news.controls.map((item) => item.file))
  const windows = useChecks(ready.map((item) => item.file))
  const total = controls.checked.size + windows.checked.size
  const nothing = !news.controls.length && !ready.length
  const old = looksOld(news)
  return (
    <Modal
      title={t('Atualizar UI')}
      width={560}
      onClose={() => onDone(null)}
      footer={
        <>
          <button className={`btn mr-auto ${old ? 'btn-primary' : ''}`} onClick={() => onDone('repair')} data-testid="ui-update-repair">
            {t('Consertar UI…')}
          </button>
          <button className="btn" onClick={() => onDone(null)}>
            {t('Fechar')}
          </button>
          {!nothing && (
            <button
              className={`btn ${old ? '' : 'btn-primary'}`}
              disabled={!total}
              onClick={() => onDone({ controls: [...controls.checked], windows: [...windows.checked] })}
              data-testid="ui-update-apply"
            >
              {t('Atualizar {count}', { count: total })}
            </button>
          )}
        </>
      }
    >
      <div className="space-y-3" data-testid="ui-update-dialog">
        {nothing ? (
          <div className="font-semibold text-bright">{t('Sua UI já tem tudo o que o jogo pede.')}</div>
        ) : (
          <p className="text-[12.5px] leading-snug text-text">
            {t('Só entra o que está marcado aqui. O que você já editou não muda, e uma cópia fica guardada em Versões do projeto.')}
          </p>
        )}
        {old && (
          <p className="hint-warning" data-testid="ui-update-old">
            {t('Esta UI parece antiga: faltam controles em {count} janelas. Só acrescentar pode deixar botões por cima da arte; o Consertar UI também ajusta as janelas.', {
              count: news.controls.length,
            })}
          </p>
        )}
        <div className="max-h-[min(400px,50vh)] space-y-3 overflow-y-auto">
          {news.controls.length > 0 && (
            <section>
              <div className="font-semibold text-bright">{t('Controles novos')}</div>
              <div className="mb-1.5 text-[12px] leading-snug text-muted">{t('O jogo procura estes controles e pode fechar com erro sem eles.')}</div>
              <Rows
                items={news.controls.map((item) => ({ file: item.file, note: item.ids.slice(0, 6).join(', ') + (item.ids.length > 6 ? '…' : '') }))}
                {...controls}
              />
            </section>
          )}
          {ready.length > 0 && (
            <section>
              <div className="font-semibold text-bright">{t('Janelas novas')}</div>
              <div className="mb-1.5 text-[12px] leading-snug text-muted">{t('Entram já pintadas nas cores desta UI.')}</div>
              <Rows items={ready} {...windows} />
            </section>
          )}
          {manual.length > 0 && (
            <details data-testid="ui-update-manual">
              <summary className="cursor-pointer text-[12.5px] text-text">{t('{count} janela(s) para desenhar à mão', { count: manual.length })}</summary>
              <p className="mt-1 text-[12px] leading-snug text-muted">
                {t('O editor não consegue pintar estas no estilo da UI. No jogo elas aparecem com outro visual, mas funcionam:')} {manual.map((item) => item.file).join(', ')}
              </p>
            </details>
          )}
        </div>
      </div>
    </Modal>
  )
}

export function openUiUpdateDialog(news: UiNews): Promise<UiUpdateChoice | null> {
  return new Promise((resolve) =>
    openDialog((close) => (
      <Update
        news={news}
        onDone={(choice) => {
          close()
          resolve(choice)
        }}
      />
    )),
  )
}
