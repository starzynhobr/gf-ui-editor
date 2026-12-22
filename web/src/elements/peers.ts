// Controles que se repetem em cada linha ou coluna da janela (o ícone de ouro de cada item, por exemplo).
import type { CanvasDocument, CanvasElement } from '../bridge'

const NEAR = 12 // px: uma linha já arrastada um pouco ainda conta como da mesma coluna

function look({ kind, texture, uv, geometry, text_props }: CanvasElement): string {
  return JSON.stringify([kind, texture?.toLowerCase(), uv, geometry[2], geometry[3], text_props.FontColor, text_props.TextAlign])
}

/** Índices dos controles iguais aos selecionados, na mesma coluna de cada um (ou na mesma linha, se não há coluna). */
export function peersOf(doc: CanvasDocument, selection: number[]): number[] {
  const found = new Set(selection)
  for (const index of selection) {
    const element = doc.elements[index]
    if (!element || index === 0) continue
    const same = doc.elements.filter((other) => other.index !== 0 && other.index !== index && look(other) === look(element))
    const near = (axis: 0 | 1) => same.filter((other) => Math.abs(other.geometry[axis] - element.geometry[axis]) <= NEAR)
    const column = near(0)
    for (const other of column.length ? column : near(1)) found.add(other.index)
  }
  return [...found]
}
