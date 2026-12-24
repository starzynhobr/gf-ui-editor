import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { CoverStudioElement, CoverStudioScene, SubmitInfo } from './catalogApi'

const fake = vi.hoisted(() => ({
  submitProjects: vi.fn(),
  submitInfo: vi.fn(),
  coverScenes: vi.fn(),
  coverStudio: vi.fn(),
  pickCover: vi.fn(),
  removeCover: vi.fn(),
  myPackages: vi.fn(),
  submit: vi.fn(),
  removeScreenshot: vi.fn(),
  renderCover: vi.fn(async () => 'data:image/png;base64,U0NFTkVT'),
  renderStudioCover: vi.fn(async (_scene: CoverStudioScene, elements: CoverStudioElement[] = _scene.elements) => {
    const tag = elements.map((el) => `${el.id}:${el.x},${el.y},${el.visible ? 1 : 0}`).join('|')
    return `data:image/png;base64,${btoa(tag)}`
  }),
}))

vi.mock('./catalogApi', async (original) => {
  const actual = await original<typeof import('./catalogApi')>()
  return { ...actual, catalogApi: { ...actual.catalogApi, ...fake } }
})
vi.mock('./cover', async (original) => ({
  ...(await original<typeof import('./cover')>()),
  renderCover: fake.renderCover,
  renderStudioCover: fake.renderStudioCover,
}))
vi.mock('../ui/dialogs', () => ({ confirm: vi.fn(async () => true), message: vi.fn(async () => undefined) }))

const { default: SubmitTab } = await import('./SubmitTab')
const { default: CoverStudio } = await import('./CoverStudio')
const { discardDraft, useCatalog } = await import('./index')
const { useShell } = await import('../store')

const PIXEL = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO7Z0sQAAAAASUVORK5CYII='

function makeScene(): CoverStudioScene {
  return {
    size: [1700, 1020],
    background: PIXEL,
    elements: [
      { id: 'BasicChar', label: 'Personagem', image: PIXEL, x: 20, y: 15, w: 240, h: 80, visible: true },
      { id: 'Target', label: 'Alvo', image: PIXEL, x: 480, y: 15, w: 260, h: 80, visible: true },
      { id: 'logo', label: 'Letreiro', image: PIXEL, x: 1200, y: 20, w: 300, h: 120, visible: true },
    ],
  }
}

function makeInfo(name = 'MinhaUI'): SubmitInfo {
  return {
    name,
    xml: ['BasicChar.xml', 'Target.xml'],
    dds: ['uiobj01.dds'],
    skipped: [],
    texts: 0,
    text_sample: null,
    text_files: {},
    text_samples: [],
    cover_files: ['BasicChar.xml', 'Target.xml'],
    cover_suggestions: ['BasicChar.xml', 'Target.xml'],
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
  useShell.setState({ shell: { project: { root: 'C:\\Projects\\MinhaUI', name: 'MinhaUI' } } as never })
  useCatalog.setState({
    open: true,
    tab: 'submit',
    detail: null,
    visible: true,
    state: {
      base: 'https://catalog.stzlabs.com',
      files_base: 'https://catalog.stzlabs.com/v1/files/',
      logged_in: true,
      user: { id: 'usr_1', name: 'Tester', avatar_url: null, role: 'user' },
      game_language: 'pt',
      has_game: true,
    },
  })
  fake.myPackages.mockResolvedValue({ items: [] })
  fake.coverScenes.mockResolvedValue([])
  fake.coverStudio.mockResolvedValue(makeScene())
  fake.submitProjects.mockResolvedValue([{ root: 'C:\\Projects\\MinhaUI', name: 'MinhaUI', current: true }])
  fake.submitInfo.mockResolvedValue(makeInfo())
  fake.submit.mockResolvedValue({ ok: true, submission_id: 'sub_1', status: 'queued' })
})

afterEach(() => {
  cleanup()
})

