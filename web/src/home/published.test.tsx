import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const catalog = vi.hoisted(() => ({ state: vi.fn(), published: vi.fn() }))
const actions = vi.hoisted(() => ({ openProject: vi.fn(), installPackage: vi.fn() }))
vi.mock('../catalog/catalogApi', async (original) => {
  const real = await original<typeof import('../catalog/catalogApi')>()
  return { ...real, catalogApi: { ...real.catalogApi, ...catalog } }
})
vi.mock('../actions', async (original) => ({ ...(await original<typeof import('../actions')>()), openProject: actions.openProject }))
vi.mock('../catalog/actions', async (original) => ({ ...(await original<typeof import('../catalog/actions')>()), installPackage: actions.installPackage }))

import { useCatalog } from '../catalog'
import PublishedPanel from './PublishedPanel'

const base = { version: '1.0.0', type: 'ui', cover_url: null, thumb: null, downloads: 3, likes: 0, submission: { version: '1.0.0', status: 'approved', reason: null } }
const linked = { ...base, id: 'pkg_a', name: 'STZ Azul', projects: [{ root: 'C:\\p\\azul', title: 'Azul', version: '1.0.0' }] }
const lost = { ...base, id: 'pkg_b', name: 'STZ Rosa', projects: [] }

beforeEach(() => {
  vi.clearAllMocks()
  catalog.state.mockResolvedValue({ files_base: 'https://x/v1/files/', logged_in: true })
  useCatalog.setState({ visible: true, open: false, detail: null, state: null, published: [] })
})
afterEach(cleanup)

it('abre o projeto ligado e oferece baixar de volta o que sumiu', async () => {
  catalog.published.mockResolvedValue({ logged_in: true, items: [linked, lost] })
  render(<PublishedPanel />)
  const [first, second] = await screen.findAllByTestId('published-row')
  expect(within(first).queryByTestId('published-download')).toBeNull()
  fireEvent.click(first)
  expect(actions.openProject).toHaveBeenCalledWith('C:\\p\\azul')
  expect(second.textContent).toContain('Sem projeto')
  fireEvent.click(within(second).getByTestId('published-download'))
  expect(actions.installPackage).toHaveBeenCalledWith(expect.objectContaining({ id: 'pkg_b' }), 'edit')
  expect(actions.openProject).toHaveBeenCalledTimes(1)
})

it('clicar na foto abre ela maior, sem abrir o projeto; as setas passam entre as UIs', async () => {
  const cover = (name: string) => `https://x/v1/files/${name}.png`
  catalog.published.mockResolvedValue({ logged_in: true, items: [{ ...linked, cover_url: cover('a') }, linked, { ...lost, cover_url: cover('b') }] })
  render(<PublishedPanel />)
  const photos = await screen.findAllByTestId('published-cover')
  expect((photos[1] as HTMLButtonElement).disabled).toBe(true) // sem capa não há o que ampliar
  fireEvent.click(photos[0])
  const image = () => screen.getByTestId('image-zoom').querySelector('img')?.getAttribute('src')
  expect(image()).toBe(cover('a'))
  fireEvent.keyDown(window, { key: 'ArrowRight' })
  expect(image()).toBe(cover('b'))
  fireEvent.keyDown(window, { key: 'Escape' })
  expect(screen.queryByTestId('image-zoom')).toBeNull()
  expect(actions.openProject).not.toHaveBeenCalled()
})

it('mostra cinco e o resto sob pedido; sem publicações ou com o catálogo escondido não aparece', async () => {
  catalog.published.mockResolvedValue({ logged_in: true, items: Array.from({ length: 8 }, (_, i) => ({ ...lost, id: `pkg_${i}` })) })
  const view = render(<PublishedPanel />)
  await waitFor(() => expect(screen.getAllByTestId('published-row')).toHaveLength(5))
  fireEvent.click(screen.getByTestId('published-all'))
  expect(screen.getAllByTestId('published-row')).toHaveLength(8)
  view.unmount()
  useCatalog.setState({ published: [] })
  catalog.published.mockResolvedValue({ logged_in: false, items: [] })
  render(<PublishedPanel />)
  await waitFor(() => expect(catalog.published).toHaveBeenCalledTimes(2))
  expect(screen.queryByTestId('home-published')).toBeNull()
})

it('mostra na hora o que está guardado e só busca de novo quando está velho', async () => {
  catalog.published.mockImplementation(async (refresh?: boolean) =>
    refresh ? { logged_in: true, stale: false, items: [linked, lost] } : { logged_in: true, stale: true, items: [{ ...linked, thumb: 'data:image/webp;base64,AA' }] })
  const view = render(<PublishedPanel />)
  await waitFor(() => expect(screen.getAllByTestId('published-row')).toHaveLength(2))
  expect(catalog.published.mock.calls).toEqual([[], [true]])
  view.unmount()
  catalog.published.mockReset().mockResolvedValue({ logged_in: true, stale: false, items: [linked, lost] })
  render(<PublishedPanel />)
  expect(screen.getAllByTestId('published-row')).toHaveLength(2) // já no primeiro desenho
  await waitFor(() => expect(catalog.published.mock.calls).toEqual([[]]))
})

it('sem conta conectada (ou com a sessão vencida) chama para entrar em vez de sumir', async () => {
  for (const answer of [{ logged_in: false, items: [] }, { error: 'unauthorized' }]) {
    catalog.published.mockResolvedValue(answer)
    render(<PublishedPanel />)
    fireEvent.click(within(await screen.findByTestId('home-published-login')).getByRole('button'))
    expect(useCatalog.getState()).toMatchObject({ open: true, tab: 'submit' })
    cleanup()
    useCatalog.setState({ open: false })
  }
})
