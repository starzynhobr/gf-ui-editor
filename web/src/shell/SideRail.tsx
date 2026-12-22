// Barrinha da esquerda: Arquivos XML, Texturas, Elementos, Textos (Ctrl+1..4) e, embaixo, separado
// das ferramentas de edição, o Catálogo de UIs (flutuante, com o acento num fundo suave; só com o
// manifesto remoto ou a prévia das Configurações ligando) e
// a engrenagem enxuta: Configurações… (idioma, tema e interface ficam lá), Como usar (F1), Novidades,
// Voltar para a clássica, Verificar atualizações e Sobre. Idioma e tema também saem pela paleta (Ctrl+K).
import { useT } from '../i18n'
import { useShell, type SidePage } from '../store'
import { openAbout } from './StzPill'
import { showPage } from '../actions'
import { openSettings } from '../settings/SettingsScreen'
import { checkForUpdates } from '../settings/updates'
import { openWhatsNew } from '../home/WhatsNewDialog'
import { backToClassic } from '../settings/interfaceSwitch'
import { openHowTo } from '../home/HowToDialog'
import { Icon } from '../ui/Icon'
import { openMenu } from '../ui/Menu'
import { toggleCatalog, useCatalog } from '../catalog'
import { toggleThemeStudio, useThemeStudio } from '../themes'

export default function SideRail() {
  const t = useT()
  const page = useShell((state) => state.page)
  const view = useShell((state) => state.view)
  const workspace = view === 'workspace'
  const catalogOpen = useCatalog((state) => state.open)
  const themeStudioOpen = useThemeStudio((state) => state.open)
  // Catálogo dormente: escondido até o manifesto remoto (enabled_features) ou a prévia local ligar.
  const catalogVisible = useCatalog((state) => state.visible)
  const buttons: [SidePage, string, string][] = [
    ['xml', 'file', t('Arquivos XML')],
    ['textures', 'image', t('Texturas')],
    ['elements', 'layers', t('Elementos')],
    ['texts', 'type', t('Textos')],
  ]

  const settings = (element: HTMLElement) => {
    const rect = element.getBoundingClientRect()
    openMenu({
      x: rect.right + 6,
      y: rect.top,
      items: [
        { label: t('Configurações…'), icon: 'settings', onClick: () => openSettings() },
        { label: t('Como usar'), icon: 'help', hint: 'F1', onClick: openHowTo },
        { separator: true },
        { label: t('Novidades desta versão'), icon: 'info', onClick: () => void openWhatsNew() },
        { label: t('Voltar para a clássica'), icon: 'undo', onClick: () => void backToClassic() },
        { label: t('Verificar atualizações…'), icon: 'sparkles', onClick: () => void checkForUpdates(true) },
        { separator: true },
        { label: t('Sobre o {name}…', { name: 'STZ GF UI' }), icon: 'info', onClick: openAbout },
      ],
    })
  }

  return (
    <nav data-gf-tip="right" className="flex w-12 shrink-0 flex-col items-center gap-1 border-r border-border bg-chrome py-2" data-testid="side-rail">
      {workspace &&
        buttons.map(([key, icon, label], index) => (
          <button
            key={key}
            className={`relative flex h-10 w-10 items-center justify-center rounded-lg transition-colors ${
              page === key ? 'bg-accent-soft text-accent-text' : 'text-icon hover:bg-hover hover:text-bright'
            }`}
            title={`${label} (Ctrl+${index + 1})`}
            aria-label={label}
            aria-pressed={page === key}
            onClick={() => showPage(key)}
          >
            {page === key && <span className="absolute top-2 bottom-2 left-[-4px] w-[3px] rounded-full bg-accent" />}
            <Icon name={icon} size={20} />
          </button>
        ))}
      <div className="flex-1" />
      <div className="my-1 h-px w-6 bg-border" aria-hidden="true" />
      {workspace && (
        <button
          className={`relative flex h-10 w-10 items-center justify-center rounded-lg transition-colors ${
            themeStudioOpen ? 'bg-accent-soft text-accent-text' : 'text-icon hover:bg-hover hover:text-bright'
          }`}
          title={t('Estúdio de Temas')}
          aria-label={t('Estúdio de Temas')}
          aria-pressed={themeStudioOpen}
          data-testid="theme-studio-button"
          onClick={toggleThemeStudio}
        >
          <Icon name="palette" size={20} />
        </button>
      )}
      {catalogVisible && (
      <button
        className={`relative flex h-10 w-10 items-center justify-center rounded-lg border transition-colors ${
          catalogOpen
            ? 'border-accent-border/70 bg-accent-soft text-accent-text'
            : 'border-accent-border/25 bg-accent-soft/50 text-accent-text hover:border-accent-border/60 hover:bg-accent-soft'
        }`}
        title={t('Catálogo de UIs')}
        aria-label={t('Catálogo de UIs')}
        aria-pressed={catalogOpen}
        data-testid="catalog-button"
        onClick={toggleCatalog}
      >
        <Icon name="package" size={20} />
      </button>
      )}
      <button className="icon-button h-10 w-10" data-testid="settings-button" title={t('Configurações')} aria-label={t('Configurações')} onClick={(event) => settings(event.currentTarget)}>
        <Icon name="settings" size={20} />
      </button>
    </nav>
  )
}
