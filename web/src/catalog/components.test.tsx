// Componentes no catálogo: aba, botão "Usar no meu projeto" e envio de uma peça só.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const fake = vi.hoisted(() => ({
  state: vi.fn(), list: vi.fn(), detail: vi.fn(), visibility: vi.fn(), myPackages: vi.fn(), variantParents: vi.fn(),
  submitProjects: vi.fn(), submitInfo: vi.fn(), coverScenes: vi.fn(), coverStudio: vi.fn(), componentCover: vi.fn(), submit: vi.fn(), install: vi.fn(), update: vi.fn(), switchLayout: vi.fn(),
}))
const openComponents = vi.hoisted(() => vi.fn(async () => undefined))
const openProject = vi.hoisted(() => vi.fn(async () => undefined))
vi.mock('../actions', async (original) => ({ ...(await original<typeof import('../actions')>()), openProject }))
vi.mock('./catalogApi', async (original) => ({ ...(await original<typeof import('./catalogApi')>()), catalogApi: fake }))
vi.mock('../project/flows', () => ({ openComponents }))
vi.mock('../ui/dialogs', () => ({ confirm: vi.fn(async () => true), message: vi.fn(async () => undefined) }))

const { default: CatalogHost } = await import('./CatalogHost')
const { default: SubmitTab } = await import('./SubmitTab')
const { closeCatalog, discardDraft, openCatalog, useCatalog } = await import('./index')
const { clearExplore } = await import('./exploreCache')
const { useShell } = await import('../store')

const BASE = 'https://catalog.example'
const state = { base: BASE, files_base: `${BASE}/v1/files/`, logged_in: true, user: { id: 'usr_9', name: 'Eu', avatar_url: null, role: 'user' as const }, game_language: 'pt', has_game: true }
const item = (extra: object) => ({
  id: 'pkg_ui', slug: 'ui', name: 'Navio', type: 'ui', badges: [], author: { id: 'usr_1', name: 'Autora', avatar_url: null }, summary: '', language: null,
  version: '1.0.0', cover_url: null, changes: { xml: 1, dds: 1, texts: 0 }, stats: { downloads: 0, downloads_30d: 0, likes: 0 }, updated_at: '2026-12-01T00:00:00Z', installed: [],
  component: null, pieces: ['plate', 'target'], ...extra,
})
const plate = item({ id: 'pkg_plate', name: 'Placa do navio', type: 'component', component: 'plate', pieces: ['plate'] })
const target = item({ id: 'pkg_target', name: 'Alvo do navio', type: 'component', component: 'target', pieces: ['target'] })
const more = { description: '', screenshots: [], files: { xml: [], dds: [], texts: {} }, game: {}, based_on: null, allows_derivatives: true, download: { version: '1.0.0', sha256: 'a', size: 10 } }

beforeEach(() => {
  vi.clearAllMocks()
  Element.prototype.scrollIntoView = vi.fn()
  clearExplore()
  discardDraft()
  useCatalog.setState({ visible: true, state, detail: null })
  useShell.setState({ shell: { project: { root: 'C:\\P\\Minha', name: 'Minha' } } as never })
  fake.state.mockResolvedValue(state)
  fake.list.mockResolvedValue({ items: [item({}), plate, target], next: null })
  fake.myPackages.mockResolvedValue({ items: [] })
  fake.variantParents.mockResolvedValue({ items: [] })
})
afterEach(() => {
  closeCatalog()
  cleanup()
})

const names = () => screen.queryAllByTestId('catalog-card').map((card) => card.textContent ?? '')

it('a aba Componentes filtra por peça', async () => {
  openCatalog('explore')
  render(<CatalogHost />)
  await waitFor(() => expect(names()).toHaveLength(3))
  expect(screen.queryByTestId('catalog-piece-pills')).toBeNull()
  fireEvent.click(screen.getByText('Componentes'))
  await waitFor(() => expect(names()).toHaveLength(2))
  fireEvent.click(screen.getByTestId('catalog-piece-target'))
  await waitFor(() => expect(names()).toHaveLength(1))
  expect(names()[0]).toContain('Alvo do navio')
  // Outra aba tira o filtro de peça.
  fireEvent.click(screen.getByText('Todos'))
  await waitFor(() => expect(names()).toHaveLength(3))
})

it('componente não instala: vai para o projeto aberto', async () => {
  fake.detail.mockResolvedValue({ ...plate, ...more })
  openCatalog('explore')
  render(<CatalogHost />)
  fireEvent.click((await screen.findAllByTestId('catalog-card')).find((card) => card.textContent?.includes('Placa do navio'))!)
  const use = await screen.findByTestId('catalog-use-piece')
  expect(use.textContent).toContain('Usar no meu projeto')
  expect(screen.queryByTestId('catalog-install')).toBeNull()
  fireEvent.click(use)
  await waitFor(() => expect(openComponents).toHaveBeenCalledWith({ id: 'pkg_plate', name: 'Placa do navio', type: 'component', author: 'Autora', kinds: ['plate'] }))
  expect(useCatalog.getState().open).toBe(false)
})

