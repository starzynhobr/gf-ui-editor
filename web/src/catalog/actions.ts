// Fluxos do catálogo: instalar, abrir para editar e atualizar (perguntas e avisos da casca).
import { publishToGame, withProgress } from '../actions'
import { errorText } from '../api'
import { call } from '../bridge'
import { t } from '../i18n'
import { setShell, showStatus } from '../store'
import { confirmDiscard } from '../shell/saving'
import { ask, confirm, message } from '../ui/dialogs'
import { catalogApi, isError, type CatalogError, type LayoutId, type PackageSummary, type Variant } from './catalogApi'
import { closeCatalog } from './index'
import { errorMessage, LANGUAGE_NAMES } from './labels'

async function showError(title: string, result: Parameters<typeof errorMessage>[0]) {
  await message('error', title, errorMessage(result), result.message || result.detail || undefined)
}

/** Kit de textos de outro idioma: não instala por cima do idioma do jogo. */
export function languageBlocked(item: Pick<PackageSummary, 'type' | 'language'>, gameLanguage: string | null): boolean {
  return item.type === 'texts' && !!item.language && !!gameLanguage && item.language !== gameLanguage
}

/** A variante da família no idioma pedido, se houver. */
export function variantFor(variants: Variant[] | undefined, language: string | null | undefined): Variant | null {
  if (!variants || !language) return null
  return variants.find((variant) => variant.language === language) ?? null
}

/** Instala outra variante da família (ex.: a do idioma do launcher), lendo o detalhe dela antes. */
export async function installVariant(id: string): Promise<boolean> {
  let detail
  try {
    detail = await catalogApi.detail(id)
  } catch (error) {
    await message('error', t('Falha ao instalar'), t('Não foi possível instalar o pacote.\n\n{error}', { error: errorText(error) }))
    return false
  }
  if (isError(detail)) {
    await showError(t('Falha ao instalar'), detail)
    return false
  }
  return installPackage(detail, 'install')
}

/** Pacote de ícones: grava só os ícones na pasta UI/skillicon do jogo (sem projeto, sem F5). */
async function installIcons(item: PackageSummary): Promise<boolean> {
  const yes = await confirm(
    t('Instalar "{name}"?', { name: item.name }),
    t(
      'Os ícones do pacote são gravados na pasta UI/skillicon do jogo, por cima da UI em uso. A UI escolhida no launcher não muda e nenhum projeto é criado.\n\nPara desfazer, use Remover em Instalados.',
    ),
    { no: t('Cancelar'), yes: t('Instalar') },
  )
  if (!yes) return false
  let result
  try {
    result = await withProgress(t('Baixando e instalando…'), () => catalogApi.install(item.id, 'install'))
  } catch (error) {
    await message('error', t('Falha ao instalar'), t('Não foi possível instalar o pacote.\n\n{error}', { error: errorText(error) }))
    return false
  }
  if (isError(result)) {
    await showError(t('Falha ao instalar'), result)
    return false
  }
  showStatus(t('"{name}": {count} ícones de skill instalados.', { name: item.name, count: 'count' in result ? result.count : 0 }), 12)
  return true
}

/** Kit de textos: grava só os textos em data/Translate do jogo (sem projeto, sem mexer na UI). */
async function installTexts(item: PackageSummary): Promise<boolean> {
  const yes = await confirm(
    t('Instalar "{name}"?', { name: item.name }),
    t(
      'Os textos do kit são gravados nos arquivos de data/Translate do jogo. A UI não muda e nenhum projeto é criado.\n\nSe uma atualização do jogo desfizer o kit, use Reaplicar em Instalados (o F5 de um projeto também reaplica). Para desfazer, use Remover.',
    ),
    { no: t('Cancelar'), yes: t('Instalar') },
  )
  if (!yes) return false
  let result
  try {
    result = await withProgress(t('Baixando e instalando…'), () => catalogApi.install(item.id, 'install'))
  } catch (error) {
    await message('error', t('Falha ao instalar'), t('Não foi possível instalar o pacote.\n\n{error}', { error: errorText(error) }))
    return false
  }
  if (isError(result)) {
    await showError(t('Falha ao instalar'), result)
    return false
  }
  if ('texts' in result) {
    void call('texts_reload')
    showStatus(t('"{name}": {count} textos instalados no jogo.', { name: item.name, count: result.count }), 12)
    if (result.text_warnings.length) await textWarnings(result.text_warnings)
  }
  return true
}

