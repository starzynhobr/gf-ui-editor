import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useThemeStudio, openThemeStudio, resetThemeStudio } from './index'
import type { ThemePreset, ThemeRecipe, ThemeSimple, ThemeStudioState } from './themeApi'

const bridge = vi.hoisted(() => ({
  call: vi.fn(),
  on: vi.fn(() => () => {}),
}))

const dialogs = vi.hoisted(() => ({
  confirm: vi.fn(async () => true),
  message: vi.fn(async () => {}),
  prompt: vi.fn(async () => null),
}))

vi.mock('../bridge', async (original) => ({
  ...(await original<typeof import('../bridge')>()),
  call: bridge.call,
  on: bridge.on,
}))

vi.mock('../ui/dialogs', () => dialogs)

const { default: ThemeStudioHost } = await import('./ThemeStudioHost')

function sampleSimple(name: string, surface: string, accent: string, mode: 'dark' | 'light' = 'dark'): ThemeSimple {
  return {
    name,
    base: 'modern',
    mode,
    surface,
    accent,
    trim: '',
    finish: 'neumorphic',
    hp_mode: 'default',
    hp_color: '#D92E47',
    mp_color: '#1B68DB',
    xml_font_sync: true,
  }
}

function sampleV1Recipe(name: string, surface: string, accent: string, mode: 'dark' | 'light' = 'dark'): ThemeRecipe {
  return {
    name,
    base_type: 'ui_violet',
    mode,
    palette: {
      main_surface: surface,
      secondary_surface: '#14161B',
      recessed_slot: '#0E1014',
      outer_trim: '#2A2F3B',
      scrollbar_thumb: accent,
      gradient_stops: [[0, accent], [1, accent]],
    },
  }
}

function samplePresets(): ThemePreset[] {
  return [
    {
      id: 'frost_white',
      name: 'Frost White',
      base: 'modern',
      mode: 'light',
      swatches: ['#F5F9FC', '#1487CE', '#CFE0EE'],
      simple: sampleSimple('Frost White', '#F5F9FC', '#1487CE', 'light'),
      recipe: sampleV1Recipe('Frost White', '#F5F9FC', '#1487CE', 'light'),
    },
    {
      id: 'red_velvet',
      name: 'Red Velvet',
      base: 'modern',
      mode: 'dark',
      swatches: ['#1E1F24', '#991321', '#2C2E34'],
      simple: sampleSimple('Red Velvet', '#1E1F24', '#991321', 'dark'),
      recipe: sampleV1Recipe('Red Velvet', '#1E1F24', '#991321', 'dark'),
    },
    {
      id: 'emerald_dark',
      name: 'Emerald Dark',
      base: 'modern',
      mode: 'dark',
      swatches: ['#181D22', '#10A352', '#28303A'],
      simple: sampleSimple('Emerald Dark', '#181D22', '#10A352', 'dark'),
      recipe: sampleV1Recipe('Emerald Dark', '#181D22', '#10A352', 'dark'),
    },
  ]
}

function makeStudioState(overrides: Partial<ThemeStudioState> = {}): ThemeStudioState {
  const presets = samplePresets()
  return {
    has_project: true,
    project_name: 'Meu Projeto',
    is_studio_project: true,
    saved_recipe: {
      simple: presets[1].simple,
      recipe: presets[1].recipe,
    },
    missing_atlases: [],
    sampled_palette: null,
    presets,
    atlases: [{ file: 'uiobj02.dds', label: 'Janelas e botões (uiobj02)' }],
    modules: ['window', 'pattern', 'buttons', 'hud', 'text'],
    module_controls: {
      window: ['fill', 'color', 'color2', 'border'],
      pattern: ['kind', 'strength', 'size'],
      buttons: ['color'],
      hud: ['hp', 'mp'],
      text: ['xml_font_sync'],
    },
    studio_all: false,
    busy: false,
    has_backup: false,
    bases: {
      modern: { ready: true, source: 'cached_violet', count: 12, needs: null, has_xmls: true },
      official: { ready: true, source: 'official_cache', count: 12, needs: null, has_xmls: true },
      current: { ready: true, source: 'project_current', count: 12, needs: null, has_xmls: true },
    },
    ...overrides,
  }
}

