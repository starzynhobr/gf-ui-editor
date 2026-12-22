import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import * as mock from '../test/mockStore'

vi.mock('../doc/store', () => import('../test/mockStore'))
const bridge = vi.hoisted(() => ({ call: vi.fn() }))
vi.mock('../bridge', async (original) => ({ ...(await original<typeof import('../bridge')>()), call: bridge.call }))
vi.mock('./texture', () => ({ useAtlasTexture: () => ({ width: 400, height: 400 }) }))

const { AtlasHost } = await import('./AtlasHost')
const { openAtlas, closeAtlas } = await import('./index')

const cuts = { NorUV: [208, 253, 47, 14], FocusUV: [208, 268, 47, 14], DownUV: [208, 283, 47, 14], DisableUV: [208, 298, 47, 14] }

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  HTMLDialogElement.prototype.showModal = vi.fn()
  HTMLDialogElement.prototype.close = vi.fn()
  HTMLElement.prototype.setPointerCapture = vi.fn()
  HTMLCanvasElement.prototype.getContext = vi.fn(() => null) as never
  mock.resetMock()
  const doc = mock.sampleDocument()
  Object.assign(doc.elements[2], { texture: 'main.dds', uv: cuts.NorUV, atlas_uvs: cuts, button: true })
  mock.loadMockDocument('C:\\p\\ui\\Panel.xml', doc)
})
afterEach(() => {
  act(() => closeAtlas())
  cleanup()
  vi.unstubAllGlobals()
})

const button = (name: string) => screen.getByText(name).closest('button') as HTMLButtonElement
const other = (state: string) => document.querySelector(`[data-cut=${state}]`) as HTMLElement

it('mostra os quatro estados e arrasta o de outra cor sem passar pela lista', async () => {
  bridge.call.mockResolvedValue([])
  render(<AtlasHost language="pt_BR" />)
  act(() => openAtlas(2))
  expect(document.querySelectorAll('.gf-atlas-other')).toHaveLength(3)
  expect(button('Aplicar').disabled).toBe(true)
  fireEvent.click(screen.getByTestId('atlas-edit'))

  const surface = screen.getByTestId('atlas-surface')
  fireEvent.pointerDown(other('FocusUV'), { pointerId: 1, button: 0, clientX: 10, clientY: 10 })
  fireEvent.pointerMove(surface, { pointerId: 1, clientX: 5, clientY: 10 })
  fireEvent.pointerUp(surface, { pointerId: 1, clientX: 5, clientY: 10 })
  expect(other('FocusUV')).toBeNull() // virou o ativo
  expect(other('NorUV')).toBeTruthy()

  // o arrasto fica pendente e o rodapé avisa
  expect(screen.getByText('Recorte alterado: clique em Aplicar para valer no XML.')).toBeTruthy()
  expect(screen.getByText('Descartar')).toBeTruthy()
  fireEvent.click(button('Aplicar'))
  await waitFor(() => expect(bridge.call).toHaveBeenCalledWith(
    'doc_atlas_plan', 'C:\\p\\ui\\Panel.xml', 2, cuts, { ...cuts, FocusUV: [203, 268, 47, 14] }, false,
  ))
  await waitFor(() => expect(screen.getByText('Fechar')).toBeTruthy())
})