async function textWarnings(items: string[]) {
  await message(
    'warning',
    t('Textos não aplicados'),
    t('Estes textos editados não existem mais no jogo (a atualização pode ter mudado os arquivos):\n\n{items}', { items: items.join('\n') }),
  )
}

/** Tira um kit de textos: cada texto volta ao que o jogo tinha (ou ao de outro kit). */
export async function removeTexts(id: string, name: string): Promise<boolean> {
  const yes = await confirm(
    t('Remover "{name}"?', { name }),
    t('Os textos deste kit saem dos arquivos de data/Translate do jogo e voltam a ser os que estavam antes.'),
    { no: t('Cancelar'), yes: t('Remover') },
  )
  if (!yes) return false
  const result = await catalogApi.removeTexts(id)
  if (isError(result)) {
    await showError(t('Falha ao remover'), result)
    return false
  }
  void call('texts_reload')
  showStatus(t('"{name}" removido.', { name }), 8)
  return true
}

/** Grava de novo os kits de textos que uma atualização do jogo desfez. */
export async function reapplyTexts(): Promise<boolean> {
  const result = await catalogApi.reapplyTexts()
  if (isError(result)) {
    await showError(t('Falha ao reaplicar'), result)
    return false
  }
  void call('texts_reload')
  showStatus(t('{count} textos dos kits gravados de novo no jogo.', { count: result.count }), 8)
  return true
}

/** Tira um pacote de ícones: cada ícone volta ao que o jogo tinha (ou ao de outro pacote). */
export async function removeIcons(id: string, name: string): Promise<boolean> {
  const yes = await confirm(
    t('Remover "{name}"?', { name }),
    t('Os ícones deste pacote saem da pasta UI/skillicon do jogo e voltam a ser os que estavam antes.'),
    { no: t('Cancelar'), yes: t('Remover') },
  )
  if (!yes) return false
  const result = await catalogApi.removeIcons(id)
  if (isError(result)) {
    await showError(t('Falha ao remover'), result)
    return false
  }
  showStatus(t('"{name}" removido.', { name }), 8)
  return true
}

export async function installPackage(item: PackageSummary, mode: 'install' | 'edit'): Promise<boolean> {
  if (item.type === 'icons') return mode === 'install' ? installIcons(item) : false
  if (item.type === 'texts') return mode === 'install' ? installTexts(item) : false
  const yes = await confirm(
    mode === 'install' ? t('Instalar "{name}"?', { name: item.name }) : t('Abrir "{name}" para editar?', { name: item.name }),
    mode === 'install'
      ? t(
          'O editor cria um projeto a partir da UI oficial, aplica o pacote por cima e envia para o jogo (UICustom, pasta UI e launcher).\n\nO que outra UI tinha mudado na pasta UI volta ao oficial antes, para os dois não se misturarem.',
        )
      : t('O editor cria um projeto a partir da UI oficial com o pacote por cima. Nada é enviado ao jogo até você apertar F5.'),
    { no: t('Cancelar'), yes: mode === 'install' ? t('Instalar') : t('Abrir para editar') },
  )
  if (!yes || !(await confirmDiscard())) return false
  let result
  try {
    result = await withProgress(mode === 'install' ? t('Baixando e instalando…') : t('Baixando…'), () => catalogApi.install(item.id, mode))
  } catch (error) {
    await message('error', t('Falha ao instalar'), t('Não foi possível instalar o pacote.\n\n{error}', { error: errorText(error) }))
    return false
  }
  if (isError(result)) {
    await showError(t('Falha ao instalar'), result)
    return false
  }
  if ('icons' in result || 'texts' in result) return true
  setShell(result.state, { view: 'workspace' })
  closeCatalog()
  if (result.texts_changed) void call('texts_reload')
  showStatus(
    result.published
      ? t('"{name}" instalado e enviado ao jogo.', { name: result.name })
      : t('Projeto "{name}" criado a partir do catálogo.', { name: result.name }),
    12,
  )
  if (result.missing_count) {
    await message(
      'warning',
      t('UI oficial incompleta'),
      t(
        '{count} arquivo(s) oficiais não tinham cópia guardada e não puderam ser restaurados. Se outra UI mudou estes arquivos, eles continuam como ela deixou:\n\n{items}',
        { count: result.missing_count, items: result.missing_official.join('\n') },
      ),
    )
  }
  if (result.text_warnings.length) {
    await message(
      'warning',
      t('Textos não aplicados'),
      t('Estes textos editados não existem mais no jogo (a atualização pode ter mudado os arquivos):\n\n{items}', {
        items: result.text_warnings.join('\n'),
      }),
    )
  }
  if (result.select_in_launcher) {
    await message(
      'info',
      t('Selecione a UI no launcher'),
      t(
        'Os arquivos foram publicados, mas o launcher está aberto com outra UI selecionada.\n\nAntes de clicar em Jogar, escolha "{name}" na lista de UIs do launcher (ou feche e abra o launcher). Senão ele reaplica a UI anterior por cima do seu teste.',
        { name: result.custom_name },
      ),
    )
  }
  return true
}

