// Consertar UI: o que falta para o jogo abrir, família da UI e os defeitos que só aparecem no jogo, agrupados por tipo.
import { useMemo, useState } from 'react'
import { t, useT } from '../i18n'
import { Modal, openDialog } from '../ui/dialogs'
import type { UiCheck, UiIssue, UiIssueKind } from './toolsApi'

export type UiCheckChoice = { fix: number[]; controls: string[]; open?: undefined } | { open: UiIssue; fix?: undefined }

export function kindText(kind: UiIssueKind): [string, string] {
  switch (kind) {
    case 'broken_xml':
      return [t('XML com erro'), t('Há um erro de escrita no arquivo: o jogo pode fechar ao carregar a UI, ou o editor não consegue abrir.')]
    case 'old_layout':
      return [t('Janela com a planta antiga'), t('Os controles novos ficaram por cima dos botões dela. Corrigir usa a janela da UI Violet ou UI Black com a arte desta UI; mudanças de posição feitas nela se perdem.')]
    case 'old_background':
      return [t('Fundo com o desenho antigo'), t('Os controles estão no lugar, mas a arte da janela é anterior a eles. Corrigir pinta o fundo novo nas cores da UI, num .dds separado; sem caixa de seleção, precisa ser desenhado à mão.')]
    case 'no_room':
      return [t('Controle no lugar de um novo'), t('A UI Violet ou UI Black mudou este controle de lugar para caber um que foi importado, e aqui os dois se sobrepõem. Corrigir muda só a posição e o tamanho; sem caixa de seleção, a janela é diferente e precisa ser ajustada à mão.')]
    case 'wrong_type':
      return [t('Controle de tipo errado'), t('O jogo espera outro tipo de controle e pode não mostrar o conteúdo.')]
    case 'no_mouse':
      return [t('Ícone sem os detalhes ao passar o mouse'), t('O ícone do VIP aparece, mas o jogo ignora o mouse nele. Corrigir só liga isso; a posição não muda.')]
    case 'narrow_gold':
      return [t('Ouro com espaço para 5 dígitos'), t('Hoje o ouro vai até 999999. Corrigir alarga a caixa do ouro com a arte desta UI, empurra prata e bronze e, na mochila, ajusta o botão Organizar.')]
    case 'missing_texture':
      return [t('Textura que não existe'), t('O arquivo .dds não está na UI nem no jogo.')]
    case 'outside_texture':
      return [t('Recorte fora da textura'), t('O jogo desenha outro pedaço da imagem no lugar.')]
    case 'outside_window':
      return [t('Botão fora da janela'), t('Aparece solto na tela, longe da janela dele.')]
    case 'shifted':
      return [t('Fundo desalinhado'), t('A janela parece pular alguns pixels ao trocar de aba.')]
    case 'guide_lines':
      return [t('Linha verde na textura'), t('Linhas-guia de quem desenhou a UI, visíveis em volta de janelas e ícones.')]
    case 'missing_window':
      return [t('Janelas que esta UI não tem'), t('O jogo continua com as da UI que estava aplicada antes: podem aparecer com outras cores ou em rosa, sem textura. Corrigir traz a janela da UI Violet ou UI Black pintada nas cores desta UI; sem caixa de seleção, precisa ser desenhada à mão.')]
  }
}

function familyText(report: UiCheck): string {
  if (report.family === 'violet') return t('Mesma planta de textura da UI Violet ({match}% dos recortes iguais).', { match: report.match })
  if (report.family === 'official') return t('Mesma planta de textura da UI Padrão.')
  if (!report.base_available)
    return t('Para comparar com a UI Violet, escolha UI Violet ou UI Black no launcher, clique em Jogar uma vez e verifique de novo.')
  return t('Planta de textura própria: confira cada correção no jogo.')
}

