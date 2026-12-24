// Catálogo, rodada 3: ver a capa maior (zoom) sem perder o rascunho e o tipo "Ícones de skill".
// A ponte (catalogApi) e o desenho da capa (canvas) são falsos.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearExplore } from './exploreCache'
import type { CatalogState, IconPair, PackageDetail, SubmitInfo } from './catalogApi'

const BASE = 'https://catalog.example'
const COVER = 'data:image/png;base64,Q09WRVI='
const state: CatalogState = {
  base: BASE, files_base: `${BASE}/v1/files/`, logged_in: true, user: { id: 'usr_1', name: 'Starzynho', avatar_url: null, role: 'user' },
  game_language: 'pt', has_game: true,
}

const fake = vi.hoisted(() => ({
  state: vi.fn(),
  list: vi.fn(),
  detail: vi.fn(),
  install: vi.fn(),
  installed: vi.fn(),
  update: vi.fn(),
  myPackages: vi.fn(),
  submitInfo: vi.fn(),
  coverScenes: vi.fn(),
  removeScreenshot: vi.fn(),
  screenshotImage: vi.fn(),
  iconImages: vi.fn(),
  iconPreview: vi.fn(),
  removeIcons: vi.fn(),
}))
const cover = vi.hoisted(() => ({ renderCover: vi.fn() }))

vi.mock('./catalogApi', async (original) => ({ ...(await original<typeof import('./catalogApi')>()), catalogApi: fake }))
vi.mock('./cover', async (original) => ({ ...(await original<typeof import('./cover')>()), renderCover: cover.renderCover }))
vi.mock('../shell/saving', () => ({ confirmDiscard: vi.fn(async () => true) }))

const { default: CatalogHost } = await import('./CatalogHost')
const { closeCatalog, useCatalog, useSubmitDraft, discardDraft } = await import('./index')
const { DialogHost, resetDialogs } = await import('../ui/dialogs')
const { useShell } = await import('../store')

const pair = (name: string, source: string): IconPair => ({
  name, skill: name === 'E4907.dds' ? 'Lampejo Real - Silêncio' : null,
  before: `data:image/png;base64,QkVGT1JF${name}`, after: source === 'game' ? null : `data:image/png;base64,QUZURVI${name}`,
})

const detail = (overrides: Partial<PackageDetail> = {}): PackageDetail & { installed: [] } => ({
  id: 'pkg_ui', slug: 'ui', name: 'UI Roxa', type: 'partial', badges: ['approved'],
  author: { id: 'usr_1', name: 'Autora', avatar_url: null }, summary: 'Resumo', language: null, version: '1.0.0',
  cover_url: `${BASE}/v1/files/cover.png`, changes: { xml: 2, dds: 1, texts: 0 },
  stats: { downloads: 3, downloads_30d: 1, likes: 0 }, updated_at: '2026-12-01T00:00:00Z',
  description: 'Descrição', screenshots: [`${BASE}/v1/files/shot1.png`],
  files: { xml: ['Bank.xml'], dds: ['ui.dds'], texts: {} }, game: { ui_list_crc: null, texts_list_crc: null },
  based_on: null, allows_derivatives: true, download: { version: '1.0.0', sha256: 'a'.repeat(64), size: 10 }, installed: [],
  ...overrides,
} as PackageDetail & { installed: [] })

const submitInfo = (overrides: Partial<SubmitInfo> = {}): SubmitInfo => ({
  name: 'Projeto', xml: ['BasicChar.xml'], dds: [], skipped: [], texts: 0, text_sample: null, text_files: {}, text_samples: [],
  cover_files: ['BasicChar.xml'], cover_suggestions: ['BasicChar.xml'], cover_default: ['BasicChar.xml'], game_language: 'pt',
  origin: null, cover_size: [1280, 768], icons: [], icon_skills: {},
  ...overrides,
})

function openSubmit(info: SubmitInfo = submitInfo()) {
  fake.submitInfo.mockResolvedValue(info)
  useShell.setState({ shell: { project: { root: 'C:/p' } } as never })
  useCatalog.setState({ open: true, tab: 'submit', detail: null, state })
  return render(<><CatalogHost /><DialogHost /></>)
}

