import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearExplore } from './exploreCache'
import CatalogHost from './CatalogHost'
import { useCatalog } from './index'
import type { ModQueueItem, ModReportItem, ModReviewOpen } from './catalogApi'

const fake = vi.hoisted(() => ({
  state: vi.fn(),
  visibility: vi.fn(),
  list: vi.fn(),
  detail: vi.fn(),
  installed: vi.fn(),
  me: vi.fn(),
  modQueue: vi.fn(),
  modReports: vi.fn(),
  modPrepareQueue: vi.fn(),
  modPrepareStatus: vi.fn(),
  modOpen: vi.fn(),
  modClose: vi.fn(),
  modDds: vi.fn(),
  modIconImages: vi.fn(),
  modApprove: vi.fn(),
  modReject: vi.fn(),
  modPackageStatus: vi.fn(),
  modBan: vi.fn(),
  modRarity: vi.fn(),
  confirm: vi.fn(),
  prompt: vi.fn(),
  message: vi.fn(),
}))

vi.mock('./catalogApi', async () => {
  const actual = await vi.importActual<typeof import('./catalogApi')>('./catalogApi')
  return { ...actual, catalogApi: { ...actual.catalogApi, ...fake } }
})

vi.mock('../ui/dialogs', () => ({
  confirm: (...args: unknown[]) => fake.confirm(...args),
  prompt: (...args: unknown[]) => fake.prompt(...args),
  message: (...args: unknown[]) => fake.message(...args),
}))

const queueItem: ModQueueItem = {
  id: 'ver_abc123',
  package_id: 'pkg_abc123',
  version: '1.0.0',
  name: 'STZ-Red-Velvet',
  summary: 'Tema vermelho escuro',
  flags: ['similar_to:pkg_other'],
  created_at: '2026-12-21T10:00:00Z',
  type: 'ui',
  language: null,
  package_status: 'pending',
  author_id: 'usr_other',
  author_name: 'Criador',
}

const reportItem: ModReportItem = {
  id: 'rep_1',
  package_id: 'pkg_bad',
  category: 'inappropriate',
  text: 'Conteúdo impróprio',
  created_at: '2026-12-21T11:00:00Z',
  reporter: 'Jogador',
  package_status: 'hidden',
  package_name: 'Pacote Suspeito',
}

const reviewPayload: ModReviewOpen = {
  id: 'ver_abc123',
  package_id: 'pkg_abc123',
  version: '1.0.0',
  status: 'queued',
  name: 'STZ-Red-Velvet',
  summary: 'Tema vermelho escuro',
  description: 'Descrição de teste',
  type: 'ui',
  language: null,
  package_status: 'pending',
  current_version_id: null,
  author: { name: 'Criador', discord_id: '999999' },
  flags: ['similar_to:pkg_other'],
  sha256: 'abc',
  size: 1234,
  links: { cover: null, screenshots: [] },
  review: {
    dds: [
      { name: 'new_one.dds', is_new: true, width: 64, height: 64, official_width: null, official_height: null, changed_pixels: 4096, unused_changed_pixels: 0, uv_known: false, has_unused_changes: false },
      { name: 'main.dds', is_new: false, width: 64, height: 64, official_width: 64, official_height: 64, changed_pixels: 500, unused_changed_pixels: 120, uv_known: true, has_unused_changes: true },
    ],
    xml: ['BasicChar.xml'],
    icons: [],
    icon_skills: {},
    texts: [],
    counts: { dds_total: 2, dds_new: 1, dds_unused: 1, xml: 1, icons: 0, texts: 0 },
  },
}

