// Arquivos soltos na janela com um projeto aberto: mostra o que muda antes de pôr no projeto.
import { t, useT } from '../i18n'
import { Modal, openDialog } from '../ui/dialogs'
import type { DropItem } from './toolsApi'

export type DropChoice = 'import' | 'open' | null

const useful = (item: DropItem) => item.state === 'new' || item.state === 'replace'

function stateLabel(item: DropItem): string {
  if (item.state === 'new') return t('Novo no projeto')
  if (item.state === 'replace') return t('Substitui o atual')
  if (item.state === 'same') return t('Igual ao do projeto')
  return t('Não dá para ler; fica de fora')
}

export function DropFiles({ project, items, onDone }: { project: string; items: DropItem[]; onDone: (choice: DropChoice) => void }) {
  useT()
  const count = items.filter(useful).length
  const xmls = items.some((item) => /\.xml$/i.test(item.name))
  return (
    <Modal
      title={t('Colocar no projeto')}
      width={520}
      onClose={() => onDone(null)}
      footer={
        <>
          <button className="btn" onClick={() => onDone(null)}>
            {t('Cancelar')}
          </button>
          {xmls && (
            <button className="btn" onClick={() => onDone('open')} title={t('Abre os XMLs sem mexer no projeto')}>
              {t('Só abrir')}
            </button>
          )}
          <button className="btn btn-primary" disabled={!count} onClick={() => onDone('import')}>
            {t('Colocar no projeto')}
          </button>
        </>
      }
    >
      <div className="space-y-3 text-[12.5px]" data-testid="drop-dialog">
        <p className="text-muted">
          {count
            ? t('Estes arquivos entram em {name}. A versão atual fica guardada em Versões do projeto.', { name: project })
            : t('Nenhum destes arquivos muda alguma coisa em {name}.', { name: project })}
        </p>
        <ul className="max-h-72 divide-y divide-border overflow-auto rounded-md border border-border">
          {items.map((item) => (
            <li key={item.path} className="px-3 py-2">
              <div className="flex items-baseline justify-between gap-3">
                <span className="truncate font-semibold text-bright">{item.name}</span>
                <span className={useful(item) ? 'shrink-0 text-accent-text' : 'shrink-0 text-muted'}>{stateLabel(item)}</span>
              </div>
              {item.size && item.current_size && item.size !== item.current_size && (
                <div className="mt-1 text-warning">
                  {t('Tamanho diferente: a do projeto tem {current} e esta tem {size}. Os recortes podem sair do lugar.', { current: item.current_size, size: item.size })}
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>
    </Modal>
  )
}

export function openDropDialog(project: string, items: DropItem[]): Promise<DropChoice> {
  return new Promise((resolve) => {
    const close = openDialog(() => (
      <DropFiles
        project={project}
        items={items}
        onDone={(choice) => {
          close()
          resolve(choice)
        }}
      />
    ))
  })
}
