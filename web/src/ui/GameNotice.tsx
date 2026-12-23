// O jogo para o qual a comparação foi feita, destacado no meio da frase para não passar batido.
import { Fragment } from 'react'

const GAME = 'Grand Fantasia Violet'

/** Roxo fixo: o destaque é do jogo, não do tema do editor. */
export function GameBadge() {
  return <strong className="rounded-md bg-[#6d3fd1] px-1.5 py-0.5 font-semibold whitespace-nowrap text-white">{GAME}</strong>
}

/** Frase traduzida com `{game}` no lugar do nome do jogo. */
export function GameText({ text }: { text: string }) {
  return text.split('{game}').map((part, index) => (
    <Fragment key={index}>
      {index > 0 && <GameBadge />}
      {part}
    </Fragment>
  ))
}
