import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import Banners from './Banners'
import { useTextUpdates } from './textUpdates'

vi.mock('../ui/animate', () => ({ useListAnimation: () => undefined }))

afterEach(() => {
  cleanup()
  useTextUpdates.setState({ report: null, dismissed: false })
})

it('mostra o aviso de idioma sem oferecer reenvio das edições guardadas em outro idioma', () => {
  useTextUpdates.setState({
    report: {
      game_language: 'en',
      previous_language: 'pt',
      other_languages: { pt: 2 },
      update: null,
      reverted: [],
      official_changed: [],
      missing: [],
    },
  })
  render(<Banners />)
  const banner = within(screen.getByTestId('text-updates-banner'))
  expect(banner.getByText(/2 edição.*português.*O jogo está em inglês/)).toBeTruthy()
  expect(banner.getByRole('button', { name: 'Entendi' })).toBeTruthy()
  expect(banner.queryByRole('button', { name: 'Reenviar edições' })).toBeNull()
})
