// Catálogo sem janela: a ponte (catalogApi) é falsa. Confere texto puro, imagens só da base,
// bloqueio de kit em outro idioma e o fluxo de instalar.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearExplore, expireExplore } from './exploreCache'
import type { CatalogState, PackageDetail, PackageSummary, SubmitInfo } from './catalogApi'

const BASE = 'https://catalog.example'
const state: CatalogState = {
  base: BASE, files_base: `${BASE}/v1/files/`, logged_in: false, user: null, game_language: 'pt', has_game: true,
}

const summary = (overrides: Partial<PackageSummary> = {}): PackageSummary => ({
  id: 'pkg_ui',
  slug: 'ui',
  name: 'UI Roxa',
  type: 'partial',
  badges: ['approved'],
  author: { id: 'usr_1', name: 'Autora', avatar_url: null },
  summary: 'Resumo <img src=x onerror=alert(1)>',
  language: null,
  version: '1.0.0',
  cover_url: `${BASE}/v1/files/cover.png`,
  changes: { xml: 2, dds: 1, texts: 0 },
  stats: { downloads: 3, downloads_30d: 1, likes: 0 },
  updated_at: '2026-12-01T00:00:00Z',
  installed: [],
  ...overrides,
})

const detail = (overrides: Partial<PackageDetail> = {}): PackageDetail & { installed: [] } => ({
  ...summary(),
  description: 'Linha 1\n<b>negrito</b> [link](https://evil.example)',
  screenshots: ['https://evil.example/v1/files/x.png'],
  files: { xml: ['Bank.xml'], dds: ['ui.dds'], texts: {} },
  game: { ui_list_crc: null, texts_list_crc: null },
  based_on: null,
  allows_derivatives: true,
  download: { version: '1.0.0', sha256: 'a'.repeat(64), size: 10 },
  installed: [],
  ...overrides,
} as PackageDetail & { installed: [] })

const fake = vi.hoisted(() => ({
  state: vi.fn(),
  list: vi.fn(),
  detail: vi.fn(),
  install: vi.fn(),
  installed: vi.fn(),
  update: vi.fn(),
  like: vi.fn(),
  report: vi.fn(),
  myPackages: vi.fn(),
  variantParents: vi.fn(),
  visibility: vi.fn(),
  submitInfo: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
  coverScenes: vi.fn(),
  removeScreenshot: vi.fn(),
}))

vi.mock('./catalogApi', async (original) => ({ ...(await original<typeof import('./catalogApi')>()), catalogApi: fake }))
vi.mock('../shell/saving', () => ({ confirmDiscard: vi.fn(async () => true) }))

const { default: CatalogHost } = await import('./CatalogHost')
const { openCatalog, closeCatalog, useCatalog, useSubmitDraft, discardDraft } = await import('./index')
const { catalogImage } = await import('./catalogApi')
const { errorMessage } = await import('./labels')
const { DialogHost, resetDialogs } = await import('../ui/dialogs')
const { useShell } = await import('../store')
const { default: StatusBar } = await import('../shell/StatusBar')
const { refreshCatalogVisibility } = await import('./index')

beforeEach(() => {
  clearExplore()
  fake.state.mockResolvedValue(state)
  fake.list.mockResolvedValue({ items: [summary(), summary({ id: 'pkg_en', name: 'Kit EN', type: 'texts', language: 'en' })], next: null })
  fake.detail.mockResolvedValue(detail())
  fake.myPackages.mockResolvedValue({ items: [] })
  fake.variantParents.mockResolvedValue({ items: [] })
  fake.coverScenes.mockResolvedValue([])
  fake.logout.mockResolvedValue(undefined)
  useCatalog.setState({ open: false, tab: 'explore', detail: null, state: null, visible: true })
  discardDraft()
})

const submitInfo = (overrides: Partial<SubmitInfo> = {}): SubmitInfo => ({
  name: 'Projeto', xml: ['BasicChar.xml', 'ShortcutBar.xml'], dds: ['ui.dds'], skipped: [], texts: 0, text_sample: null,
  text_files: {}, text_samples: [], cover_files: ['BasicChar.xml', 'Target.xml', 'ShortcutBar.xml'],
  cover_suggestions: ['BasicChar.xml', 'Target.xml'], cover_default: ['BasicChar.xml'], game_language: 'pt', origin: null,
  cover_size: [1280, 768],
  ...overrides,
})

