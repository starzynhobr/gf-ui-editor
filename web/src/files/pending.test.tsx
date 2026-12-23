// Grupo Pendentes no topo da lista de XMLs.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

const openControls = vi.fn()
const pendingFiles = vi.fn(async () => ({
  files: [
    { file: 'Gallery.xml', controls: ['210', '212'], issues: [] },
    { file: 'Menu.xml', controls: [], issues: [{ kind: 'old_layout', ids: ['5081'] }] },
  ],
  missing: 45,
}))
const pendingReviewed = vi.fn(async (_file: string) => ({ files: [], missing: 0 }))
vi.mock('../project/flows', () => ({ openControls, openUiCheck: vi.fn() }))
vi.mock('../project/toolsApi', () => ({ toolsApi: { pendingFiles, pendingReviewed } }))
const { default: PendingSection } = await import('./PendingSection')

afterEach(cleanup)

it('mostra os pendentes, abre com os controles selecionados e tira o revisado', async () => {
  render(<PendingSection directory={'C:\\p\\ui'} filter="" openPath={null} refresh={1} />)
  await screen.findByText('PARA CONFERIR · 2')
  expect(screen.getByTestId('files-pending-missing').textContent).toContain('45')
  fireEvent.click(screen.getByText('Gallery.xml'))
  expect(openControls).toHaveBeenCalledWith('C:\\p\\ui\\Gallery.xml', ['210', '212'])
  fireEvent.click(screen.getByLabelText('Marcar Menu.xml como revisado'))
  await waitFor(() => expect(screen.queryByTestId('files-pending-section')).toBeNull())
  expect(pendingReviewed).toHaveBeenCalledWith('Menu.xml')
})

it('só avisa de erro quando falta alguma coisa de verdade', async () => {
  const { unmount } = render(<PendingSection directory={'C:\\p\\ui'} filter="" openPath={null} refresh={1} />)
  expect((await screen.findByTestId('files-pending-hint')).textContent).toBe('Não são erros: olhe no jogo e ajuste só o que incomodar.')
  unmount()
  pendingFiles.mockResolvedValueOnce({ files: [{ file: 'Bank.xml', controls: ['1'], issues: [] }, { file: 'Shop.xml', controls: [], issues: [{ kind: 'missing_texture', ids: ['1'] }] }], missing: 0 })
  render(<PendingSection directory={'C:\\p\\ui'} filter="" openPath={null} refresh={1} />)
  expect((await screen.findByTestId('files-pending-hint')).textContent).toContain('1 arquivo(s) com algo faltando')
  expect(screen.getAllByText(/\.xml$/).map((item) => item.textContent)).toEqual(['Shop.xml', 'Bank.xml'])
})

it('o filtro da lista vale para os pendentes', async () => {
  render(<PendingSection directory={'C:\\p\\ui'} filter="gal" openPath={null} refresh={1} />)
  await screen.findByText('Gallery.xml')
  expect(screen.queryByText('Menu.xml')).toBeNull()
  expect(screen.queryByTestId('files-pending-missing')).toBeNull()
})