const ALL_MODULES_STATE = (): ThemeStudioState =>
  makeStudioState({
    is_studio_project: false,
    saved_recipe: null,
    modules: [
      'window',
      'title',
      'corners',
      'pattern',
      'buttons',
      'topButtons',
      'slots',
      'character',
      'hud',
      'icons',
      'text',
      'windows',
    ],
    module_controls: {},
    studio_all: true,
  })

function setupBridge(state: ThemeStudioState) {
  bridge.call.mockImplementation(async (method: string, ...args: unknown[]) => {
    if (method === 'theme_studio_state') return state
    if (method === 'theme_studio_derive') {
      const s = (args[0] ?? {}) as ThemeSimple
      return { recipe: sampleV1Recipe(s.name || 'Tema', s.surface || '#181B22', s.accent || '#7C4CE0', s.mode || 'dark') }
    }
    if (method === 'theme_studio_create_project') return { started: true }
    if (method === 'theme_studio_apply') return { started: true }
    if (method === 'theme_studio_scene') {
      return {
        width: 1200,
        height: 658,
        image: 'data:image/png;base64,AA==',
        spots: [
          { module: 'window', window: 'Inventory', x: 0, y: 0, w: 400, h: 300 },
          { module: 'title', window: 'Inventory', x: 0, y: 0, w: 400, h: 24 },
          { module: 'slots', window: 'Inventory', x: 40, y: 140, w: 32, h: 32 },
        ],
      }
    }
    return {}
  })
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class {
    observe() {}
    disconnect() {}
  })
  bridge.call.mockReset()
  bridge.on.mockClear()
  dialogs.confirm.mockClear()
  dialogs.message.mockClear()
  resetThemeStudio()
})

afterEach(() => {
  act(() => resetThemeStudio())
  cleanup()
  vi.unstubAllGlobals()
})

