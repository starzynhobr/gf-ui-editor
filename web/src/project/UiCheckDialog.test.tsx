import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { DialogHost } from '../ui/dialogs'
import { openUiCheckDialog } from './UiCheckDialog'
import type { UiCheck } from './toolsApi'

afterEach(cleanup)

const issue = { ids: ['204'], texture: 'main.dds', inherited: false, fixable: true, path: 'C:\\ui\\ItemMallHot.xml' }
const report: UiCheck = {
  family: 'violet',
  match: 98,
  base_available: true,
  missing: [{ file: 'Menu.xml', ids: ['8112'] }],
  issues: [
    { ...issue, kind: 'outside_window', file: 'ItemMallHot.xml' },
    { ...issue, kind: 'outside_texture', file: 'Cook.xml', fixable: false },
    { ...issue, kind: 'outside_texture', file: 'ElfBoxing.xml', inherited: true, fixable: false },
  ],
}

it('marca só o que dá para corrigir e separa os defeitos que a UI Violet também tem', async () => {
  render(<DialogHost />)
  const choice = openUiCheckDialog(report)
  expect((await screen.findByTestId('ui-check-family')).textContent).toContain('98%')
  expect(screen.getAllByRole('checkbox')).toHaveLength(2)
  expect(screen.queryByText('ElfBoxing.xml')).toBeNull()
  const manual = screen.getByTestId('ui-check-manual') as HTMLDetailsElement
  expect(manual.open).toBe(false)
  expect(manual.textContent).toContain('Cook.xml')
  expect(manual.contains(screen.getByText('ItemMallHot.xml'))).toBe(false)
  fireEvent.click(screen.getByTestId('ui-check-fix'))
  expect(await choice).toEqual({ fix: [0], controls: ['Menu.xml'] })
})
