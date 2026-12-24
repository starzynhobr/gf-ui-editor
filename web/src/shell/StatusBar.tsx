// Barra de status: chips (projeto → UICustom, arquivos ainda não enviados, UI oficial), a última mensagem
// e, no centro, a entrada do Catálogo de UIs.
import { toggleCatalog, useCatalog } from '../catalog'
import { useT } from '../i18n'
import { openOfficialReference } from '../project/flows'
import { useOfficial } from '../project/official'
import { useShell } from '../store'
import { isStandalone, shortPath } from '../doc/standalone'
import { Icon } from '../ui/Icon'

export default function StatusBar() {
  const t = useT()
  const shell = useShell((state) => state.shell)
  const status = useShell((state) => state.status)
  const official = useOfficial((state) => state.status)
  const catalogVisible = useCatalog((state) => state.visible)
  const catalogOpen = useCatalog((state) => state.open)
  const pending = shell?.pending ?? 0
  const showOfficial = Boolean(shell?.project?.game_dir && official?.has_list)
  return (
    <footer className="flex h-7 shrink-0 items-center gap-1 border-t border-border bg-chrome px-2" data-testid="statusbar">
      <div className="flex min-w-0 flex-1 basis-0 items-center gap-1 overflow-hidden">
      {shell?.project && <span className="chip">{t('{name} → UICustom', { name: shell.project.custom_name })}</span>}
      {isStandalone(shell) && (
        <span className="chip chip-standalone" title={shell?.open_path ?? ''} data-testid="standalone-status">
          {t('Avulso — {path}', { path: shortPath(shell!.open_path!) })}
        </span>
      )}
      {pending > 0 && (
        <span className="chip chip-warning">{t('{count} arquivo(s) ainda não publicados no jogo · F5', { count: pending })}</span>
      )}
      <span key={status?.id} className="status-flash selectable ml-1.5 min-w-0 flex-1 truncate text-[12px] text-muted" data-testid="status-message" title={status?.text}>
        {status?.text}
      </span>
      </div>
      {catalogVisible && (
        <button
          className="statusbar-catalog"
          onClick={toggleCatalog}
          aria-pressed={catalogOpen}
          data-testid="catalog-button"
        >
          <Icon name="package" size={14} />
          {t('Catálogo de UIs')}
        </button>
      )}
      <div className="flex flex-1 basis-0 items-center justify-end gap-1">
      {showOfficial && (
        <button
          className={`chip ${official?.ready ? '' : 'chip-warning'} hover:brightness-125`}
          data-testid="official-chip"
          onClick={() => void openOfficialReference()}
        >
          {official?.ready ? t('UI oficial: guardada') : t('UI oficial: não guardada · guardar')}
        </button>
      )}
      <span className="font-mono text-[11px] text-disabled">{shell?.version}</span>
      </div>
    </footer>
  )
}
