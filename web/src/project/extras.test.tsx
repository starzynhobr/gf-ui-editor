import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { Extras } from './ExtrasDialog'
import { toolsApi, type GameExtra } from './toolsApi'

const KEY = 'effect/texture/algorism.dds'
const original: GameExtra = { key: KEY, edited: false, in_game: false, preview: 'data:image/png;base64,AA==', width: 256, height: 192 }

beforeEach(() => vi.restoreAllMocks())

it('troca a imagem, avisa que falta enviar e volta para a original', async () => {
  vi.spyOn(toolsApi, 'extrasChoose').mockResolvedValue({ items: [{ ...original, edited: true }] })
  const remove = vi.spyOn(toolsApi, 'extrasRemove').mockResolvedValue([original])
  render(<Extras initial={[original]} onDone={() => undefined} />)
  expect(screen.queryByText('Usar original')).toBeNull()
  await act(async () => void fireEvent.click(screen.getByText('Trocar…')))
  expect(screen.getByText('Falta enviar')).toBeTruthy()
  await act(async () => void fireEvent.click(screen.getByText('Usar original')))
  expect(remove).toHaveBeenCalledWith(KEY)
  expect(screen.getByText('Original')).toBeTruthy()
})
