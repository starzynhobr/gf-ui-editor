import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

const bridge = vi.hoisted(() => ({ handler: null as null | ((payload: unknown) => void) }))
vi.mock('../bridge', async (original) => ({
  ...(await original<typeof import('../bridge')>()),
  on: (event: string, handler: (payload: unknown) => void) => {
    if (event === 'progress') bridge.handler = handler
    return () => undefined
  },
}))

import { useShell } from '../store'
import ProgressOverlay from './ProgressOverlay'

afterEach(cleanup)

it('mostra o que está sendo feito e quantos já foram', () => {
  useShell.setState({ progress: { label: 'Mandando para a Lixeira…', done: 0, total: 0 } })
  render(<ProgressOverlay />)
  act(() => bridge.handler?.({ done: 3, total: 37, detail: 'STZ Sakura' }))
  const text = screen.getByTestId('progress').textContent
  expect(text).toContain('Mandando para a Lixeira…')
  expect(text).toContain('STZ Sakura')
  expect(text).toContain('3 / 37')
  act(() => useShell.setState({ progress: null }))
})