it('sem projeto aberto o botão avisa; UI fechada não oferece peças', async () => {
  useShell.setState({ shell: { project: null } as never })
  fake.detail.mockResolvedValue({ ...plate, ...more })
  openCatalog('explore')
  const view = render(<CatalogHost />)
  fireEvent.click((await screen.findAllByTestId('catalog-card'))[1])
  expect((await screen.findByTestId('catalog-use-piece') as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText('Abra o projeto que vai receber a peça.')).toBeTruthy()
  view.unmount()
  closeCatalog()
  useCatalog.setState({ detail: null })
  fake.detail.mockResolvedValue({ ...item({ pieces: [] }), ...more, allows_derivatives: false })
  openCatalog('explore')
  render(<CatalogHost />)
  fireEvent.click((await screen.findAllByTestId('catalog-card'))[0])
  await screen.findByTestId('catalog-install')
  expect(screen.queryByTestId('catalog-use-piece')).toBeNull()
})

it('envia só a peça escolhida, com nome e capa dela', async () => {
  fake.submitProjects.mockResolvedValue([{ root: 'C:\\P\\Minha', name: 'Minha', current: true }])
  fake.submitInfo.mockResolvedValue({
    name: 'Minha', xml: ['BasicChar.xml'], dds: ['main.dds'], skipped: [], texts: 0, text_sample: null, text_files: {}, text_samples: [], cover_files: [], cover_suggestions: [], cover_default: [],
    game_language: 'pt', origin: null, cover_size: [1280, 768], components: ['plate', 'target'], published: { package_id: 'pkg_mine', name: 'Navio', version: '1.0.0', type: 'ui' },
  })
  fake.coverScenes.mockResolvedValue([])
  fake.coverStudio.mockResolvedValue({ error: 'x' })
  fake.componentCover.mockResolvedValue({ image: 'data:image/png;base64,UA==' })
  fake.submit.mockResolvedValue({ ok: true, submission_id: 's', status: 'queued' })
  openCatalog('submit')
  render(<SubmitTab />)
  const pick = async (testId: string, option: string) => {
    fireEvent.click(await screen.findByTestId(testId))
    fireEvent.click((await screen.findAllByRole('option')).find((node) => node.textContent?.includes(option))!)
  }
  await pick('catalog-type', 'Componente')
  await waitFor(() => expect(fake.componentCover).toHaveBeenLastCalledWith('plate', null))
  await pick('catalog-component', 'Alvo')
  await waitFor(() => expect(fake.componentCover).toHaveBeenLastCalledWith('target', null))
  expect((screen.getByDisplayValue('Navio - Alvo') as HTMLInputElement).value).toBe('Navio - Alvo')
  fireEvent.change(screen.getByText('Resumo').parentElement!.querySelector('input')!, { target: { value: 'Alvo com caveira' } })
  fireEvent.click(screen.getByTestId('catalog-terms'))
  await waitFor(() => expect((screen.getByTestId('catalog-send') as HTMLButtonElement).disabled).toBe(false))
  fireEvent.click(screen.getByTestId('catalog-send'))
  await waitFor(() => expect(fake.submit).toHaveBeenCalled())
  expect(fake.submit.mock.calls[0][0]).toMatchObject({ type: 'component', component: 'target', name: 'Navio - Alvo', package_id: null, language: null })
  expect(fake.submit.mock.calls[0][1]).toBe('data:image/png;base64,UA==')
})

it('uma UI é um projeto só: a outra versão de HP e MP troca a placa dele', async () => {
  const layouts = [{ layout: 'top', id: 'pkg_ui', version: '1.0.1', cover_url: null }, { layout: 'bottom', id: 'pkg_low', version: '1.0.1', cover_url: null }]
  const row = (extra: object) => ({ root: 'P:\\Navio', project: 'Navio', package_id: 'pkg_low', name: 'Navio', version: '1.0.1', type: 'ui', language: null, installed_at: null, sent: true, layout: 'bottom', ...extra })
  const show = async (installed: object[]) => {
    cleanup()
    useCatalog.setState({ detail: null })
    fake.detail.mockResolvedValue({ ...item({}), ...more, layout: 'top', layouts, installed })
    openCatalog('explore')
    render(<CatalogHost />)
    fireEvent.click((await screen.findAllByTestId('catalog-card'))[0])
    await screen.findByTestId('catalog-layouts')
  }
  // Abre na versão que o projeto usa agora; a outra oferece a troca, não outra instalação.
  await show([row({})])
  expect(screen.getByTestId('catalog-open-project')).toBeTruthy()
  expect(screen.queryByTestId('catalog-install')).toBeNull()
  fireEvent.click(screen.getByText('HP e MP em cima'))
  fake.switchLayout.mockResolvedValue({ error: 'offline', message: 'offline' })
  fireEvent.click(await screen.findByTestId('catalog-switch-layout'))
  await waitFor(() => expect(fake.switchLayout).toHaveBeenCalledWith('P:\\Navio', 'top', 'pkg_ui'))
  expect(screen.queryByTestId('catalog-open-project')).toBeNull()
  // Versão antiga: atualizar vem primeiro. O projeto de onde publiquei não tem o que atualizar.
  await show([row({ version: '1.0.0' })])
  expect(screen.getByTestId('catalog-detail-update').title).toContain('1.0.1')
  await show([row({ version: '1.0.0', mine: true, layout: 'top', package_id: 'pkg_ui' })])
  expect(screen.queryByTestId('catalog-detail-update')).toBeNull()
  expect(screen.getByText('Este é o seu projeto "Navio".')).toBeTruthy()
  fireEvent.click(screen.getByTestId('catalog-open-project'))
  await waitFor(() => expect(openProject).toHaveBeenCalledWith('P:\\Navio'))
  // Sem projeto nenhum: instala a escolhida.
  await show([])
  expect(screen.getByTestId('catalog-install')).toBeTruthy()
})
