// Abas de resolução da lista de XMLs: a UI principal e as janelas que têm outra versão numa tela.
// Cada versão é um arquivo em ui/<LxA>/ e vale da tela dela até a próxima (multi_resolution.pick_screen).
import { toast } from 'sonner'
import { errorText } from '../api'
import { openXml, refreshShell } from '../actions'
import { t, useT } from '../i18n'
import { parseSize, resolutionsApi, sameSize, sizeLabel, type Size, type VersionScope, type Versions } from '../resolutions/resolutionsApi'
import { saveBeforeProjectAction } from '../shell/saving'
import { message, prompt } from '../ui/dialogs'
import { Icon } from '../ui/Icon'
import { openMenuAt, type MenuItem } from '../ui/Menu'

const COMMON: Size[] = [[1366, 768], [1600, 900], [1920, 1080], [2560, 1080], [2560, 1440]]
const baseName = (path: string) => path.split(/[\\/]/).pop() ?? path
const keyLabel = (key: string) => key.replace(/x/i, ' × ')

/** "1600x900/BasicChar.xml" → ["1600x900", "BasicChar.xml"]; fora de uma pasta de resolução, [null, o caminho]. */
export function splitVersion(relative: string): [string | null, string] {
  const match = /^(\d{3,5}x\d{3,5})[\\/](.+)$/i.exec(relative)
  return match ? [match[1], match[2]] : [null, relative]
}

export async function createVersion(path: string, size: Size): Promise<void> {
  if (!(await saveBeforeProjectAction())) return
  try {
    const created = await resolutionsApi.createVersion(path, size)
    await refreshShell()
    await openXml(created)
    toast(t('{name} agora tem uma versão para {size}.', { name: baseName(path), size: sizeLabel(size) }), { duration: 9000 })
  } catch (error) {
    await message('error', t('Criar versão'), errorText(error))
  }
}

async function replaceVersion(path: string): Promise<void> {
  if (!(await saveBeforeProjectAction())) return
  try {
    const result = await resolutionsApi.replaceVersion(path)
    if (!result) return
    await refreshShell()
    await openXml(result.path)
    if (result.missing.length) {
      await message('warning', t('Trocar por outro XML…'), t('A versão foi trocada, mas o projeto não tem estas texturas: {list}. Arraste os arquivos para a janela do editor.', { list: result.missing.join(', ') }))
    } else if (result.brought.length) {
      toast(t('Versão trocada, com estas texturas: {list}. A anterior ficou no histórico.', { list: result.brought.join(', ') }), { duration: 9000 })
    } else {
      toast(t('Versão trocada. A anterior ficou no histórico.'))
    }
  } catch (error) {
    await message('error', t('Trocar por outro XML…'), errorText(error))
  }
}

/** "Vale em": só nesta tela, nela e nas maiores, nela e nas menores, ou até a próxima versão. */
export function scopeItems(path: string, key: string, current: VersionScope | null): MenuItem[] {
  const size = keyLabel(key)
  const item = (scope: VersionScope | null, label: string): MenuItem => ({
    label,
    checked: current === scope,
    onClick: async () => {
      try {
        await resolutionsApi.setScope(path, scope)
        await refreshShell()
      } catch (error) {
        await message('error', t('Vale em'), errorText(error))
      }
    },
  })
  return [
    item(null, t('Automático: até a próxima versão')),
    { separator: true },
    item('only', t('Só em {size}', { size })),
    item('up', t('{size} e todas as maiores', { size })),
    item('down', t('{size} e todas as menores', { size })),
  ]
}

/** As telas em que dá para criar uma versão desta janela. */
export function versionSizes(path: string, versions: Versions): MenuItem[] {
  const name = baseName(path).toLowerCase()
  const taken = versions.tabs
    .filter((tab) => tab.files.some((item) => splitVersion(item.file)[1].toLowerCase() === name))
    .map((tab) => tab.size)
  const free = (size: Size) => !sameSize(size, versions.base) && !taken.some((other) => sameSize(size, other))
  const item = (size: Size): MenuItem => ({ label: sizeLabel(size), onClick: () => void createVersion(path, size) })
  const common = COMMON.filter(free)
  const others = versions.sizes.filter((size) => free(size) && !common.some((other) => sameSize(size, other)))
  return [
    ...common.map(item),
    { separator: true },
    { label: t('Outras do jogo'), disabled: !others.length, submenu: others.map(item) },
    {
      label: t('Personalizada…'),
      onClick: async () => {
        const typed = await prompt(t('Criar versão'), t('Largura × altura (ex.: 1366x768):'), '')
        if (!typed) return
        const size = parseSize(typed)
        if (size) await createVersion(path, size)
        else await message('warning', t('Criar versão'), t('Use o formato largura x altura, por exemplo 1366x768.'))
      },
    },
  ]
}

