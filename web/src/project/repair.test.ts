import { beforeEach, expect, it, vi } from 'vitest'

const tools = vi.hoisted(() => ({ uiCheck: vi.fn(), uiCheckFix: vi.fn(), uiCheckRecord: vi.fn(), officialFixAll: vi.fn() }))
const dialog = vi.hoisted(() => ({ openUiCheckDialog: vi.fn() }))
vi.mock('./toolsApi', () => ({ toolsApi: tools }))
vi.mock('./UiCheckDialog', () => dialog)
vi.mock('../ui/dialogs', async (original) => ({
  ...(await original<typeof import('../ui/dialogs')>()),
  message: vi.fn(),
  ask: vi.fn(),
  withProgress: (_title: string, work: () => unknown) => work(),
}))
vi.mock('../actions', async (original) => ({ ...(await original<typeof import('../actions')>()), refreshShell: vi.fn(async () => ({})), publishToGame: vi.fn() }))

import { publishToGame } from '../actions'
import { useUi } from '../shell/uiState'
import { useShell } from '../store'
import { ask } from '../ui/dialogs'
import { openUiCheck } from './flows'

const issue = (kind: string, file: string, fixable = true) => ({ kind, file, ids: [], texture: '', inherited: false, fixable, path: file })

beforeEach(() => {
  vi.clearAllMocks()
  useUi.setState({ flags: {} })
  vi.mocked(ask).mockResolvedValue({ choice: 'go', checked: false })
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

it('sem a UI de referência não conserta: explica e deixa tentar de novo', async () => {
  tools.uiCheck.mockResolvedValue({ no_reference: true, detail: 'SSL' })
  vi.mocked(ask).mockResolvedValueOnce({ choice: 'go', checked: false }).mockResolvedValueOnce({ choice: 'retry', checked: false }).mockResolvedValueOnce({ choice: 'close', checked: false })
  await openUiCheck()
  expect(tools.uiCheck).toHaveBeenCalledTimes(2)
  expect(vi.mocked(ask).mock.calls[1][0].detail).toContain('SSL')
  expect(dialog.openUiCheckDialog).not.toHaveBeenCalled()
  expect(tools.uiCheckFix).not.toHaveBeenCalled()
})

it('depois de consertar oferece enviar para o jogo', async () => {
  tools.uiCheck.mockResolvedValue({ missing: [], issues: [issue('guide_lines', 'main.dds')] })
  dialog.openUiCheckDialog.mockResolvedValue({ fix: [0], controls: [] })
  vi.mocked(ask).mockResolvedValueOnce({ choice: 'go', checked: false }).mockResolvedValueOnce({ choice: 'close', checked: false })
  await openUiCheck()
  expect(publishToGame).not.toHaveBeenCalled()
  vi.mocked(ask).mockResolvedValueOnce({ choice: 'go', checked: false }).mockResolvedValueOnce({ choice: 'send', checked: false })
  await openUiCheck()
  expect(publishToGame).toHaveBeenCalledTimes(1)
})

it('cancelar o aviso não verifica nem muda nada', async () => {
  vi.mocked(ask).mockResolvedValue({ choice: null, checked: true })
  await openUiCheck()
  expect(tools.uiCheck).not.toHaveBeenCalled()
  expect(useUi.getState().flags.repair_notice_game_seen).toBeUndefined()
})

it('o aviso aparece toda vez até a pessoa marcar para não mostrar', async () => {
  tools.uiCheck.mockResolvedValue({ missing: [], issues: [] })
  dialog.openUiCheckDialog.mockResolvedValue(null)
  await openUiCheck()
  vi.mocked(ask).mockResolvedValue({ choice: 'go', checked: true })
  await openUiCheck()
  expect(ask).toHaveBeenCalledTimes(2)
  await openUiCheck()
  expect(ask).toHaveBeenCalledTimes(2)
  expect(tools.uiCheck).toHaveBeenCalledTimes(3)
})
