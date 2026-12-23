// Regressão: erros ao criar projeto não podem ficar atrás da barra de progresso.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const shellApi = vi.hoisted(() => ({
  newProjectForm: vi.fn(async () => ({
    game_dir: 'C:\\Game',
    game_dir_warning: false,
    sources: [{ label: 'UI', path: 'C:\\Game\\UI' }],
    default_source: 'C:\\Game\\UI',
    loose_dir: null,
    loose_files: [],
    projects_root: 'C:\\Projects',
  })),
  newProjectTargets: vi.fn(async () => [
    { value: '', folder: 'Mahito', warning: ['shared', { projects: 'Mahito', folder: 'Mahito' }] as const },
  ]),
  createProject: vi.fn(),
}))

vi.mock('../api', async (original) => {
  const actual = await original<typeof import('../api')>()
  return { ...actual, api: { ...actual.api, ...shellApi } }
})

const { openNewProjectDialog } = await import('./NewProjectDialog')
const { DialogHost, resetDialogs } = await import('../ui/dialogs')
const { useShell } = await import('../store')
const { setLanguage } = await import('../i18n')

beforeEach(() => {
  setLanguage('pt_BR')
  useShell.setState({ progress: null })
  shellApi.createProject.mockReset()
})

afterEach(() => {
  act(() => resetDialogs())
  useShell.setState({ progress: null })
  cleanup()
})

describe('NewProjectDialog', () => {
  it('limpa o progresso antes de exibir aviso quando o projeto já existe', async () => {
    shellApi.createProject.mockResolvedValue({ error: 'exists', path: 'C:\\Projects\\Mahito' })
    render(<DialogHost />)
    act(() => void openNewProjectDialog(null, null))
    const nameInput = await screen.findByPlaceholderText('Ex.: UI-Hero ajustada')
    fireEvent.change(nameInput, { target: { value: 'Mahito' } })
    fireEvent.click(await screen.findByTestId('create-project'))
    await screen.findByRole('dialog', { name: 'Projeto já existe' })
    expect(useShell.getState().progress).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'OK' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Projeto já existe' })).toBeNull())
  })

  it('avisa quais programas vieram junto com a UI e ficaram de fora', async () => {
    shellApi.createProject.mockResolvedValue({ count: 3, programs: ['Alternative Files/UI.rar', 'End.exe'], state: {} })
    render(<DialogHost />)
    act(() => void openNewProjectDialog(null, null))
    fireEvent.change(await screen.findByPlaceholderText('Ex.: UI-Hero ajustada'), { target: { value: 'LoL' } })
    fireEvent.click(await screen.findByTestId('create-project'))
    const dialog = await screen.findByRole('dialog', { name: 'Esta UI veio com programas junto' })
    expect(dialog.textContent).toContain('2 arquivo(s)')
    expect(dialog.textContent).toContain('End.exe')
  })

  it('limpa o progresso antes de exibir erro quando createProject falha', async () => {
    shellApi.createProject.mockRejectedValue(new Error('zip inválido'))
    render(<DialogHost />)
    act(() => void openNewProjectDialog(null, null))
    const nameInput = await screen.findByPlaceholderText('Ex.: UI-Hero ajustada')
    fireEvent.change(nameInput, { target: { value: 'Mahito' } })
    fireEvent.click(await screen.findByTestId('create-project'))
    await screen.findByRole('dialog', { name: 'Não foi possível criar o projeto' })
    expect(useShell.getState().progress).toBeNull()
    expect(screen.getByText('zip inválido')).toBeTruthy()
  })
})