export async function updateInstalled(root: string, name: string, version: string): Promise<boolean> {
  const icons = root.startsWith('icons:') // pacote de ícones: sem projeto
  const texts = root.startsWith('texts:') // kit de textos: sem projeto
  const yes = await confirm(
    t('Atualizar "{name}" para {version}?', { name, version }),
    icons
      ? t('Os ícones da versão nova são gravados na pasta UI/skillicon do jogo; os que saíram do pacote voltam a ser os de antes.')
      : texts
        ? t('Os textos da versão nova são gravados em data/Translate do jogo; os que saíram do kit voltam a ser os de antes.')
        : t('Uma versão do projeto é guardada antes (Versões), para dar para voltar.'),
    { no: t('Cancelar'), yes: t('Atualizar') },
  )
  if (!yes || (!icons && !texts && !(await confirmDiscard()))) return false
  const run = (force: boolean) =>
    withProgress(t('Baixando e atualizando…'), () => catalogApi.update(root, force)).catch(
      (error): CatalogError => ({ error: 'exception', message: errorText(error) }),
    )
  let result = await run(false)
  if (isError(result) && result.error === 'local_changes') {
    const files = (result.details?.files as string[] | undefined) ?? []
    const { choice } = await ask({
      tone: 'warning',
      title: t('Você mudou este projeto'),
      text: t('Estas mudanças feitas depois de instalar serão substituídas pela versão nova (a versão atual fica guardada em Versões):\n\n{items}', {
        items: files.slice(0, 12).join('\n') + (files.length > 12 ? '\n…' : ''),
      }),
      choices: [
        { id: 'no', label: t('Cancelar') },
        { id: 'yes', label: t('Atualizar mesmo assim'), kind: 'primary' },
      ],
    })
    if (choice !== 'yes') return false
    result = await run(true)
  }
  if (isError(result)) {
    if (result.error === 'exception') await message('error', t('Falha ao atualizar'), result.message ?? '')
    else await showError(t('Falha ao atualizar'), result)
    return false
  }
  setShell(result.state)
  showStatus(t('Atualizado para {version}.', { version: result.version }), 12)
  return true
}

