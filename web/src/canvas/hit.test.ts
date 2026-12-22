import { expect, it } from 'vitest'
import type { CanvasDocument, CanvasElement, CanvasRect } from '../bridge'
import { peersOf } from '../elements/peers'
import { sceneRows } from './drawScene'
import { hitRows } from './geometry'

const element = (index: number, id: string, kind: string, geometry: CanvasRect, uv: CanvasRect | null, color?: string) => ({
  index, id, kind, geometry, uv, texture: uv ? 'main.dds' : null, parent: null, visible: true, text_props: color ? { FontColor: color } : {},
}) as unknown as CanvasElement

// Como a casa de leilão: preço, ícone e número de cada linha embaixo de um texto vazio que cobre a linha.
const elements = [element(0, '1', 'window', [0, 0, 492, 462], [0, 0, 492, 462])]
for (let line = 0; line < 3; line += 1) {
  const y = 100 + line * 37
  elements.push(
    element(elements.length, `15${line}2`, 'panel', [365, y, 97, 16], [0, 516, 97, 16]),
    element(elements.length + 1, `15${line}0`, 'panel', [399, y + 3, 10, 10], [717, 77, 10, 10]),
    element(elements.length + 2, `15${line}1`, 'panel', [424, y + 3, 10, 10], [751, 77, 10, 10]),
    element(elements.length + 3, `35${line}0`, 'text', [399, y + 8, 0, 0], null, '65535'),
    element(elements.length + 4, `40${line}0`, 'slot', [144, y, 32, 32], null),
  )
}
for (let line = 0; line < 3; line += 1) elements.push(element(elements.length, `36${line}0`, 'text', [142, 98 + line * 37, 321, 36], null))
const doc = { elements, preview: { offsets: [], content: null } } as unknown as CanvasDocument
const rows = sceneRows(doc, false)
const number = ({ element: { id }, box: [x, y] }: (typeof rows)[number]): CanvasRect | undefined =>
  id.startsWith('35') ? [x - 36, y - 4, 35, 8] : undefined
const ids = (x: number, y: number) => hitRows(rows, [x, y], number).map((row) => row.element.id)

it('o texto transparente que cobre a linha cede o clique ao que está embaixo', () => {
  expect(ids(404, 108)).toEqual(['1500', '1502', '3600', '1']) // ícone, preço, linha, janela (ordem do Alt+clique)
  expect(ids(380, 108)[0]).toBe('3500') // o número desenhado, mesmo com o controle de tamanho 0
  expect(ids(160, 110)[0]).toBe('4000') // slot vazio menor
  expect(ids(250, 110)[0]).toBe('3600') // sem nada embaixo além da janela
})

it('um controle com textura por cima continua ganhando', () => {
  const cover = element(1, '9', 'panel', [0, 0, 400, 400], [0, 0, 10, 10])
  const small = element(0, '8', 'panel', [10, 10, 5, 5], [0, 0, 10, 10])
  const covered = sceneRows({ elements: [small, cover], preview: { offsets: [] } } as unknown as CanvasDocument, false)
  expect(hitRows(covered, [12, 12])[0].element.id).toBe('9')
})

it('seleciona o mesmo controle de todas as linhas, mesmo com uma já arrastada', () => {
  const moved = { ...doc, elements: elements.map((item) => (item.id === '1510' ? { ...item, geometry: [403, 140, 10, 10] as CanvasRect } : item)) }
  const index = (id: string) => elements.findIndex((item) => item.id === id)
  const names = (indexes: number[]) => indexes.map((item) => elements[item].id).sort()
  expect(names(peersOf(moved, [index('1500')]))).toEqual(['1500', '1510', '1520'])
  expect(names(peersOf(moved, [index('1500'), index('3500')]))).toEqual(['1500', '1510', '1520', '3500', '3510', '3520'])
  expect(peersOf(doc, [0])).toEqual([0])
})
