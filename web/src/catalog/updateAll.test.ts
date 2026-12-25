import { beforeEach, expect, it, vi } from 'vitest'

const update = vi.hoisted(() => vi.fn())
const dialogs = vi.hoisted(() => ({ ask: vi.fn(), confirm: vi.fn(), message: vi.fn() }))
vi.mock('./catalogApi', async (original) => {
  const real = await original<typeof import('./catalogApi')>()
  return { ...real, catalogApi: { ...real.catalogApi, update } }
})
vi.mock('../ui/dialogs', async (original) => ({ ...(await original<typeof import('../ui/dialogs')>()), ...dialogs }))

import { useShell } from '../store'
import { updateAllInstalled } from './actions'

const rows = ['a', 'b', 'c'].map((root) => ({ root, name: root.toUpperCase(), version: '2.0.0' }))

beforeEach(() => {
  vi.clearAllMocks()
  dialogs.confirm.mockResolvedValue(true)
  update.mockImplementation(async (root: string, force: boolean) => {
    if (root === 'b' && !force) return { error: 'local_changes', details: { files: ['Menu.xml'] } }
    if (root === 'c') return { error: 'offline' }
    return { ok: true, version: '2.0.0', state: useShell.getState().shell }
  })
})

it('projeto editado fica como está se a pessoa não mandar; a falha de uma não para as outras', async () => {
  dialogs.ask.mockResolvedValue({ choice: 'no' })
  expect(await updateAllInstalled(rows)).toBe(true)
  expect(update.mock.calls).toEqual([['a', false], ['b', false], ['c', false]])
  expect(dialogs.message.mock.calls[0][2]).toContain('C')
})

it('com "mesmo assim", só o editado é forçado', async () => {
  dialogs.ask.mockResolvedValue({ choice: 'yes' })
  await updateAllInstalled(rows)
  expect(update.mock.calls.slice(3)).toEqual([['b', true]])
})

it('cancelar não atualiza nada', async () => {
  dialogs.confirm.mockResolvedValue(false)
  expect(await updateAllInstalled(rows)).toBe(false)
  expect(update).not.toHaveBeenCalled()
})
