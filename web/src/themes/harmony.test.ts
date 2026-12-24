import { describe, expect, it } from 'vitest'
import { HARMONY_IDS, harmonyRecipe, hexToOklch, oklchToHex } from './harmony'
import { DEFAULT_RECIPE_V2 } from './recipe'
import { contrastRatio } from './shapes'

const BASES = ['#ffc729', '#ff0000', '#0000ff', '#00ff00', '#ff00ff', '#7c4ce0', '#808080', '#000000', '#ffffff']

describe('combinar cores', () => {
  it('converte ida e volta sem mudar a cor', () => {
    for (const hex of BASES) expect(oklchToHex(...hexToOklch(hex))).toBe(hex)
  })

  it('qualquer cor e padrão dá texto legível, claro ou escuro', () => {
    for (const base of BASES) {
      for (const id of HARMONY_IDS) {
        for (const tone of ['dark', 'light'] as const) {
          const r = harmonyRecipe(DEFAULT_RECIPE_V2, base, id, tone)
          expect(contrastRatio(r.text.color, r.window.panel)).toBeGreaterThan(4.5)
          expect(contrastRatio(r.text.titleColor, r.title.top)).toBeGreaterThan(4.5)
          expect(contrastRatio(r.title.lineColor, r.window.color)).toBeGreaterThan(2)
        }
      }
    }
  })

  it('mantém as formas e o que está travado', () => {
    const r = harmonyRecipe(DEFAULT_RECIPE_V2, '#ffc729', 'complementary', 'dark', { title: true })
    expect(r.title).toEqual(DEFAULT_RECIPE_V2.title)
    expect(r.corners.shape).toBe(DEFAULT_RECIPE_V2.corners.shape)
    expect(r.pattern.kind).toBe(DEFAULT_RECIPE_V2.pattern.kind)
    expect(r.window.border).toBe('#ffc729')
  })
})