function openSubmit(info: SubmitInfo = submitInfo()) {
  const user = { id: 'usr_1', name: 'Starzynho', avatar_url: null, role: 'user' as const }
  fake.state.mockResolvedValue({ ...state, logged_in: true, user })
  fake.submitInfo.mockResolvedValue(info)
  useShell.setState({ shell: { project: { root: 'C:/p' } } as never })
  useCatalog.setState({ open: true, tab: 'submit', detail: null, state: { ...state, logged_in: true, user } })
  return render(<><CatalogHost /><DialogHost /></>)
}

const question = () => screen.getAllByRole('dialog').find((node) => node.getAttribute('data-testid') !== 'catalog')!
const summaryField = async () => (await screen.findByText('Resumo')).parentElement!.querySelector('input')!

afterEach(() => {
  closeCatalog()
  resetDialogs()
  cleanup()
  vi.clearAllMocks()
})

describe('catálogo', () => {
  it('só aceita imagens da base do catálogo', () => {
    expect(catalogImage(`${BASE}/v1/files/a.png`, state.files_base)).toBe(`${BASE}/v1/files/a.png`)
    expect(catalogImage('https://evil.example/v1/files/a.png', state.files_base)).toBeNull()
    expect(catalogImage(`${BASE}/v1/files/../admin`, state.files_base)).toBeNull()
    expect(catalogImage('javascript:alert(1)', state.files_base)).toBeNull()
    expect(catalogImage(`${BASE}/v1/files/a.png" onerror="x`, state.files_base)).toBeNull()
  })

  it('mostra a lista com texto puro e marca kit de outro idioma', async () => {
    openCatalog('explore')
    render(<CatalogHost />)
    await waitFor(() => expect(screen.getAllByTestId('catalog-card')).toHaveLength(2))
    // O resumo aparece como texto; nenhuma tag do servidor vira elemento.
    expect(screen.getAllByText('Resumo <img src=x onerror=alert(1)>', { exact: false })).toHaveLength(2)
    expect(document.querySelector('img[src="x"]')).toBeNull()
    expect(screen.getByText('Outro idioma')).toBeTruthy()
    const covers = [...document.querySelectorAll('.gf-catalog-cover')] as HTMLImageElement[]
    expect(covers.every((img) => img.src.startsWith(`${BASE}/v1/files/`))).toBe(true)
  })

  it('reabrir mostra a lista guardada sem baixar de novo, até algo mudar', async () => {
    const open = async (cards: number) => {
      openCatalog('explore')
      const view = render(<CatalogHost />)
      await waitFor(() => expect(screen.getAllByTestId('catalog-card')).toHaveLength(cards))
      await new Promise((done) => setTimeout(done, 20))
      return () => {
        closeCatalog()
        view.unmount()
      }
    }
    ;(await open(2))()
    expect(fake.list).toHaveBeenCalledTimes(1)
    ;(await open(2))()
    expect(fake.list).toHaveBeenCalledTimes(1)
    // Algo mudou e a internet caiu: a lista guardada continua na tela, sem erro.
    expireExplore()
    fake.list.mockResolvedValueOnce({ error: 'offline', message: 'offline' })
    const close = await open(2)
    expect(fake.list).toHaveBeenCalledTimes(2)
    expect(screen.queryByRole('alert')).toBeNull()
    close()
    fake.list.mockResolvedValueOnce({ items: [summary()], next: null })
    ;(await open(1))()
    expect(fake.list).toHaveBeenCalledTimes(3)
  })

  it('detalhe: descrição como texto, capturas de fora ignoradas e instalar', async () => {
    const shellState = { version: '0', language: 'pt_BR', ui_mode: 'web', project: null, open_path: null, loose_dir: null, pending: 0, publish_confirmed: true, publish_on_save: false }
    fake.install.mockResolvedValue({
      ok: true, root: 'C:/p', name: 'UI Roxa', published: true, copied: 2, texts_changed: 0, missing_official: [], missing_count: 0,
      text_warnings: [], select_in_launcher: false, custom_name: 'UI-Roxa', state: shellState,
    })
    useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_ui' })
    render(<><CatalogHost /><DialogHost /></>)
    await waitFor(() => expect(screen.getByTestId('catalog-detail').textContent).toContain('negrito'))
    expect(document.querySelector('.gf-catalog-description b')).toBeNull()
    expect(screen.getByText(/<b>negrito<\/b>/)).toBeTruthy()
    expect(document.querySelector('a[href^="https://evil"]')).toBeNull()
    expect(document.querySelector('img[src^="https://evil"]')).toBeNull()
    fireEvent.click(screen.getByTestId('catalog-install'))
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Instalar' })).toHaveLength(2))
    const question = screen.getAllByRole('dialog').find((node) => node.getAttribute('data-testid') !== 'catalog')!
    fireEvent.click(within(question).getByRole('button', { name: 'Instalar' }))
    await waitFor(() => expect(fake.install).toHaveBeenCalledWith('pkg_ui', 'install'))
    await waitFor(() => expect(useCatalog.getState().open).toBe(false))
    expect(useShell.getState().view).toBe('workspace')
  })

  it('duas versões: a fotinha escolhida é a que instala', async () => {
    fake.install.mockResolvedValue({ error: 'offline', message: 'offline' })
    fake.detail.mockResolvedValue(detail({
      layout: 'top',
      layouts: [
        { layout: 'top', id: 'pkg_ui', version: '1.0.0', cover_url: null },
        { layout: 'bottom', id: 'pkg_low', version: '1.0.0', cover_url: null },
      ],
    }))
    useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_ui' })
    render(<><CatalogHost /><DialogHost /></>)
    const picker = await screen.findByTestId('catalog-layouts')
    expect(within(picker).getByText('HP e MP em cima').getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(within(picker).getByText('HP e MP embaixo'))
    fireEvent.click(screen.getByTestId('catalog-install'))
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Instalar' })).toHaveLength(2))
    const question = screen.getAllByRole('dialog').find((node) => node.getAttribute('data-testid') !== 'catalog')!
    fireEvent.click(within(question).getByRole('button', { name: 'Instalar' }))
    await waitFor(() => expect(fake.install).toHaveBeenCalledWith('pkg_low', 'install'))
  })

  it('kit de outro idioma não instala', async () => {
    fake.detail.mockResolvedValue(detail({ id: 'pkg_en', type: 'texts', language: 'en' }))
    useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_en' })
    render(<CatalogHost />)
    await waitFor(() => expect((screen.getByTestId('catalog-install') as HTMLButtonElement).disabled).toBe(true))
    expect(screen.getAllByText(/Troque o idioma no launcher/).length).toBeGreaterThan(0)
  })

  it('instalados: atualização e removido do catálogo', async () => {
    fake.installed.mockResolvedValue({
      offline: false,
      items: [
        { root: 'C:/a', project: 'A', package_id: 'pkg_a', name: 'A', version: '1.0.0', type: 'ui', language: null, installed_at: null, sent: true, update: { version: '1.1.0' }, removed: false },
        { root: 'C:/b', project: 'B', package_id: 'pkg_b', name: 'B', version: '1.0.0', type: 'ui', language: null, installed_at: null, sent: true, update: null, removed: true },
      ],
    })
    useCatalog.setState({ open: true, tab: 'installed', detail: null })
    render(<CatalogHost />)
    await waitFor(() => expect(screen.getAllByTestId('catalog-installed-row')).toHaveLength(2))
    expect(screen.getByTestId('catalog-update').textContent).toContain('1.1.0')
    expect(screen.getByText(/Removido do catálogo/)).toBeTruthy()
  })

  it('enviar pede login do Discord', async () => {
    fake.login.mockResolvedValue({ status: 'pending' })
    useCatalog.setState({ open: true, tab: 'submit', detail: null })
    render(<CatalogHost />)
    fireEvent.click(await screen.findByTestId('catalog-login-button'))
    expect(fake.login).toHaveBeenCalled()
    expect(screen.getByText(/Esperando o login/)).toBeTruthy()
  })

  it('envio: ajuda do tipo, janelas da capa e rascunho que sobrevive a trocar de aba', async () => {
    openSubmit()
    const summaryInput = await summaryField()
    expect(screen.getByTestId('catalog-type-help').textContent).toContain('A interface inteira do projeto')
    expect(screen.queryByTestId('catalog-partial-files')).toBeNull()
    fireEvent.change(document.querySelector('select[aria-label="Tipo"]')!, { target: { value: 'partial' } })
    expect(screen.getByTestId('catalog-type-help').textContent).toContain('Poucas janelas ou texturas')
    // Sugestões no topo; marcadas de início só as do padrão.
    const boxes = within(screen.getByTestId('catalog-cover-files')).getAllByRole('checkbox') as HTMLInputElement[]
    expect(boxes.map((box) => box.checked)).toEqual([true, false, false])
    await waitFor(() => expect(fake.coverScenes).toHaveBeenCalledWith(['BasicChar.xml']))
    fireEvent.click(boxes[1])
    await waitFor(() => expect(fake.coverScenes).toHaveBeenLastCalledWith(['BasicChar.xml', 'Target.xml']))
    // Ajuste parcial: escolher os arquivos muda o que vai no pacote.
    const partial = within(screen.getByTestId('catalog-partial-files')).getAllByRole('checkbox')
    fireEvent.click(partial[1])
    expect(screen.getByTestId('catalog-summary-box').textContent).toContain('1 XML, 1 texturas')
    fireEvent.change(summaryInput, { target: { value: 'Meu resumo' } })
    fireEvent.click(screen.getByTestId('catalog-tab-explore'))
    fireEvent.click(screen.getByTestId('catalog-tab-submit'))
    expect((await summaryField()).value).toBe('Meu resumo')
    expect((within(screen.getByTestId('catalog-cover-files')).getAllByRole('checkbox')[1] as HTMLInputElement).checked).toBe(true)
    expect(fake.submitInfo).toHaveBeenCalledTimes(1)
  })

  it('envio preenchido: clicar fora não fecha e fechar pergunta antes de descartar', async () => {
    openSubmit()
    fireEvent.change(await summaryField(), { target: { value: 'Algo' } })
    fireEvent.mouseDown(document.querySelector('.gf-catalog-overlay')!)
    expect(useCatalog.getState().open).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }))
    await waitFor(() => expect(question().textContent).toContain('Descartar o envio em andamento?'))
    fireEvent.click(within(question()).getByRole('button', { name: 'Continuar editando' }))
    await waitFor(() => expect(screen.getAllByRole('dialog')).toHaveLength(1))
    expect(useCatalog.getState().open).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }))
    await waitFor(() => expect(question()).toBeTruthy())
    fireEvent.click(within(question()).getByRole('button', { name: 'Descartar' }))
    await waitFor(() => expect(useCatalog.getState().open).toBe(false))
    expect(useSubmitDraft.getState().form).toBeNull()
  })

  it('sem nada preenchido, clicar fora fecha', async () => {
    openSubmit()
    await summaryField()
    fireEvent.mouseDown(document.querySelector('.gf-catalog-overlay')!)
    expect(useCatalog.getState().open).toBe(false)
  })

  it('kit de textos: escolher exemplos e ajuda do tipo', async () => {
    openSubmit(submitInfo({
      xml: [], dds: [], texts: 3, cover_files: [], cover_default: [], text_files: { 'T_Item.ini': 3 },
      text_samples: [
        { file: 'T_Item.ini', id: '1', before: 'Espada', after: 'Espada Longa' },
        { file: 'T_Item.ini', id: '2', before: 'Arco', after: 'Arco Curto' },
      ],
    }))
    await screen.findByTestId('catalog-sample-picker')
    expect(screen.getByTestId('catalog-type-help').textContent).toContain('Só textos do jogo')
    expect(screen.queryByTestId('catalog-cover-files')).toBeNull()
    const boxes = within(screen.getByTestId('catalog-sample-picker')).getAllByRole('checkbox') as HTMLInputElement[]
    expect(boxes.every((box) => box.checked)).toBe(true)
    fireEvent.click(boxes[0])
    expect(useSubmitDraft.getState().sampleKeys).toEqual(['T_Item.ini#2'])
  })

  it('sair da conta pede confirmação', async () => {
    openSubmit()
    fireEvent.click(await screen.findByTestId('catalog-logout'))
    await waitFor(() => expect(question().textContent).toContain('Você continua podendo instalar pacotes'))
    expect(fake.logout).not.toHaveBeenCalled()
    fireEvent.click(within(question()).getByRole('button', { name: 'Sair da conta' }))
    await waitFor(() => expect(fake.logout).toHaveBeenCalled())
    await waitFor(() => expect(useCatalog.getState().state?.logged_in).toBe(false))
  })

  it('detalhe de kit mostra o que muda (antes → depois)', async () => {
    fake.detail.mockResolvedValue(detail({
      id: 'pkg_kit', type: 'texts', language: 'pt',
      files: { xml: [], dds: [], texts: { 'T_Enchant.ini': 454 } },
      text_samples: [{ file: 'T_Enchant.ini', id: '15270', before: 'Velho <b>', after: 'Novo' }],
    }))
    useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_kit' })
    render(<CatalogHost />)
    const changes = await screen.findByTestId('catalog-text-changes')
    expect(changes.textContent).toContain('T_Enchant.ini · 454 textos')
    expect(changes.textContent).toContain('Velho <b>')
    expect(changes.textContent).toContain('Novo')
    expect(changes.querySelector('b')).toBeNull()
  })

  it('mensagens de erro', () => {
    expect(errorMessage({ error: 'language_mismatch', details: { kit: 'en', game: 'pt' } })).toContain('English')
    expect(errorMessage({ error: 'package_xml_doctype' })).toContain('xml_doctype')
    expect(errorMessage({ error: 'offline' })).toContain('conexão')
    const withDetail = errorMessage({ error: 'invalid', message: 'Campo obrigatório: summary.' })
    expect(withDetail).toContain('invalid — Campo obrigatório: summary')
    expect(withDetail.endsWith('..)')).toBe(false)
    expect(errorMessage({ error: 'invalid' })).toContain('(invalid)')
    expect(errorMessage({ error: 'invalid', message: 'invalid' })).not.toContain('invalid — invalid')
  })

  it('pills de tipo filtram na hora sem recarregar do servidor e mostram selo STZ Labs e data', async () => {
    fake.list.mockResolvedValue({
      items: [
        summary({ id: 'pkg_ui', name: 'UI Frost', type: 'ui', badges: ['approved', 'official'], updated_at: '2026-12-21T12:00:00Z' }),
        summary({ id: 'pkg_txt', name: 'Kit PT', type: 'texts', language: 'pt', updated_at: '2026-12-20T12:00:00Z' }),
      ],
      next: null,
    })
    openCatalog('explore')
    render(<CatalogHost />)
    await waitFor(() => expect(screen.getAllByTestId('catalog-card')).toHaveLength(2))
    expect(fake.list).toHaveBeenCalledTimes(1)
    expect(screen.getByText('STZ Labs')).toBeTruthy()
    expect(screen.queryByText('Oficial')).toBeNull()

    fireEvent.click(screen.getByTestId('catalog-pill-texts'))
    expect(screen.getAllByTestId('catalog-card')).toHaveLength(1)
    expect(screen.getByText('Kit PT')).toBeTruthy()
    expect(fake.list).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByTestId('catalog-pill-all'))
    expect(screen.getAllByTestId('catalog-card')).toHaveLength(2)
    expect(fake.list).toHaveBeenCalledTimes(1)
  })
})

