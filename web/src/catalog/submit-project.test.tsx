import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { SubmitInfo } from './catalogApi'

const fake = vi.hoisted(() => ({
  submitProjects: vi.fn(),
  submitInfo: vi.fn(),
  coverScenes: vi.fn(),
  myPackages: vi.fn(),
  submit: vi.fn(),
  removeScreenshot: vi.fn(),
  renderCover: vi.fn(async () => 'data:image/png;base64,Q09WRVI='),
}))

vi.mock('./catalogApi', async (original) => {
  const actual = await original<typeof import('./catalogApi')>()
  return { ...actual, catalogApi: { ...actual.catalogApi, ...fake } }
})
vi.mock('./cover', async (original) => ({ ...(await original<typeof import('./cover')>()), renderCover: fake.renderCover }))
vi.mock('../ui/dialogs', () => ({ confirm: vi.fn(async () => true), message: vi.fn(async () => undefined) }))

const { default: SubmitTab } = await import('./SubmitTab')
const { discardDraft, useCatalog } = await import('./index')
const { useShell } = await import('../store')

function makeInfo(name: string): SubmitInfo {
  return {
    name,
    xml: ['BasicChar.xml'],
    dds: ['main.dds'],
    skipped: [],
    texts: 0,
    text_sample: null,
    text_files: {},
    text_samples: [],
    cover_files: ['BasicChar.xml'],
    cover_suggestions: ['BasicChar.xml'],
    cover_default: ['BasicChar.xml'],
    game_language: 'pt',
    origin: null,
    cover_size: [1280, 768],
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  Element.prototype.scrollIntoView = vi.fn()
  discardDraft()
  useShell.setState({ shell: { project: { root: 'C:\\Projects\\Aberto', name: 'Aberto' } } as never })
  useCatalog.setState({
    open: true,
    tab: 'submit',
    detail: null,
    visible: true,
    state: {
      base: 'https://catalog.stzlabs.com',
      files_base: 'https://catalog.stzlabs.com/v1/files/',
      logged_in: true,
      user: { id: 'usr_1', name: 'StarzynhoBR', avatar_url: null, role: 'moderator' },
      game_language: 'pt',
      has_game: true,
    },
  })
  fake.myPackages.mockResolvedValue({ items: [] })
  fake.coverScenes.mockResolvedValue([])
  fake.submit.mockResolvedValue({ ok: true, submission_id: 'sub_1', status: 'queued' })
  fake.submitProjects.mockResolvedValue([
    { root: 'C:\\Projects\\Aberto', name: 'Aberto', current: true },
    { root: 'C:\\Projects\\STZ-Red-Velvet', name: 'STZ-Red-Velvet', current: false },
  ])
  fake.submitInfo.mockImplementation(async (root?: string) =>
    makeInfo(root?.includes('STZ-Red-Velvet') ? 'STZ-Red-Velvet' : 'Aberto'),
  )
})

afterEach(() => {
  cleanup()
})

describe('seletor de projeto no envio', () => {
  it('permite trocar para outro projeto da pasta sem abrir no editor', async () => {
    render(<SubmitTab />)
    const trigger = await screen.findByTestId('catalog-submit-project')
    await waitFor(() => expect(screen.getByDisplayValue('Aberto')).toBeTruthy())

    fireEvent.click(trigger)
    fireEvent.click(await screen.findByRole('option', { name: 'STZ-Red-Velvet' }))

    await waitFor(() => expect(fake.submitInfo).toHaveBeenCalledWith('C:\\Projects\\STZ-Red-Velvet'))
    await waitFor(() => expect((screen.getByLabelText('Nome') as HTMLInputElement).value).toBe('STZ-Red-Velvet'))

    fireEvent.click(screen.getByTestId('catalog-terms'))
    await waitFor(() => expect((screen.getByTestId('catalog-send') as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(screen.getByTestId('catalog-send'))

    await waitFor(() =>
      expect(fake.submit).toHaveBeenCalledWith(
        expect.objectContaining({ name: 'STZ-Red-Velvet' }),
        'data:image/png;base64,Q09WRVI=',
        [],
        'C:\\Projects\\STZ-Red-Velvet',
      ),
    )
    expect(useShell.getState().shell?.project?.name).toBe('Aberto')
  })
})
