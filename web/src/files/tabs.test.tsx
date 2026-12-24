// Abas de resolução da lista de XMLs: cada aba mostra só os arquivos dela, a aba segue o arquivo
// aberto e o botão direito cria a versão da janela para outra tela.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Versions } from '../resolutions/resolutionsApi'

const bridge = vi.hoisted(() => ({ call: vi.fn() }))
const openXml = vi.hoisted(() => vi.fn())
Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, get: () => 400 })
Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, get: () => 300 })
HTMLElement.prototype.getBoundingClientRect = () => new DOMRect(0, 0, 300, 400)
vi.mock('../bridge', async (original) => ({ ...(await original<typeof import('../bridge')>()), call: bridge.call }))
vi.mock('../shell/saving', () => ({ saveBeforeProjectAction: async () => true, confirmDiscard: async () => true }))
vi.mock('../actions', () => ({ openXml, refreshShell: vi.fn(async () => undefined) }))
vi.mock('./PendingSection', () => ({ default: () => null }))
vi.mock('../api', async (original) => {
  const actual = await original<typeof import('../api')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      fileList: vi.fn(async () => ({
        mode: 'xml', files: ['1600x900/BasicChar.xml', 'BasicChar.xml', 'Menu.xml'], modified: [0], layers: [],
        sections: [{ kind: 'layers', items: [] }, { kind: 'changed', items: [0] }, { kind: 'all', items: [0, 1, 2] }],
        heights: {}, has_textures: false, shared_publish: [], directory: 'C:\\p\\ui', in_project: true,
      })),
      fileHistory: vi.fn(async () => ({ in_project: true, backups: [], original: null, folder: null })),
      textEditorName: vi.fn(async () => 'Notepad++'),
    },
  }
})

const { default: FilesPanel } = await import('./FilesPanel')
const { MenuHost } = await import('../ui/Menu')
const { useShell } = await import('../store')
const { versionOf } = await import('../resolutions/resolutionsApi')

const versions: Versions = {
  base: [1920, 1080],
  tabs: [{ size: [1600, 900], key: '1600x900', files: [{ file: '1600x900/BasicChar.xml', screens: ['1366x768', '1600x900'], scope: null }] }],
  sizes: [[1366, 768], [1600, 900], [1920, 1080], [3440, 1440]],
}
const names = () => [...document.querySelectorAll<HTMLElement>('[data-file]')].map((row) => row.dataset.file)
const shell = (open: string | null) => ({ project: { ui_dir: 'C:\\p\\ui', name: 'P', root: 'C:\\p' }, open_path: open }) as never

beforeEach(() => {
  openXml.mockReset()
  bridge.call.mockImplementation(async (method: string) =>
    method === 'resolutions_versions' ? versions : method === 'resolutions_create_version' ? 'C:\\p\\ui\\1366x768\\Menu.xml' : null)
  useShell.setState({ page: 'xml', shell: shell('C:\\p\\ui\\Menu.xml') })
})
afterEach(cleanup)

it('cada aba mostra só os arquivos dela e segue o arquivo aberto', async () => {
  render(<FilesPanel />)
  const tab = await screen.findByTestId('resolution-tab-1600x900')
  await waitFor(() => expect(names()).toEqual(['BasicChar.xml', 'Menu.xml']))
  fireEvent.click(tab)
  expect(new Set(names())).toEqual(new Set(['1600x900/BasicChar.xml']))
  expect(document.querySelector('[data-file="1600x900/BasicChar.xml"]')!.textContent).toContain('BasicChar.xml')
  expect(document.querySelector('[data-file="1600x900/BasicChar.xml"]')!.textContent).not.toContain('1600x900')
  fireEvent.click(screen.getByTestId('resolution-tab-main'))
  expect(names()).toEqual(['BasicChar.xml', 'Menu.xml'])
  useShell.setState({ shell: shell('C:\\p\\ui\\1600x900\\BasicChar.xml') })
  await waitFor(() => expect(tab.getAttribute('aria-selected')).toBe('true'))
  expect(screen.getByTestId('resolution-tab-hint').textContent).toContain('1366 × 768')
})

it('o botão direito cria a versão e não oferece as telas que já têm uma', async () => {
  render(<><FilesPanel /><MenuHost /></>)
  await screen.findByTestId('resolution-tab-1600x900')
  await waitFor(() => expect(names()).toContain('Menu.xml'))
  fireEvent.contextMenu(document.querySelector('[data-file="BasicChar.xml"]')!)
  fireEvent.mouseEnter(await screen.findByText('Criar versão para outra resolução'))
  fireEvent.click(screen.getByText('Criar versão para outra resolução'))
  expect(await screen.findByText('1366 × 768')).toBeTruthy()
  expect(screen.queryAllByText('1600 × 900').filter((node) => node.closest('[role="menu"], .gf-menu'))).toHaveLength(0)
  fireEvent.click(screen.getByText('1366 × 768'))
  await waitFor(() => expect(bridge.call).toHaveBeenCalledWith('resolutions_create_version', 'C:\\p\\ui\\BasicChar.xml', [1366, 768]))
  await waitFor(() => expect(openXml).toHaveBeenCalledWith('C:\\p\\ui\\1366x768\\Menu.xml'))
})

it('o botão direito numa versão escolhe em que telas ela vale', async () => {
  useShell.setState({ shell: shell('C:\\p\\ui\\1600x900\\BasicChar.xml') })
  render(<><FilesPanel /><MenuHost /></>)
  fireEvent.click(await screen.findByTestId('resolution-scope'))
  fireEvent.click(await screen.findByText('1600 × 900 e todas as menores'))
  await waitFor(() => expect(bridge.call).toHaveBeenCalledWith('resolutions_set_scope', 'C:\\p\\ui\\1600x900\\BasicChar.xml', 'down'))
  fireEvent.contextMenu(document.querySelector('[data-file="1600x900/BasicChar.xml"]')!)
  expect(await screen.findByText('Vale em')).toBeTruthy()
  expect(screen.queryByText('Renomear…')).toBeNull()
})

it('reconhece a tela de uma versão pelo caminho', () => {
  expect(versionOf('C:/p/ui/1600x900/BasicChar.xml', 'C:\\p\\ui')).toEqual([1600, 900])
  expect(versionOf('C:\\p\\ui\\BasicChar.xml', 'C:\\p\\ui')).toBeNull()
  expect(versionOf('D:\\1600x900\\BasicChar.xml', 'C:\\p\\ui')).toBeNull()
})