describe('CoverStudio', () => {
  it('esconde elemento, move por teclado (1 px e Shift 10 px) e volta ao padrão', () => {
    const scene = makeScene()
    const onApply = vi.fn()
    const onClose = vi.fn()
    render(<CoverStudio scene={scene} initialElements={scene.elements} onApply={onApply} onClose={onClose} />)

    // Esconder Target remove o item da cena e mantém a linha desmarcada.
    const toggleTarget = screen.getByTestId('cover-studio-toggle-Target') as HTMLInputElement
    expect(toggleTarget.checked).toBe(true)
    expect(screen.getByTestId('cover-studio-item-Target')).toBeTruthy()
    fireEvent.click(toggleTarget)
    expect(toggleTarget.checked).toBe(false)
    expect(screen.queryByTestId('cover-studio-item-Target')).toBeNull()

    // Mover BasicChar (já selecionado) com setas: 1 px normal, 10 px com Shift.
    const basic = screen.getByTestId('cover-studio-item-BasicChar')
    expect(basic.getAttribute('data-x')).toBe('20')
    expect(basic.getAttribute('data-y')).toBe('15')

    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.keyDown(window, { key: 'ArrowDown' })
    expect(screen.getByTestId('cover-studio-item-BasicChar').getAttribute('data-x')).toBe('21')
    expect(screen.getByTestId('cover-studio-item-BasicChar').getAttribute('data-y')).toBe('16')

    fireEvent.keyDown(window, { key: 'ArrowRight', shiftKey: true })
    fireEvent.keyDown(window, { key: 'ArrowUp', shiftKey: true })
    expect(screen.getByTestId('cover-studio-item-BasicChar').getAttribute('data-x')).toBe('31')
    expect(screen.getByTestId('cover-studio-item-BasicChar').getAttribute('data-y')).toBe('6')

    // Voltar ao padrão restaura posição e visibilidade originais.
    fireEvent.click(screen.getByTestId('cover-studio-reset'))
    expect((screen.getByTestId('cover-studio-toggle-Target') as HTMLInputElement).checked).toBe(true)
    expect(screen.getByTestId('cover-studio-item-Target')).toBeTruthy()
    expect(screen.getByTestId('cover-studio-item-BasicChar').getAttribute('data-x')).toBe('20')
    expect(screen.getByTestId('cover-studio-item-BasicChar').getAttribute('data-y')).toBe('15')
  })

  it('cancelar não muda a capa e usar aplica o arranjo no envio', async () => {
    render(<SubmitTab />)
    const editBtn = await screen.findByTestId('catalog-edit-cover')
    await waitFor(() => expect((editBtn as HTMLButtonElement).disabled).toBe(false))
    await waitFor(() => expect(screen.getByAltText('Capa')).toBeTruthy())
    const beforeSrc = screen.getByAltText('Capa').getAttribute('src')

    // Abre, esconde Target e cancela: a capa não muda.
    fireEvent.click(editBtn)
    await screen.findByTestId('cover-studio-dialog')
    fireEvent.click(screen.getByTestId('cover-studio-toggle-Target'))
    fireEvent.click(screen.getByTestId('cover-studio-cancel'))
    expect(screen.queryByTestId('cover-studio-dialog')).toBeNull()
    expect(screen.getByAltText('Capa').getAttribute('src')).toBe(beforeSrc)

    // Abre novamente, esconde Target, move BasicChar e clica em "Usar esta capa": a capa atualiza.
    fireEvent.click(screen.getByTestId('catalog-edit-cover'))
    await screen.findByTestId('cover-studio-dialog')
    fireEvent.click(screen.getByTestId('cover-studio-toggle-Target'))
    fireEvent.keyDown(window, { key: 'ArrowRight', shiftKey: true })
    fireEvent.click(screen.getByTestId('cover-studio-apply'))

    await waitFor(() => expect(screen.queryByTestId('cover-studio-dialog')).toBeNull())
    await waitFor(() => expect(screen.getByAltText('Capa').getAttribute('src')).not.toBe(beforeSrc))
    const lastCall = fake.renderStudioCover.mock.calls.at(-1)
    expect(lastCall?.[1]).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ id: 'BasicChar', x: 30, visible: true }),
        expect.objectContaining({ id: 'Target', visible: false }),
      ]),
    )
  })

  it('erro em catalog_cover_studio volta sozinho ao modo de seletor de janelas', async () => {
    fake.coverStudio.mockResolvedValue({ error: 'cover_studio_failed' })
    render(<SubmitTab />)

    await waitFor(() => expect(fake.coverStudio).toHaveBeenCalled())
    await waitFor(() => expect(screen.getByTestId('catalog-cover-files')).toBeTruthy())
    await waitFor(() => expect(fake.coverScenes).toHaveBeenCalledWith(['BasicChar.xml']))
    await waitFor(() => expect(screen.getByAltText('Capa').getAttribute('src')).toBe('data:image/png;base64,U0NFTkVT'))
    expect(screen.queryByTestId('catalog-edit-cover')).toBeNull()
  })
})