beforeEach(() => {
  clearExplore()
  vi.clearAllMocks()
  fake.list.mockResolvedValue({ items: [], next: null })
  fake.installed.mockResolvedValue({ items: [], offline: false })
  fake.modQueue.mockResolvedValue({ items: [queueItem] })
  fake.modReports.mockResolvedValue({ items: [reportItem] })
  fake.modPrepareQueue.mockResolvedValue({
    ok: true,
    statuses: { ver_abc123: { version_id: 'ver_abc123', status: 'queued', done: 0, total: 0, error: null } },
  })
  fake.modPrepareStatus.mockResolvedValue({ statuses: {} })
  fake.modOpen.mockResolvedValue(reviewPayload)
  fake.modClose.mockResolvedValue({ ok: true })
  fake.modDds.mockImplementation(async (name: string) => ({
    ...reviewPayload.review.dds.find((d) => d.name === name)!,
    new: `data:image/png;base64,${name}`,
    official: name === 'new_one.dds' ? null : 'data:image/png;base64,off',
    diff: 'data:image/png;base64,diff',
  }))
  fake.modApprove.mockResolvedValue({ ok: true })
  fake.modReject.mockResolvedValue({ ok: true })
  fake.modPackageStatus.mockResolvedValue({ ok: true })
  fake.modBan.mockResolvedValue({ ok: true })
  fake.confirm.mockResolvedValue(true)
  fake.prompt.mockResolvedValue('Área não usada alterada sem justificativa')
  fake.message.mockResolvedValue(undefined)
})

afterEach(() => {
  cleanup()
})