describe('variantes por idioma', () => {
  const kit = (id: string, language: string, extra: Partial<PackageDetail> = {}) =>
    detail({
      id, type: 'texts', language, name: `Mesa ${language}`, family: 'pkg_pt', variant_count: 3,
      variants: [{ id: 'pkg_en', language: 'en' }, { id: 'pkg_fr', language: 'fr' }, { id: 'pkg_pt', language: 'pt' }],
      files: { xml: [], dds: [], texts: { 'T_Enchant.ini': 4 } },
      ...extra,
    })

  it('Explorar pede o idioma do jogo por padrão e "Todos os idiomas" tira o filtro', async () => {
    fake.list.mockResolvedValue({ items: [summary({ id: 'pkg_pt', type: 'texts', language: 'pt', variant_count: 4 })], next: null })
    openCatalog('explore')
    render(<CatalogHost />)
    await waitFor(() => expect(fake.list).toHaveBeenCalled())
    expect(fake.list.mock.calls[0][0]).toMatchObject({ lang: 'pt' })
    expect(fake.list).toHaveBeenCalledTimes(1) // espera o idioma do jogo: nenhuma busca sem ele
    expect((await screen.findByTestId('catalog-card-variants')).textContent).toContain('+3 idiomas')
    expect(screen.getByTestId('catalog-card').textContent).toContain('Português')
    fireEvent.click(screen.getByTestId('catalog-all-languages'))
    await waitFor(() => expect(fake.list).toHaveBeenCalledTimes(2))
    expect(fake.list.mock.calls[1][0].lang).toBeUndefined()
  })

  it('card sem variantes não mostra "+N idiomas"', async () => {
    openCatalog('explore')
    render(<CatalogHost />)
    await waitFor(() => expect(screen.getAllByTestId('catalog-card')).toHaveLength(2))
    expect(screen.queryByTestId('catalog-card-variants')).toBeNull()
  })

  it('detalhe: idiomas da família, atual destacado e o do jogo marcado; trocar abre a variante', async () => {
    fake.detail.mockImplementation(async (id: string) => kit(id, id.slice(4)))
    useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_pt' })
    render(<CatalogHost />)
    const picker = await screen.findByTestId('catalog-variants')
    const buttons = within(picker).getAllByTestId('catalog-variant')
    expect(buttons.map((button) => button.textContent)).toEqual(['en', 'fr', 'pt'])
    const pt = buttons.find((button) => button.dataset.language === 'pt')!
    expect(pt.getAttribute('aria-pressed')).toBe('true')
    expect(pt.querySelector('.gf-catalog-variant-game')).toBeTruthy()
    fireEvent.click(buttons.find((button) => button.dataset.language === 'en')!)
    expect(useCatalog.getState().detail).toBe('pkg_en')
    await waitFor(() => expect(fake.detail).toHaveBeenLastCalledWith('pkg_en'))
    await waitFor(() => expect(screen.getByText('Mesa en')).toBeTruthy())
    expect((screen.getByTestId('catalog-install') as HTMLButtonElement).disabled).toBe(true)
  })

  it('kit de outro idioma explica e instala a variante do idioma do launcher', async () => {
    const shellState = { version: '0', language: 'pt_BR', ui_mode: 'web', project: null, open_path: null, loose_dir: null, pending: 0, publish_confirmed: true, publish_on_save: false }
    fake.detail.mockImplementation(async (id: string) => kit(id, id.slice(4)))
    fake.install.mockResolvedValue({
      ok: true, root: 'C:/p', name: 'Mesa pt', published: true, copied: 0, texts_changed: 4, missing_official: [], missing_count: 0,
      text_warnings: [], select_in_launcher: false, custom_name: 'Mesa', state: shellState,
    })
    useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_en' })
    render(<><CatalogHost /><DialogHost /></>)
    const note = await screen.findByTestId('catalog-language-note')
    expect(note.textContent).toContain('Este kit é em English e o launcher está em Português')
    const button = within(note).getByTestId('catalog-install-variant')
    expect(button.textContent).toContain('Instalar a versão em Português')
    fireEvent.click(button)
    await waitFor(() => expect(question().textContent).toContain('Instalar "Mesa pt"?'))
    fireEvent.click(within(question()).getByRole('button', { name: 'Instalar' }))
    await waitFor(() => expect(fake.install).toHaveBeenCalledWith('pkg_pt', 'install'))
  })

  it('kit de outro idioma sem a variante certa pede para trocar o launcher', async () => {
    fake.detail.mockResolvedValue(kit('pkg_en', 'en', { variants: [{ id: 'pkg_en', language: 'en' }, { id: 'pkg_fr', language: 'fr' }] }))
    useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_en' })
    render(<CatalogHost />)
    const note = await screen.findByTestId('catalog-language-note')
    expect(note.textContent).toContain('ainda não há versão em Português')
    expect(within(note).queryByTestId('catalog-install-variant')).toBeNull()
  })

  it('instalados: kit de outro idioma oferece a variante do idioma atual', async () => {
    fake.installed.mockResolvedValue({
      offline: false,
      items: [
        { root: 'C:/k', project: 'Mesa', package_id: 'pkg_pt', name: 'Mesa', version: '1.0.0', type: 'texts', language: 'pt', installed_at: null, sent: true,
          update: null, removed: false, other_language: true, game_language: 'en', variant: { id: 'pkg_en', language: 'en' } },
        { root: 'C:/j', project: 'Outra', package_id: 'pkg_x', name: 'Outra', version: '1.0.0', type: 'texts', language: 'pt', installed_at: null, sent: true,
          update: null, removed: false, other_language: true, game_language: 'en', variant: null },
      ],
    })
    fake.detail.mockImplementation(async (id: string) => kit(id, id.slice(4)))
    useCatalog.setState({ open: true, tab: 'installed', detail: null })
    render(<><CatalogHost /><DialogHost /></>)
    await waitFor(() => expect(screen.getAllByTestId('catalog-other-language')).toHaveLength(2))
    const [first, second] = screen.getAllByTestId('catalog-installed-row')
    expect(within(first).getByTestId('catalog-other-language').textContent).toContain('ficam guardadas')
    expect(within(second).queryByTestId('catalog-install-variant')).toBeNull()
    const button = within(first).getByTestId('catalog-install-variant')
    expect(button.textContent).toContain('Instalar a versão em English')
    fireEvent.click(button)
    await waitFor(() => expect(fake.detail).toHaveBeenCalledWith('pkg_en'))
    await waitFor(() => expect(question().textContent).toContain('Instalar "Mesa en"?'))
  })

  it('enviar kit como variante de outro pacote meu', async () => {
    fake.variantParents.mockResolvedValue({ items: [{ id: 'pkg_mesa01', name: 'Mesa', language: 'pt', languages: ['en', 'pt'] }] })
    openSubmit(submitInfo({
      xml: [], dds: [], texts: 3, cover_files: [], cover_default: [], text_files: { 'T_Item.ini': 3 },
      text_samples: [{ file: 'T_Item.ini', id: '1', before: 'Espada', after: 'Espada Longa' }],
    }))
    const select = (await screen.findByTestId('catalog-variant-of')) as HTMLElement
    await waitFor(() => expect(fake.variantParents).toHaveBeenCalledWith('texts'))
    const element = select.tagName === 'SELECT' ? select : select.querySelector('select') ?? document.querySelector('select[aria-label="Variante de outro pacote meu"]')!
    await waitFor(() => expect(element.textContent).toContain('Mesa (en · pt)'))
    fireEvent.change(element, { target: { value: 'pkg_mesa01' } })
    expect(useSubmitDraft.getState().form?.variant_of).toBe('pkg_mesa01')
    // O kit é em pt (idioma do jogo) e a família já tem pt: avisa.
    await waitFor(() => expect(screen.getAllByText(/já tem a versão em Português/).length).toBeGreaterThan(0))
  })
})

