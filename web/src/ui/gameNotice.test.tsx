import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { GameText } from './GameNotice'

it('destaca o jogo no meio da frase, sem perder o texto em volta', () => {
  const { container } = render(<GameText text="Feito para o {game}. Não use em outros." />)
  expect(container.textContent).toBe('Feito para o Grand Fantasia Violet. Não use em outros.')
  expect(screen.getByText('Grand Fantasia Violet').tagName).toBe('STRONG')
})