describe('ThemeStudioHost', () => {
  it('mostra apenas os módulos e controles liberados pela ponte', async () => {
    setupBridge(makeStudioState())
    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    const rail = await screen.findByTestId('studio-rail')
    await waitFor(() => expect(rail.querySelector('[data-part-id="window"]')).toBeTruthy())

    expect(rail.querySelector('[data-part-id="base"]')).toBeTruthy()
    expect(rail.querySelector('[data-part-id="pattern"]')).toBeTruthy()
    expect(rail.querySelector('[data-part-id="buttons"]')).toBeTruthy()
    expect(rail.querySelector('[data-part-id="hud"]')).toBeTruthy()
    expect(rail.querySelector('[data-part-id="text"]')).toBeTruthy()

    // Módulos não aplicados pelo motor atual não aparecem.
    expect(rail.querySelector('[data-part-id="corners"]')).toBeNull()
    expect(rail.querySelector('[data-part-id="title"]')).toBeNull()
    expect(rail.querySelector('[data-part-id="slots"]')).toBeNull()
    expect(rail.querySelector('[data-part-id="character"]')).toBeNull()
    expect(rail.querySelector('[data-part-id="icons"]')).toBeNull()

    // "Vale para" não aparece sem o módulo windows.
    expect(screen.queryByTestId('studio-scope-select')).toBeNull()

    // Em Botões, apenas Cor aparece (Formato/Preenchimento ficam ocultos).
    fireEvent.click(rail.querySelector('[data-part-id="buttons"]')!)
    expect(screen.getByText('Cor')).toBeTruthy()
    expect(screen.queryByText('Formato')).toBeNull()
  })

  it('clicar numa peça da cena abre a parte correspondente nos ajustes', async () => {
    setupBridge(ALL_MODULES_STATE())
    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    const image = await screen.findByAltText('Janelas do jogo com o seu tema')
    // As duas peças ficam debaixo do mouse: vale a menor, que vem por último.
    fireEvent.click(image, { clientX: 50, clientY: 15 })

    const inspector = screen.getByTestId('studio-inspector')
    expect(inspector.querySelector('h2')?.textContent).toBe('Topo')

    fireEvent.click(image, { clientX: 50, clientY: 150 })
    expect(inspector.querySelector('h2')?.textContent).toBe('Slots e campos')
  })

  it('ajuste de uma janela só (Vale para) grava em recipeV2.windows e limpa ao resetar', async () => {
    setupBridge(ALL_MODULES_STATE())
    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    await waitFor(() => expect(screen.getByTestId('studio-scope-select')).toBeTruthy())
    // Seleciona "Topo" e muda o escopo para Mochila (Inventory).
    fireEvent.click(document.querySelector('[data-part-id="title"]')!)
    const scopeSelect = screen.getByTestId('studio-scope-select') as HTMLSelectElement
    fireEvent.change(scopeSelect, { target: { value: 'Inventory' } })

    const topColor = screen.getByLabelText(/Cor de cima/i) as HTMLInputElement
    fireEvent.change(topColor, { target: { value: '#123456' } })

    const state = useThemeStudio.getState().recipeV2
    expect(state.windows.Inventory?.title?.top).toBe('#123456')
    expect(state.title.top).not.toBe('#123456')

    const resetBtn = screen.getByText('Voltar a seguir as outras janelas')
    fireEvent.click(resetBtn)
    expect(useThemeStudio.getState().recipeV2.windows.Inventory).toBeUndefined()
  })

  it('cadeado protege a parte travada ao clicar em Sortear', async () => {
    setupBridge(ALL_MODULES_STATE())
    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    await waitFor(() => expect(document.querySelector('[data-lock-id="window"]')).toBeTruthy())
    const beforeWindow = { ...useThemeStudio.getState().recipeV2.window }
    fireEvent.click(document.querySelector('[data-lock-id="window"]')!)

    // Roda vários sorteios: a parte travada jamais muda.
    for (let i = 0; i < 6; i += 1) {
      fireEvent.click(screen.getByTestId('studio-randomize'))
    }
    expect(useThemeStudio.getState().recipeV2.window).toEqual(beforeWindow)
  })

  it('desfazer (botão e Ctrl+Z) reverte mudanças e agrupa arraste em um único passo', async () => {
    setupBridge(ALL_MODULES_STATE())
    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    await waitFor(() => expect(document.querySelector('[data-part-id="corners"]')).toBeTruthy())
    fireEvent.click(document.querySelector('[data-part-id="corners"]')!)
    const initialSize = useThemeStudio.getState().recipeV2.corners.size

    const range = screen.getByLabelText(/Tamanho/i) as HTMLInputElement
    // Simula arraste contínuo: 3 mudanças antes de soltar o ponteiro.
    fireEvent.change(range, { target: { value: '16' } })
    fireEvent.change(range, { target: { value: '18' } })
    fireEvent.change(range, { target: { value: '20' } })
    fireEvent.pointerUp(range)
    expect(useThemeStudio.getState().recipeV2.corners.size).toBe(20)

    // Um único Ctrl+Z dentro do diálogo desfaz o arraste inteiro.
    const dialog = screen.getByTestId('theme-studio-dialog')
    fireEvent.keyDown(dialog, { key: 'z', ctrlKey: true })
    expect(useThemeStudio.getState().recipeV2.corners.size).toBe(initialSize)

    // Botão Desfazer fica desabilitado com histórico vazio.
    expect((screen.getByTestId('studio-undo') as HTMLButtonElement).disabled).toBe(true)
  })

  it('preset aplica a paleta escolhida na receita e no estado', async () => {
    setupBridge(makeStudioState())
    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    await waitFor(() => expect(document.querySelector('[data-preset-id="emerald_dark"]')).toBeTruthy())
    fireEvent.click(document.querySelector('[data-preset-id="emerald_dark"]')!)

    expect(useThemeStudio.getState().activePresetId).toBe('emerald_dark')
    expect(useThemeStudio.getState().simple.accent).toBe('#10A352')
    expect(useThemeStudio.getState().recipeV2.buttons.color).toBe('#10a352')
  })

  it('criar projeto e atualizar este projeto chamam a ponte com receita v1, simple e recipe_v2', async () => {
    setupBridge(makeStudioState())
    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    await waitFor(() => expect(screen.getByTestId('studio-open-create')).toBeTruthy())
    fireEvent.click(screen.getByTestId('studio-open-create'))

    const nameInput = screen.getByTestId('studio-project-name-input') as HTMLInputElement
    fireEvent.change(nameInput, { target: { value: 'STZ Teste' } })
    fireEvent.click(screen.getByTestId('theme-studio-create'))

    await waitFor(() =>
      expect(bridge.call).toHaveBeenCalledWith(
        'theme_studio_create_project',
        'STZ Teste',
        expect.objectContaining({ palette: expect.any(Object) }),
        expect.objectContaining({ name: 'STZ Teste' }),
        expect.objectContaining({
          inherit_layout: true,
          recipe_v2: expect.objectContaining({ schema: 2, name: 'STZ Teste' }),
        }),
      ),
    )

    // Reseta busy (no teste o mock não dispara theme_done) simulando segundo fluxo em projeto novo.
    act(() => resetThemeStudio())
    cleanup()
    bridge.call.mockClear()
    setupBridge(makeStudioState())
    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    await waitFor(() => expect(screen.getByTestId('studio-open-create')).toBeTruthy())
    fireEvent.click(screen.getByTestId('studio-open-create'))
    fireEvent.click(screen.getByTestId('theme-studio-apply'))

    await waitFor(() =>
      expect(bridge.call).toHaveBeenCalledWith(
        'theme_studio_apply',
        expect.objectContaining({ palette: expect.any(Object) }),
        expect.objectContaining({
          mode: 'full',
          simple: expect.any(Object),
          recipe_v2: expect.objectContaining({ schema: 2 }),
        }),
      ),
    )
  })

  it('exporta JSON v2 e importa tanto receita v2 quanto receita v1 antiga', async () => {
    setupBridge(makeStudioState())
    const createUrl = vi.fn(() => 'blob:mock-recipe')
    const revokeUrl = vi.fn()
    vi.stubGlobal('URL', { createObjectURL: createUrl, revokeObjectURL: revokeUrl })
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    const rail = await screen.findByTestId('studio-rail')
    await waitFor(() => expect(rail.querySelector('[data-part-id="base"]')).toBeTruthy())
    fireEvent.click(rail.querySelector('[data-part-id="base"]')!)

    // Exportar JSON
    fireEvent.click(screen.getByTestId('studio-export-json'))
    expect(createUrl).toHaveBeenCalledTimes(1)
    expect(clickSpy).toHaveBeenCalledTimes(1)
    clickSpy.mockRestore()

    const fileInput = screen.getByTestId('studio-import-json-input') as HTMLInputElement

    // Importar JSON v2
    const v2Json = JSON.stringify({
      schema: 2,
      name: 'Tema Importado V2',
      window: { fill: 'flat', color: '#223344', color2: '#112233', border: '#aabbcc' },
      buttons: { color: '#ff5500' },
    })
    const v2File = new File([v2Json], 'v2.json', { type: 'application/json' })
    Object.defineProperty(v2File, 'text', { value: async () => v2Json })
    fireEvent.change(fileInput, { target: { files: [v2File] } })

    await waitFor(() => expect(useThemeStudio.getState().recipeV2.name).toBe('Tema Importado V2'))
    expect(useThemeStudio.getState().recipeV2.window.color).toBe('#223344')
    expect(useThemeStudio.getState().simple.accent).toBe('#FF5500')

    // Importar JSON v1 legado
    const v1Json = JSON.stringify(sampleV1Recipe('Legado Azul', '#112233', '#00AAFF', 'dark'))
    const v1File = new File([v1Json], 'v1.json', { type: 'application/json' })
    Object.defineProperty(v1File, 'text', { value: async () => v1Json })
    fireEvent.change(fileInput, { target: { files: [v1File] } })

    await waitFor(() => expect(useThemeStudio.getState().recipeV2.name).toBe('Legado Azul'))
    expect(useThemeStudio.getState().recipe?.name).toBe('Legado Azul')
  })

  it('trocar de base atualiza os módulos sem perder os ajustes e mostra os 6 presets do desenho sem repetidos na Moderna', async () => {
    const presetsWithBlueprint: ThemePreset[] = [
      ...samplePresets(),
      {
        id: 'blueprint',
        name: 'Blueprint',
        base: 'modern',
        mode: 'dark',
        swatches: ['#0E2036', '#2C86BF', '#0E2036'],
        simple: sampleSimple('Blueprint', '#0E2036', '#2C86BF', 'dark'),
        recipe: sampleV1Recipe('Blueprint', '#0E2036', '#2C86BF', 'dark'),
      },
    ]

    bridge.call.mockImplementation(async (method: string, ...args: unknown[]) => {
      if (method === 'theme_studio_state') {
        const base = args[0] as string
        if (base === 'official') {
          return makeStudioState({
            has_project: false,
            is_studio_project: false,
            saved_recipe: null,
            presets: presetsWithBlueprint,
            modules: ['window', 'pattern', 'buttons', 'hud', 'text'],
            module_controls: { window: ['fill', 'color', 'color2', 'border'], pattern: ['kind', 'strength', 'size'], buttons: ['color'], hud: ['hp', 'mp'], text: ['xml_font_sync'] },
          })
        }
        return makeStudioState({
          has_project: false,
          is_studio_project: false,
          saved_recipe: null,
          presets: presetsWithBlueprint,
          modules: ['window', 'title', 'buttons', 'topButtons', 'slots', 'text', 'pattern', 'corners'],
          module_controls: { text: ['color', 'titleColor', 'xml_font_sync'] },
        })
      }
      if (method === 'theme_studio_derive') {
        const s = (args[0] ?? {}) as ThemeSimple
        return { recipe: sampleV1Recipe(s.name || 'Tema', s.surface || '#181B22', s.accent || '#7C4CE0', s.mode || 'dark') }
      }
      if (method === 'theme_studio_preview_windows') {
        return {
          ready: true,
          ms: 95,
          windows: [
            { id: 'Inventory', label: 'Mochila', image: 'data:image/png;base64,AA==', width: 418, height: 164 },
            { id: 'ItemMallHot', label: 'Loja de Itens', image: 'data:image/png;base64,AA==', width: 790, height: 363 },
          ],
        }
      }
      return {}
    })

    render(<ThemeStudioHost />)
    act(() => openThemeStudio())

    const rail = await screen.findByTestId('studio-rail')
    await waitFor(() => expect(rail.querySelector('[data-part-id="corners"]')).toBeTruthy())
    expect(rail.querySelector('[data-part-id="hud"]')).toBeNull()

    // Os 6 do desenho + atuais sem duplicar "Blueprint".
    const blueprintCards = Array.from(document.querySelectorAll('[data-preset-id]')).filter(
      (el) => el.textContent?.trim().toLowerCase() === 'blueprint',
    )
    expect(blueprintCards).toHaveLength(1)
    expect(document.querySelector('[data-preset-id="design_capitania"]')).toBeTruthy()
    expect(document.querySelector('[data-preset-id="frost_white"]')).toBeTruthy()

    // Altera cor de fundo antes de trocar de base.
    fireEvent.click(rail.querySelector('[data-part-id="window"]')!)
    const bgInput = within(screen.getByTestId('studio-inspector')).getByLabelText(/^Fundo/i) as HTMLInputElement
    fireEvent.change(bgInput, { target: { value: '#224466' } })
    expect(useThemeStudio.getState().recipeV2.window.color).toBe('#224466')

    // Abre Texturas -> Janelas e confirma chamada de previewWindows com as 5 janelas.
    fireEvent.click(screen.getByText('Texturas'))
    fireEvent.click(screen.getByTestId('studio-textures-windows-btn'))
    await waitFor(() =>
      expect(bridge.call).toHaveBeenCalledWith(
        'theme_studio_preview_windows',
        expect.objectContaining({ schema: 2 }),
        ['Inventory', 'ItemMallHot', 'SelfEquipment', 'Diary_QuestLog', 'MailSend'],
      ),
    )
    await waitFor(() => expect(screen.getByTestId('studio-windows-preview')).toBeTruthy())

    // Troca para Base Oficial: módulos mudam e a cor escolhida pelo usuário é preservada.
    fireEvent.click(rail.querySelector('[data-part-id="base"]')!)
    // Na Moderna só fica o que o pintor usa; Modo e Brilho são das outras bases.
    expect(screen.queryByText('Acabamento')).toBeNull()
    expect(screen.queryByText('Modo')).toBeNull()
    fireEvent.click(screen.getByText('Oficial (arabescos)'))
    expect(await screen.findByText('Modo')).toBeTruthy()
    await waitFor(() => expect(rail.querySelector('[data-part-id="corners"]')).toBeNull())
    expect(rail.querySelector('[data-part-id="hud"]')).toBeTruthy()
    expect(useThemeStudio.getState().recipeV2.window.color).toBe('#224466')
  })
})