/** Itens do botão direito numa janela do projeto. */
export function versionItems(path: string, relative: string, versions: Versions | null): MenuItem[] {
  if (!versions) return []
  const [version, name] = splitVersion(relative)
  if (/[\\/]/.test(name)) return []
  const items: MenuItem[] = [
    { separator: true },
    { label: t('Criar versão para outra resolução'), icon: 'layout', submenu: versionSizes(path, versions) },
  ]
  if (version) {
    const scope = versions.tabs.flatMap((tab) => tab.files).find((item) => item.file.toLowerCase() === relative.replace(/\\/g, '/').toLowerCase())?.scope ?? null
    items.push({ label: t('Vale em'), icon: 'eye', submenu: scopeItems(path, version, scope) })
  }
  if (version) items.push({ label: t('Trocar por outro XML…'), icon: 'file-import', onClick: () => void replaceVersion(path) })
  return items
}

export function ResolutionTabs({ versions, tab, openPath, onTab }: {
  versions: Versions
  tab: string | null
  /** Caminho do XML aberto, para o botão +. */
  openPath: string | null
  onTab: (tab: string | null) => void
}) {
  const translate = useT()
  const button = (key: string | null, label: string, title: string, count?: number) => (
    <button
      key={key ?? 'main'}
      role="tab"
      aria-selected={tab === key}
      title={title}
      data-testid={`resolution-tab-${key ?? 'main'}`}
      onClick={() => onTab(key)}
      className={`flex h-7 shrink-0 items-center gap-1.5 border-b-2 px-2 text-[12px] whitespace-nowrap ${
        tab === key ? 'border-accent text-bright' : 'border-transparent text-muted hover:text-text'
      }`}
    >
      {label}
      {count != null && <span className="font-mono text-[10.5px] text-disabled">{count}</span>}
    </button>
  )
  const opened = openPath ? versions.tabs.flatMap((item) => item.files).find((item) => versionPath(openPath, item.file)) : undefined
  return (
    <div className="shrink-0 px-3 pb-2">
      <div className="flex items-center border-b border-border">
        <div role="tablist" aria-label={translate('Resoluções')} className="flex min-w-0 flex-1 overflow-x-auto">
          {button(null, sizeLabel(versions.base), translate('A principal: a resolução em que você edita a UI'))}
          {versions.tabs.map((item) =>
            button(item.key, keyLabel(item.key), translate('Só as janelas que têm uma versão para esta tela'), item.files.length))}
        </div>
        <button
          className="icon-button h-6 w-6 shrink-0"
          disabled={!openPath}
          title={translate('Criar outra versão da janela aberta')}
          aria-label={translate('Criar outra versão da janela aberta')}
          data-testid="resolution-tab-add"
          onClick={(event) => openPath && openMenuAt(event.currentTarget, [
            { label: translate('{name} em outra resolução:', { name: baseName(openPath) }), disabled: true },
            ...versionSizes(openPath, versions),
          ], true)}
        >
          <Icon name="plus" size={14} />
        </button>
      </div>
      {tab && (
        <p className="pt-1.5 text-[11.5px] leading-snug text-muted" data-testid="resolution-tab-hint" title={opened?.screens.map(keyLabel).join(', ')}>
          {!opened
            ? translate('Só estas janelas mudam aqui. As outras seguem a principal.')
            : opened.screens.length === 1
            ? translate('O jogo usa esta versão só em {first}.', { first: keyLabel(opened.screens[0]) })
            : translate('O jogo usa esta versão em {count} telas, de {first} a {last}.', {
                count: opened.screens.length, first: keyLabel(opened.screens[0] ?? tab), last: keyLabel(opened.screens.at(-1) ?? tab),
              })}
          {opened && openPath && (
            <button
              className="ml-1 text-accent-text hover:underline"
              data-testid="resolution-scope"
              onClick={(event) => openMenuAt(event.currentTarget, scopeItems(openPath, tab, opened.scope))}
            >
              {translate('Mudar')}
            </button>
          )}
        </p>
      )}
    </div>
  )
}

const versionPath = (path: string, relative: string) =>
  path.replace(/\//g, '\\').toLowerCase().endsWith(`\\${relative.replace(/\//g, '\\').toLowerCase()}`)