describe('modo moderador', () => {
  it('esconde a aba Moderação para usuário comum', async () => {
    fake.state.mockResolvedValue({
      base: 'https://catalog.stzlabs.com', files_base: 'https://catalog.stzlabs.com/v1/files/',
      logged_in: true, user: { id: 'usr_1', name: 'Comum', avatar_url: null, role: 'user' },
      game_language: 'pt', has_game: true,
    })
    useCatalog.setState({ open: true, tab: 'explore', detail: null, state: null, visible: true })
    render(<CatalogHost />)
    await waitFor(() => expect(fake.state).toHaveBeenCalled())
    expect(screen.queryByTestId('catalog-tab-moderation')).toBeNull()
  })

  it('mostra a aba, revisa DDS com setas/modos e aprova com selos', async () => {
    fake.state.mockResolvedValue({
      base: 'https://catalog.stzlabs.com', files_base: 'https://catalog.stzlabs.com/v1/files/',
      logged_in: true, user: { id: 'usr_mod', name: 'StarzynhoBR', avatar_url: null, role: 'moderator' },
      game_language: 'pt', has_game: true,
    })
    useCatalog.setState({ open: true, tab: 'explore', detail: null, state: null, visible: true })
    render(<CatalogHost />)

    const modTab = await screen.findByTestId('catalog-tab-moderation')
    fireEvent.click(modTab)

    const reviewBtn = await screen.findByTestId('mod-review-btn')
    fireEvent.click(reviewBtn)

    await screen.findByTestId('mod-review')
    expect(screen.getByTestId('mod-gallery-counter').textContent).toContain('1 / 3')

    // ArrowRight moves to main.dds
    await waitFor(() => {
      // A tela pode ainda não estar ouvindo o teclado na primeira tentativa.
      if (screen.getByTestId('mod-gallery-counter').textContent?.includes('1 / 3')) fireEvent.keyDown(window, { key: 'ArrowRight' })
      expect(screen.getByTestId('mod-gallery-counter').textContent).toContain('2 / 3')
    })
    await screen.findByTestId('mod-pane-official')

    // Switch to Diff mode
    fireEvent.click(screen.getByTestId('mod-mode-diff'))
    await screen.findByTestId('mod-pane-diff')

    // Toggle Official + Tested badges and approve
    fireEvent.click(screen.getByTestId('mod-badge-official'))
    fireEvent.click(screen.getByTestId('mod-badge-tested'))
    fireEvent.click(screen.getByTestId('mod-approve'))

    await waitFor(() => expect(fake.modApprove).toHaveBeenCalledWith('ver_abc123', ['approved', 'official', 'tested']))
  })

  it('dá e tira a raridade na página da UI, e só para moderador', async () => {
    const item = {
      id: 'pkg_1', slug: 'ui', name: 'UI', type: 'ui', badges: ['approved'], rarity: null, author: { id: 'u', name: 'A', avatar_url: null },
      summary: 's', description: '', language: null, version: '1.0.0', cover_url: null, changes: { xml: 1, dds: 1, texts: 0 },
      stats: { downloads: 0, downloads_30d: 0, likes: 0 }, updated_at: '2026-12-24T00:00:00Z', installed: [], screenshots: [],
      files: { xml: [], dds: [], texts: {} }, download: { version: '1.0.0', sha256: 'a', size: 1 },
    }
    const open = (role: string) => {
      fake.state.mockResolvedValue({
        base: 'https://catalog.stzlabs.com', files_base: 'https://catalog.stzlabs.com/v1/files/',
        logged_in: true, user: { id: 'u', name: 'A', avatar_url: null, role }, game_language: 'pt', has_game: true,
      })
      useCatalog.setState({ open: true, tab: 'explore', detail: 'pkg_1', state: null, visible: true })
      render(<CatalogHost />)
    }
    fake.detail.mockResolvedValue(item)
    fake.modRarity.mockImplementation(async (_id: string, rarity: string | null) => {
      fake.detail.mockResolvedValue({ ...item, rarity })
      return { ok: true }
    })
    open('moderator')
    fireEvent.click(await screen.findByTestId('mod-rarity-legendary'))
    expect((await screen.findByTestId('catalog-rarity')).textContent).toBe('Lendária')
    expect(fake.modRarity).toHaveBeenCalledWith('pkg_1', 'legendary')
    fireEvent.click(screen.getByTestId('mod-rarity-none'))
    await waitFor(() => expect(screen.queryByTestId('catalog-rarity')).toBeNull())
    expect(fake.modRarity).toHaveBeenLastCalledWith('pkg_1', null)
    cleanup()
    fake.detail.mockResolvedValue({ ...item, rarity: 'epic' })
    open('user')
    expect((await screen.findByTestId('catalog-rarity')).textContent).toBe('Épica')
    expect(screen.queryByTestId('mod-rarity-none')).toBeNull()
  })

  it('permite recusar com motivo e remover pacote em denúncias', async () => {
    fake.state.mockResolvedValue({
      base: 'https://catalog.stzlabs.com', files_base: 'https://catalog.stzlabs.com/v1/files/',
      logged_in: true, user: { id: 'usr_mod', name: 'StarzynhoBR', avatar_url: null, role: 'moderator' },
      game_language: 'pt', has_game: true,
    })
    useCatalog.setState({ open: true, tab: 'moderation', detail: null, state: null, visible: true })
    render(<CatalogHost />)

    // Reject from review
    fireEvent.click(await screen.findByTestId('mod-review-btn'))
    await screen.findByTestId('mod-review')
    fireEvent.click(screen.getByTestId('mod-reject'))
    await waitFor(() => expect(fake.modReject).toHaveBeenCalledWith('ver_abc123', 'Área não usada alterada sem justificativa'))

    // Reports sub-tab -> Remove
    fireEvent.click(await screen.findByTestId('mod-subtab-reports'))
    await screen.findByTestId('mod-report-item')
    fireEvent.click(screen.getByRole('button', { name: 'Remover' }))
    await waitFor(() => expect(fake.modPackageStatus).toHaveBeenCalledWith('pkg_bad', 'remove'))
  })

  it('prepara todas as revisões em paralelo e atualiza chip para Pronta', async () => {
    fake.state.mockResolvedValue({
      base: 'https://catalog.stzlabs.com', files_base: 'https://catalog.stzlabs.com/v1/files/',
      logged_in: true, user: { id: 'usr_mod', name: 'StarzynhoBR', avatar_url: null, role: 'moderator' },
      game_language: 'pt', has_game: true,
    })
    useCatalog.setState({ open: true, tab: 'moderation', detail: null, state: null, visible: true })
    render(<CatalogHost />)

    const prepBtn = await screen.findByTestId('mod-prepare-all')
    fireEvent.click(prepBtn)
    await waitFor(() => expect(fake.modPrepareQueue).toHaveBeenCalledWith(['ver_abc123']))

    window.__gf.emit('mod_prepare_progress', {
      version_id: 'ver_abc123',
      status: 'ready',
      done: 2,
      total: 2,
      error: null,
    })

    await screen.findByTestId('mod-ready-ver_abc123')
    fireEvent.click(screen.getByTestId('mod-review-btn'))
    await screen.findByTestId('mod-review')
    expect(fake.modOpen).toHaveBeenCalledWith('ver_abc123')
  })
})
