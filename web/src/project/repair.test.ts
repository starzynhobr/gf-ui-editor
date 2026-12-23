import { beforeEach, expect, it, vi } from 'vitest'

const tools = vi.hoisted(() => ({ uiCheck: vi.fn(), uiCheckFix: vi.fn(), uiCheckRecord: vi.fn(), officialFixAll: vi.fn() }))
const dialog = vi.hoisted(() => ({ openUiCheckDialog: vi.fn() }))
vi.mock('./toolsApi', () => ({ toolsApi: tools }))
vi.mock('./UiCheckDialog', () => dialog)
vi.mock('../ui/dialogs', async (original) => ({
  ...(await original<typeof import('../ui/dialogs')>()),
  message: vi.fn(),
  withProgress: (_title: string, work: () => unknown) => work(),
}))
vi.mock('../actions', async (original) => ({ ...(await original<typeof import('../actions')>()), refreshShell: vi.fn(async () => ({})) }))

import { useShell } from '../store'
import { openUiCheck } from './flows'

const issue = (kind: string, file: string, fixable = true) => ({ kind, file, ids: [], texture: '', inherited: false, fixable, path: file })

beforeEach(() => {
  vi.clearAllMocks()
  useShell.setState({ shell: { project: { root: 'C:\\p', ui_dir: 'C:\\p\\ui' }, open_path: null } as never })
  tools.officialFixAll.mockResolvedValue({ files: ['Menu.xml'], open_affected: false })
  tools.uiCheckFix.mockResolvedValue({ files: ['Shop.xml'], open_affected: false })
})

it('adiciona os controles, verifica de novo e conserta tudo menos o que foi desmarcado', async () => {
  tools.uiCheck
    .mockResolvedValueOnce({ missing: [{ file: 'Menu.xml', ids: ['8112'] }], issues: [issue('guide_lines', 'main.dds'), issue('shifted', 'Party.xml')] })
    .mockResolvedValueOnce({ missing: [], issues: [issue('old_layout', 'Shop.xml'), issue('shifted', 'Party.xml'), issue('guide_lines', 'main.dds'), issue('old_layout', 'Bar.xml', false)] })
  dialog.openUiCheckDialog.mockResolvedValue({ fix: [0], controls: ['Menu.xml'] })
  await openUiCheck()
  expect(tools.officialFixAll).toHaveBeenCalledWith(['Menu.xml'])
  expect(tools.uiCheckFix).toHaveBeenCalledWith([0, 2])
})

it('sem controles faltando conserta só o que foi escolhido, em uma verificação', async () => {
  tools.uiCheck.mockResolvedValueOnce({ missing: [], issues: [issue('guide_lines', 'main.dds'), issue('shifted', 'Party.xml')] })
  dialog.openUiCheckDialog.mockResolvedValue({ fix: [1], controls: [] })
  await openUiCheck()
  expect(tools.officialFixAll).not.toHaveBeenCalled()
  expect(tools.uiCheckFix).toHaveBeenCalledWith([1])
  expect(tools.uiCheck).toHaveBeenCalledTimes(1)
})