/** Atualizar todas: pergunta uma vez. Projeto editado depois de instalar fica de fora, a não ser que a pessoa mande. */
export async function updateAllInstalled(rows: { root: string; name: string; version: string }[]): Promise<boolean> {
  const list = (items: string[]) => items.slice(0, 12).join('\n') + (items.length > 12 ? '\n…' : '')
  const yes = await confirm(
    t('Atualizar {count} UIs?', { count: rows.length }),
    `${t('Uma versão de cada projeto é guardada antes (Versões), para dar para voltar.')}\n\n${list(rows.map((row) => `${row.name} → ${row.version}`))}`,
    { no: t('Cancelar'), yes: t('Atualizar todas') },
  )
  if (!yes || !(await confirmDiscard())) return false
  let done = 0
  const failed: string[] = []
  const run = async (items: typeof rows, force: boolean) => {
    const edited: typeof rows = []
    for (const [index, row] of items.entries()) {
      const label = t('Atualizando {index} de {total}: {name}…', { index: index + 1, total: items.length, name: row.name })
      const result = await withProgress(label, () => catalogApi.update(row.root, force)).catch(
        (error): CatalogError => ({ error: 'exception', message: errorText(error) }),
      )
      if (!isError(result)) {
        done += 1
        setShell(result.state)
      } else if (result.error === 'local_changes' && !force) edited.push(row)
      else failed.push(row.name)
    }
    return edited
  }
  const edited = await run(rows, false)
  if (edited.length) {
    const { choice } = await ask({
      tone: 'warning',
      title: t('Você mudou estes projetos'),
      text: t('Suas mudanças neles seriam substituídas pela versão nova (a versão atual fica guardada em Versões):\n\n{items}', {
        items: list(edited.map((row) => row.name)),
      }),
      choices: [
        { id: 'no', label: t('Deixar como estão') },
        { id: 'yes', label: t('Atualizar mesmo assim'), kind: 'primary' },
      ],
    })
    if (choice === 'yes') await run(edited, true)
  }
  if (failed.length) await message('error', t('Falha ao atualizar'), t('Estas UIs não foram atualizadas. Tente de novo uma por uma:\n\n{items}', { items: list(failed) }))
  if (done) showStatus(t('{count} UIs atualizadas.', { count: done }), 12)
  return done > 0
}

export function languageName(code: string | null | undefined): string {
  return code ? (LANGUAGE_NAMES[code] ?? code) : ''
}

/** Leva uma peça do catálogo ao projeto aberto, pela tela do Importar componentes. */
export function usePiece(item: Pick<PackageSummary, 'id' | 'name' | 'type' | 'author' | 'pieces'>, packageId = item.id): void {
  if (!item.pieces?.length) return
  closeCatalog()
  void import('../project/flows').then(({ openComponents }) =>
    openComponents({ id: packageId, name: item.name, type: item.type, author: item.author.name, kinds: item.pieces ?? [] }),
  )
}

/** Troca HP e MP de lugar no mesmo projeto e o manda para o jogo. `packageId`: de onde baixar a outra placa. */
export async function switchPlates(root: string, layout: LayoutId, packageId?: string): Promise<boolean> {
  const title = layout === 'bottom' ? t('Trocar para HP e MP embaixo') : t('Trocar para HP e MP em cima')
  const yes = await confirm(
    title,
    t('Só a placa de HP e MP muda; o resto do projeto continua como está. A placa de agora fica guardada no projeto, para você trocar de volta quando quiser.'),
    { no: t('Cancelar'), yes: t('Trocar') },
  )
  if (!yes || !(await confirmDiscard())) return false
  let result
  try {
    result = await withProgress(t('Trocando a placa…'), () => catalogApi.switchLayout(root, layout, packageId))
  } catch (error) {
    await message('error', title, errorText(error))
    return false
  }
  if (isError(result)) {
    await showError(title, result)
    return false
  }
  setShell(result.state, { view: 'workspace' })
  closeCatalog()
  const { choice } = await ask({
    title,
    text: layout === 'bottom' ? t('"{name}" está com HP e MP embaixo.', { name: result.name }) : t('"{name}" está com HP e MP em cima.', { name: result.name }),
    choices: [
      { id: 'close', label: t('Fechar') },
      { id: 'send', label: t('Enviar para o jogo'), kind: 'primary' },
    ],
  })
  if (choice === 'send') await publishToGame()
  return true
}
