import { describe, expect, it } from 'vitest'
import { applicableRecipe, applyWithLocks, DESIGN_PRESETS, validateRecipeV2 } from './recipe'

const capitania = DESIGN_PRESETS.find((preset) => preset.recipe.name === 'Capitania')!.recipe

describe('applicableRecipe', () => {
  it('tira da cena o que o motor ainda não aplica', () => {
    const shown = applicableRecipe(capitania, new Set(['window', 'hud', 'text']), { hud: ['hp', 'mp', 'exp'], text: ['color', 'titleColor'] })
    expect(shown.hud).toMatchObject({ photo: 'square', targetPhoto: 'square', hp: capitania.hud.hp, exp: capitania.hud.exp })
    expect(shown.character.image).toBeNull()
    expect(shown.text).toEqual({ ...capitania.text, sign: '' })
    expect(shown.window).toBe(capitania.window)
  })

  it('mostra tudo quando todos os módulos estão liberados', () => {
    expect(applicableRecipe(capitania, new Set(['hud', 'character', 'icons', 'text']), {})).toEqual(capitania)
  })
})

describe('imagens de fundo', () => {
  const image = 'data:image/jpeg;base64,AAAA'

  it('sobrevivem à validação e à troca de estilo', () => {
    const mine = validateRecipeV2({ ...capitania, images: { Shop: { image, opacity: 40 }, Gallery: { image: 'https://site/x.png' } } })
    expect(mine.images).toEqual({ Shop: { image, area: 'window', opacity: 40, veil: 30, x: 50, y: 50, zoom: 100 } })
    expect(applyWithLocks(mine, DESIGN_PRESETS[0].recipe, {}).images).toEqual(mine.images)
  })
})

it('a placa embaixo continua embaixo ao trocar de estilo', () => {
  const mine = validateRecipeV2({ ...capitania, hud: { ...capitania.hud, place: 'bottom' } })
  expect(applyWithLocks(mine, DESIGN_PRESETS[0].recipe, {}).hud.place).toBe('bottom')
  expect(validateRecipeV2({ hud: { place: 'lado' } }).hud.place).toBe('top')
})