describe('catálogo dormente', () => {
  it('sem a flag o ícone não aparece e nada abre o catálogo', async () => {
    fake.visibility.mockResolvedValue({ visible: false, remote: false, blocked: false, preview: false })
    useCatalog.setState({ visible: true })
    expect(await refreshCatalogVisibility()).toBe(false)
    render(<StatusBar />)
    expect(screen.queryByTestId('catalog-button')).toBeNull()
    openCatalog('explore')
    expect(useCatalog.getState().open).toBe(false)
    expect(fake.state).not.toHaveBeenCalled()
    expect(fake.list).not.toHaveBeenCalled()
  })

  it('com a flag remota ou a prévia a entrada aparece', async () => {
    for (const flags of [{ remote: true, preview: false }, { remote: false, preview: true }]) {
      fake.visibility.mockResolvedValue({ visible: true, blocked: false, ...flags })
      useCatalog.setState({ visible: false })
      expect(await refreshCatalogVisibility()).toBe(true)
      render(<StatusBar />)
      expect(await screen.findByTestId('catalog-button')).toBeTruthy()
      cleanup()
    }
  })

  it('desligado pelo manifesto fecha o catálogo aberto', async () => {
    fake.visibility.mockResolvedValue({ visible: false, remote: true, blocked: true, preview: true })
    useCatalog.setState({ visible: true, open: true, detail: 'pkg_x' })
    await refreshCatalogVisibility()
    expect(useCatalog.getState()).toMatchObject({ visible: false, open: false, detail: null })
  })
})
