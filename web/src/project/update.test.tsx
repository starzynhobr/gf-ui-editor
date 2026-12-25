import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const tools = vi.hoisted(() => ({ uiNews: vi.fn(), uiUpdate: vi.fn(), uiCheck: vi.fn(), windowRebuildOptions: vi.fn(), windowRebuild: vi.fn() }))
vi.mock('./toolsApi', () => ({ toolsApi: tools }))
vi.mock('../actions', async (original) => ({ ...(await original<typeof import('../actions')>()), refreshShell: vi.fn(async () => ({})), openXml: vi.fn(), publishToGame: vi.fn() }))

import { publishToGame } from '../actions'
import { useShell } from '../store'
import { DialogHost } from '../ui/dialogs'
import { openUiUpdate, openWindowRebuild } from './flows'

afterEach(cleanup)

const files = (count: number) => Array.from({ length: count }, (_, index) => ({ file: `J${index}.xml`, ids: ['5'] }))

beforeEach(() => {
  vi.clearAllMocks()
  useShell.setState({ shell: { project: { root: 'C:\\p', ui_dir: 'C:\\p\\ui' }, open_path: null } as never })
  tools.uiUpdate.mockResolvedValue({ files: ['Nova.xml'], controls: 3, backup: 'v', open_affected: false })
  render(<DialogHost />)
})

it('acrescenta só o que ficou marcado e oferece enviar', async () => {
  tools.uiNews.mockResolvedValue({
    controls: [{ file: 'BasicChar.xml', ids: ['5130'] }, { file: 'Menu.xml', ids: ['8112'] }],
    windows: [{ file: 'Nova.xml', paintable: true }, { file: 'Dificil.xml', paintable: false }],
  })
  const done = openUiUpdate()
  fireEvent.click(await screen.findByLabelText('Menu.xml'))
  expect(screen.queryByLabelText('Dificil.xml')).toBeNull()
  expect(screen.queryByTestId('ui-update-old')).toBeNull()
  fireEvent.click(screen.getByTestId('ui-update-apply'))
  fireEvent.click(await screen.findByText('Enviar para o jogo'))
  await done
  expect(tools.uiUpdate).toHaveBeenCalledWith(['BasicChar.xml'], ['Nova.xml'])
  expect(publishToGame).toHaveBeenCalledTimes(1)
  expect(tools.uiCheck).not.toHaveBeenCalled()
})

it('sem novidade só avisa que está em dia', async () => {
  tools.uiNews.mockResolvedValue({ controls: [], windows: [{ file: 'Dificil.xml', paintable: false }] })
  const done = openUiUpdate()
  await screen.findByText('Sua UI já tem tudo o que o jogo pede.')
  expect(screen.queryByTestId('ui-update-apply')).toBeNull()
  fireEvent.click(screen.getByText('Fechar'))
  await done
  expect(tools.uiUpdate).not.toHaveBeenCalled()
})

it('UI antiga recomenda o Consertar UI', async () => {
  tools.uiNews.mockResolvedValue({ controls: files(8), windows: [] })
  const done = openUiUpdate()
  await screen.findByTestId('ui-update-old')
  expect(screen.getByTestId('ui-update-repair').className).toContain('btn-primary')
  fireEvent.click(screen.getByText('Fechar'))
  await done
})

it('refaz uma janela só, com a arte escolhida', async () => {
  tools.windowRebuildOptions.mockResolvedValue({ paint: true, copy: true })
  tools.windowRebuild.mockResolvedValue({ files: ['Nova.xml'], backup: 'v', open_affected: true })
  const done = openWindowRebuild('C:\\p\\ui\\Nova.xml')
  await screen.findByText('Nas cores desta UI')
  fireEvent.click(screen.getByText('Com a arte da Violet'))
  await done
  expect(tools.windowRebuild).toHaveBeenCalledWith('C:\\p\\ui\\Nova.xml', 'copy')
})
