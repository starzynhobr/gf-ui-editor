import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const catalog = vi.hoisted(() => ({ installed: vi.fn(), hideUpdates: vi.fn() }))
const actions = vi.hoisted(() => ({ updateInstalled: vi.fn(), updateAllInstalled: vi.fn() }))
vi.mock('../catalog/catalogApi', async (original) => {
  const real = await original<typeof import('../catalog/catalogApi')>()
  return { ...real, catalogApi: { ...real.catalogApi, ...catalog } }
})
vi.mock('../catalog/actions', async (original) => ({ ...(await original<typeof import('../catalog/actions')>()), ...actions }))

import { useCatalog } from '../catalog'
import UiUpdatesPanel, { forgetUiUpdates } from './UiUpdatesPanel'

const row = (name: string, update: string | null, extra = {}) => ({
  root: `C:\\p\\${name}`, project: name, package_id: `pkg_${name}`, name, version: '1.0.0', type: 'ui', language: null, installed_at: null, sent: true,
  update: update ? { version: update } : null, removed: false, ...extra,
})

beforeEach(() => {
  vi.clearAllMocks()
  catalog.hideUpdates.mockResolvedValue(null)
  forgetUiUpdates()
  useCatalog.setState({ visible: true, open: false, detail: null, state: null, published: [] })
})
afterEach(cleanup)

it('mostra só o que tem versão nova e atualiza dali', async () => {
  catalog.installed.mockResolvedValueOnce({ offline: false, items: [row('Azul', '1.0.2'), row('Rosa', null), row('Velha', '2.0.0', { removed: true })] })
  catalog.installed.mockResolvedValueOnce({ offline: false, items: [row('Azul', null)] })
  actions.updateInstalled.mockResolvedValue(true)
  render(<UiUpdatesPanel />)
  expect(await screen.findAllByTestId('home-ui-update')).toHaveLength(1)
  expect(screen.getByTestId('home-ui-update').textContent).toContain('1.0.0 → 1.0.2')
  fireEvent.click(screen.getByText('Atualizar'))
  await waitFor(() => expect(screen.queryByTestId('home-ui-updates')).toBeNull())
  expect(actions.updateInstalled).toHaveBeenCalledWith('C:\\p\\Azul', 'Azul', '1.0.2')
})

it('"Agora não" esconde esta versão, mas avisa da próxima', async () => {
  catalog.installed.mockResolvedValue({ offline: false, items: [row('Azul', '1.0.2')] })
  const view = render(<UiUpdatesPanel />)
  fireEvent.click(await screen.findByTestId('home-ui-updates-later'))
  expect(screen.queryByTestId('home-ui-updates')).toBeNull()
  expect(catalog.hideUpdates).toHaveBeenCalledWith(['C:\\p\\Azul@1.0.2'])
  view.unmount()
  forgetUiUpdates()
  catalog.installed.mockResolvedValue({ offline: false, items: [row('Azul', '1.0.3'), row('Rosa', '1.0.2', { update_hidden: true })] })
  render(<UiUpdatesPanel />)
  expect((await screen.findByTestId('home-ui-update')).textContent).toContain('1.0.3')
})

it('voltar à tela inicial não pergunta de novo; escondido ou sem internet não aparece', async () => {
  catalog.installed.mockResolvedValue({ offline: false, items: [row('Azul', '1.0.2')] })
  const view = render(<UiUpdatesPanel />)
  await screen.findByTestId('home-ui-update')
  view.unmount()
  render(<UiUpdatesPanel />)
  expect(screen.getByTestId('home-ui-update')).toBeTruthy()
  expect(catalog.installed).toHaveBeenCalledTimes(1)
  cleanup()
  forgetUiUpdates()
  catalog.installed.mockResolvedValue({ offline: true, items: [row('Azul', null)] })
  render(<UiUpdatesPanel />)
  await waitFor(() => expect(catalog.installed).toHaveBeenCalledTimes(2))
  expect(screen.queryByTestId('home-ui-updates')).toBeNull()
})

it('"Atualizar todas" só aparece com mais de uma e manda a lista inteira', async () => {
  catalog.installed.mockResolvedValueOnce({ offline: false, items: [row('Azul', '1.0.2'), row('Rosa', '1.0.3')] })
  catalog.installed.mockResolvedValueOnce({ offline: false, items: [row('Rosa', '1.0.3')] })
  actions.updateAllInstalled.mockResolvedValue(true)
  render(<UiUpdatesPanel />)
  fireEvent.click(await screen.findByTestId('home-ui-updates-all'))
  await waitFor(() => expect(screen.queryByTestId('home-ui-updates-all')).toBeNull())
  expect(screen.getAllByTestId('home-ui-update')).toHaveLength(1)
  expect(actions.updateAllInstalled).toHaveBeenCalledWith([
    { root: 'C:\\p\\Azul', name: 'Azul', version: '1.0.2' },
    { root: 'C:\\p\\Rosa', name: 'Rosa', version: '1.0.3' },
  ])
})