const summaryField = async () => (await screen.findByText('Resumo')).parentElement!.querySelector('input')!

beforeEach(() => {
  clearExplore()
  fake.state.mockResolvedValue(state)
  fake.myPackages.mockResolvedValue({ items: [] })
  fake.coverScenes.mockResolvedValue([])
  fake.iconImages.mockImplementation(async (names: string[], source: string) => names.map((name) => pair(name, source)))
  cover.renderCover.mockResolvedValue(COVER)
  useCatalog.setState({ open: false, tab: 'explore', detail: null, state: null })
  discardDraft()
})

afterEach(() => {
  closeCatalog()
  resetDialogs()
  cleanup()
  vi.clearAllMocks()
})

describe('zoom da capa', () => {
  it('no envio: abre a capa grande e fecha com Esc, clique fora e X sem perder o rascunho', async () => {
    openSubmit()
    fireEvent.change(await summaryField(), { target: { value: 'Meu resumo' } })
    fireEvent.click(await screen.findByTestId('catalog-cover-zoom'))
    const zoom = await screen.findByTestId('image-zoom')
    expect((within(zoom).getByRole('img') as HTMLImageElement).src).toBe(COVER)

    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByTestId('image-zoom')).toBeNull())
    expect(useCatalog.getState().open).toBe(true)
    expect(screen.queryByText('Descartar o envio em andamento?')).toBeNull()

    fireEvent.click(screen.getByTestId('catalog-cover-zoom'))
    fireEvent.mouseDown(await screen.findByTestId('image-zoom'))
    await waitFor(() => expect(screen.queryByTestId('image-zoom')).toBeNull())
    expect(useCatalog.getState().open).toBe(true)

    fireEvent.click(screen.getByTestId('catalog-cover-zoom'))
    fireEvent.click(await screen.findByTestId('image-zoom-close'))
    await waitFor(() => expect(screen.queryByTestId('image-zoom')).toBeNull())
    expect((await summaryField()).value).toBe('Meu resumo')
    expect(useSubmitDraft.getState().dirty).toBe(true)
  })

  it('no envio: a captura abre inteira (carregada do Python)', async () => {
    openSubmit()
    await summaryField()
    useSubmitDraft.setState({ shots: [{ token: 'tok', thumb: 'data:image/jpeg;base64,VEhVTUI=', size: 10, name: 'shot.png' }] })
    fake.screenshotImage.mockResolvedValue('data:image/webp;base64,RlVMTA==')
    fireEvent.click(await screen.findByTestId('catalog-shot-zoom'))
    const zoom = await screen.findByTestId('image-zoom')
    await waitFor(() => expect((within(zoom).getByRole('img') as HTMLImageElement).src).toBe('data:image/webp;base64,RlVMTA=='))
    expect(fake.screenshotImage).toHaveBeenCalledWith('tok')
  })

  it('no detalhe: capa e capturas grandes, ← → passam, Esc fecha só o zoom', async () => {
    fake.detail.mockResolvedValue(detail())
    useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_ui', state })
    render(<CatalogHost />)
    fireEvent.click(await screen.findByTestId('catalog-detail-zoom'))
    const zoom = await screen.findByTestId('image-zoom')
    expect((within(zoom).getByRole('img') as HTMLImageElement).src).toBe(`${BASE}/v1/files/cover.png`)
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    await waitFor(() => expect((within(zoom).getByRole('img') as HTMLImageElement).src).toBe(`${BASE}/v1/files/shot1.png`))
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByTestId('image-zoom')).toBeNull())
    expect(useCatalog.getState().detail).toBe('pkg_ui') // o Esc não voltou do detalhe
  })
})