function Check({ report, onDone }: { report: UiCheck; onDone: (choice: UiCheckChoice | null) => void }) {
  useT()
  // O que o botão resolve vem primeiro; o que é à mão fica recolhido embaixo.
  const [groups, manual] = useMemo(
    () =>
      [true, false].map((fixable) => {
        const found = new Map<UiIssueKind, number[]>()
        report.issues.forEach((issue, index) => {
          if (!issue.inherited && issue.fixable === fixable) found.set(issue.kind, [...(found.get(issue.kind) ?? []), index])
        })
        return [...found]
      }),
    [report],
  )
  const manualCount = manual.reduce((sum, [, indexes]) => sum + indexes.length, 0)
  const inherited = report.issues.filter((issue) => issue.inherited).length
  const [checked, setChecked] = useState<Set<number>>(
    () => new Set(report.issues.flatMap((issue, index) => (issue.fixable && !issue.inherited ? [index] : []))),
  )
  const missing = report.missing ?? []
  const [controls, setControls] = useState<Set<string>>(() => new Set(missing.map((item) => item.file)))
  const toggleControls = (file: string) =>
    setControls((current) => {
      const next = new Set(current)
      if (!next.delete(file)) next.add(file)
      return next
    })
  const total = checked.size + controls.size
  const toggle = (index: number) =>
    setChecked((current) => {
      const next = new Set(current)
      if (!next.delete(index)) next.add(index)
      return next
    })
  const section = ([kind, indexes]: [UiIssueKind, number[]]) => {
    const [title, detail] = kindText(kind)
    return (
      <section key={kind} data-testid={`ui-check-${kind}`}>
        <div className="font-semibold text-bright">
          {title} <span className="font-mono text-[11px] text-warning">{indexes.length}</span>
        </div>
        <div className="mb-1.5 text-[12px] leading-snug text-muted">{detail}</div>
        <div className="rounded-md border border-border bg-card">
          {indexes.map((index) => {
            const issue = report.issues[index]
            return (
              <div key={index} className="flex items-center gap-2.5 border-b border-border/60 px-3 py-1.5 text-[12.5px] last:border-b-0">
                {issue.fixable && (
                  <input type="checkbox" aria-label={issue.file} checked={checked.has(index)} onChange={() => toggle(index)} />
                )}
                <span className="min-w-0 flex-1 truncate text-text">
                  {issue.file}
                  {issue.ids.length > 0 && (
                    <span className="ml-2 font-mono text-[11px] text-muted">
                      {issue.ids.slice(0, 6).join(', ')}
                      {issue.ids.length > 6 ? '…' : ''}
                    </span>
                  )}
                </span>
                {issue.ids.length > 0 && (
                  <button className="text-[12px] text-accent-text hover:underline" onClick={() => onDone({ open: issue })}>
                    {t('Abrir')}
                  </button>
                )}
              </div>
            )
          })}
        </div>
      </section>
    )
  }
  return (
    <Modal
      title={t('Consertar UI')}
      width={620}
      onClose={() => onDone(null)}
      footer={
        <>
          <button className="btn" onClick={() => onDone(null)}>
            {t('Fechar')}
          </button>
          <button className="btn btn-primary" disabled={!total} onClick={() => onDone({ fix: [...checked], controls: [...controls] })} data-testid="ui-check-fix">
            {t('Consertar {count}', { count: total })}
          </button>
        </>
      }
    >
      <div className="space-y-3" data-testid="ui-check-dialog">
        <p className="text-[12.5px] leading-snug text-text">
          {t('Escolha o que consertar. Antes de mudar qualquer coisa, o editor guarda uma cópia em Versões do projeto.')}
        </p>
        {!groups.length && !manual.length && !missing.length && <div className="font-semibold text-bright">{t('Nenhum defeito encontrado.')}</div>}
        <div className="max-h-[min(400px,50vh)] space-y-3 overflow-y-auto">
          {missing.length > 0 && (
            <section data-testid="ui-check-controls">
              <div className="font-semibold text-bright">
                {t('Controles que faltam')} <span className="font-mono text-[11px] text-warning">{missing.length}</span>
              </div>
              <div className="mb-1.5 text-[12px] leading-snug text-muted">
                {t('O jogo procura estes controles e pode fechar com erro sem eles. Depois de adicionar, o editor verifica de novo e conserta também o que aparecer: uma janela em que eles não couberem é trocada pela atual, com a arte desta UI.')}
              </div>
              <div className="rounded-md border border-border bg-card">
                {missing.map((item) => (
                  <label key={item.file} className="flex items-center gap-2.5 border-b border-border/60 px-3 py-1.5 text-[12.5px] last:border-b-0">
                    <input type="checkbox" aria-label={item.file} checked={controls.has(item.file)} onChange={() => toggleControls(item.file)} />
                    <span className="min-w-0 flex-1 truncate text-text">
                      {item.file}
                      <span className="ml-2 font-mono text-[11px] text-muted">
                        {item.ids.slice(0, 6).join(', ')}
                        {item.ids.length > 6 ? '…' : ''}
                      </span>
                    </span>
                  </label>
                ))}
              </div>
            </section>
          )}
          {groups.map(section)}
          {manual.length > 0 && (
            <details open={!groups.length && !missing.length} data-testid="ui-check-manual">
              <summary className="cursor-pointer font-semibold text-bright">
                {t('Precisa de ajuste à mão')} <span className="font-mono text-[11px] text-warning">{manualCount}</span>
              </summary>
              <div className="mt-2 space-y-3">{manual.map(section)}</div>
            </details>
          )}
        </div>
        {inherited > 0 && (
          <p className="text-[12px] leading-snug text-muted">
            {t('Outros {count} recortes fora da textura existem iguais na própria UI Violet, quase todos em telas antigas.', { count: inherited })}
          </p>
        )}
        <p className="text-[12px] leading-snug text-muted" data-testid="ui-check-family">
          {familyText(report)}
        </p>
      </div>
    </Modal>
  )
}

export function openUiCheckDialog(report: UiCheck): Promise<UiCheckChoice | null> {
  return new Promise((resolve) =>
    openDialog((close) => (
      <Check
        report={report}
        onDone={(choice) => {
          close()
          resolve(choice)
        }}
      />
    )),
  )
}