describe('ícones de skill', () => {
  it('envio de ícones: tipo, capa com a grade escolhida e o que vai no pacote', async () => {
    const icons = Array.from({ length: 14 }, (_, index) => `E49${String(index).padStart(2, '0')}.dds`)
    openSubmit(submitInfo({ xml: [], cover_files: [], cover_default: [], icons, icon_skills: { 'E4900.dds': 'Lampejo Real - Silêncio' } }))
    const picker = await screen.findByTestId('catalog-icon-picker')
    expect(screen.getByTestId('catalog-type-help').textContent).toContain('Troca ícones de habilidades (pasta UI/skillicon)')
    expect(screen.getByTestId('catalog-summary-box').textContent).toContain('14 ícones de skill')
    expect(screen.queryByText('Idioma')).toBeNull()
    const boxes = within(picker).getAllByRole('checkbox') as HTMLInputElement[]
    expect(boxes.filter((box) => box.checked)).toHaveLength(12) // até 12 na capa
    expect(boxes[12].disabled).toBe(true)
    await waitFor(() => expect(cover.renderCover).toHaveBeenCalled())
    const [, , card] = cover.renderCover.mock.calls.at(-1)!
    expect(card.count).toBe(14)
    expect(card.pairs.map((item: IconPair) => item.name)).toEqual(icons.slice(0, 12))
    expect(card.pairs[0].skill).toBe('Lampejo Real - Silêncio')
    expect(fake.iconImages).toHaveBeenCalledWith(icons.slice(0, 12), 'project')
    fireEvent.click(boxes[0])
    expect(useSubmitDraft.getState().iconKeys).toEqual(icons.slice(1, 12))
    await waitFor(() => expect(within(picker).getAllByTestId('icon-pair')[0].querySelectorAll('img')).toHaveLength(2))
  })

  it('detalhe de ícones: contagem, antes do jogo e depois ao baixar para ver; sem "Abrir para editar"', async () => {
    fake.detail.mockResolvedValue(detail({
      id: 'pkg_icons', type: 'icons', changes: { xml: 0, dds: 0, texts: 0, icons: 2 },
      files: { xml: [], dds: [], texts: {}, icons: ['E4907.dds', 'E4908.dds'] }, screenshots: [],
    }))
    fake.iconPreview.mockResolvedValue({ ok: true, icons: ['E4907.dds', 'E4908.dds'] })
    useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_icons', state })
    render(<CatalogHost />)
    const changes = await screen.findByTestId('catalog-icon-changes')
    expect(changes.textContent).toContain('2 ícones de skill')
    expect(screen.queryByText('Abrir para editar')).toBeNull()
    await waitFor(() => expect(fake.iconImages).toHaveBeenCalledWith(['E4907.dds', 'E4908.dds'], 'game'))
    await waitFor(() => expect(within(changes).getByText('Lampejo Real - Silêncio')).toBeTruthy())
    fireEvent.click(within(changes).getByTestId('catalog-icon-preview'))
    await waitFor(() => expect(fake.iconImages).toHaveBeenCalledWith(['E4907.dds', 'E4908.dds'], 'package:pkg_icons'))
    await waitFor(() => expect(within(changes).getAllByRole('img').some((img) => (img as HTMLImageElement).src.includes('QUZURVI'))).toBe(true))
  })

  it('instalados: pacote de ícones sai com Remover', async () => {
    fake.installed.mockResolvedValue({
      items: [{ root: 'icons:pkg_icons', project: null, package_id: 'pkg_icons', name: 'Ícones', version: '1.0.0', type: 'icons',
        language: null, installed_at: null, sent: true, count: 2, update: null, removed: false }],
      offline: false,
    })
    fake.removeIcons.mockResolvedValue({ ok: true, restored: 2 })
    useCatalog.setState({ open: true, tab: 'installed', detail: null, state })
    render(<><CatalogHost /><DialogHost /></>)
    const row = await screen.findByTestId('catalog-installed-row')
    expect(row.textContent).toContain('2 ícones, por cima da UI')
    expect(within(row).queryByText('Abrir projeto')).toBeNull()
    fireEvent.click(within(row).getByTestId('catalog-remove-icons'))
    const question = await waitFor(() => screen.getAllByRole('dialog').find((node) => node.textContent?.includes('Remover "Ícones"?'))!)
    fireEvent.click(within(question).getByRole('button', { name: 'Remover' }))
    await waitFor(() => expect(fake.removeIcons).toHaveBeenCalledWith('pkg_icons'))
  })
})
