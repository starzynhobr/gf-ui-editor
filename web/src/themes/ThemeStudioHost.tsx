// Estúdio de Temas: interface v2 com cena "No jogo", prévia real "Texturas", receita v2 e compatibilidade completa.
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from 'react'
import { openProject } from '../actions'
import { errorText } from '../api'
import { on } from '../bridge'
import { useT } from '../i18n'
import { showStatus, useShell } from '../store'
import { GameText } from '../ui/GameNotice'
import { Icon } from '../ui/Icon'
import { confirm, message } from '../ui/dialogs'
import { CreateDialog } from './CreateDialog'
import { GameScene } from './GameScene'
import { HarmonyMenu } from './HarmonyMenu'
import { RealScene } from './RealScene'
import { PresetStrip, type PresetCardItem } from './PresetStrip'
import { StudioInspector, type PartMeta } from './StudioInspector'
import { TexturePreview } from './TexturePreview'
import { closeThemeStudio, useThemeStudio } from './index'
import {
  DESIGN_PRESETS,
  WINDOW_OVERRIDE_MODULES,
  applicableRecipe,
  applyWithLocks,
  extractPaletteFromImageData,
  randomizeRecipeV2,
  recipeV2FromSimple,
  recipeV2ToSimple,
  resolveWindowRecipe,
  validateRecipeV2,
  type ModuleId,
  type WindowImage,
  type RecipeV2,
  type StudioPartId,
  type WindowOverride,
  type WindowOverrideModuleId,
} from './recipe'
import {
  themeApi,
  type ThemeBase,
  type ThemeBaseSource,
  type ThemeDoneEvent,
  type ThemeMaskRect,
  type ThemeMasksMap,
  type ThemePreset,
  type ThemeProgressEvent,
  type ThemeRecipe,
  type ThemeSimple,
  type ThemeStudioState,
} from './themeApi'
import './themes.css'

type CenterView = 'scene' | 'textures'

interface UndoEntry {
  recipeV2: RecipeV2
  simple: ThemeSimple
  recipe: ThemeRecipe | null
  activePresetId: string | null
  coalesceKey?: string
}

const LOCK_CLOSED_PATH = 'M3.5 7.5h9v6h-9zM5.5 7.5V5a2.5 2.5 0 0 1 5 0v2.5'
const LOCK_OPEN_PATH = 'M3.5 7.5h9v6h-9zM5.5 7.5V5a2.5 2.5 0 0 1 4.8-1'
const FOCUSABLE_SELECTOR =
  'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

const DEFAULT_FALLBACK_MODULES: readonly string[] = ['window', 'pattern', 'buttons', 'hud', 'text']
const DEFAULT_FALLBACK_CONTROLS: Record<string, string[]> = {
  window: ['fill', 'color', 'color2', 'border'],
  pattern: ['kind', 'strength', 'size'],
  buttons: ['color'],
  hud: ['hp', 'mp'],
  text: ['xml_font_sync'],
}

export default function ThemeStudioHost() {
  const t = useT()
  const open = useThemeStudio((state) => state.open)
  const simple = useThemeStudio((state) => state.simple)
  const recipe = useThemeStudio((state) => state.recipe)
  const recipeV2 = useThemeStudio((state) => state.recipeV2)
  const activePresetId = useThemeStudio((state) => state.activePresetId)
  const selectedAtlas = useThemeStudio((state) => state.selectedAtlas)
  const projectRoot = useShell((state) => state.shell?.project?.root ?? null)

  const [studio, setStudio] = useState<ThemeStudioState | null>(null)
  const [activePart, setActivePart] = useState<StudioPartId>('window')
  const [scope, setScope] = useState<string>('all')
  const [locks, setLocks] = useState<Partial<Record<ModuleId, boolean>>>({})
  const [centerView, setCenterView] = useState<CenterView>('scene')
  const [history, setHistory] = useState<UndoEntry[]>([])
  const [dirty, setDirty] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [projectNameDraft, setProjectNameDraft] = useState('Minha UI')
  const [bannerMsg, setBannerMsg] = useState('')
  const [imageWindow, setImageWindow] = useState('SelfEquipment')
  const [uploadImageUrl, setUploadImageUrl] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState<ThemeProgressEvent | null>(null)

  const dialogRef = useRef<HTMLDivElement>(null)
  const loadedRecipeForRoot = useRef<string | null>(null)
  const activeCoalesceRef = useRef<string | null>(null)
  const deriveSeqRef = useRef(0)
  const deriveTimerRef = useRef<number | undefined>(undefined)
  const bannerTimerRef = useRef<number | null>(null)

  const flashBanner = useCallback((msg: string) => {
    setBannerMsg(msg)
    if (bannerTimerRef.current !== null) window.clearTimeout(bannerTimerRef.current)
    bannerTimerRef.current = window.setTimeout(() => setBannerMsg(''), 3500)
  }, [])

  const activeBase: ThemeBase =
    simple.base === 'official' ? 'official' : simple.base === 'current' ? 'current' : 'modern'
  const baseStatus = studio?.bases?.[activeBase] ?? null
  const baseReady = Boolean(baseStatus?.ready)
  const modernMissingXmls = activeBase === 'modern' && baseReady && baseStatus?.has_xmls === false
  const isExternalProject = Boolean(studio?.has_project && !studio.is_studio_project)
  const savedBase: ThemeBase | null =
    studio?.saved_recipe?.recipe?.base_type === 'official_ornate'
      ? 'official'
      : studio?.saved_recipe?.recipe?.base_type === 'neutral_preserve'
        ? 'current'
        : studio?.saved_recipe?.recipe
          ? 'modern'
          : null
  const isSameBaseStudioProject = Boolean(studio?.is_studio_project && savedBase === activeBase)
  const missingAtlases = studio?.missing_atlases ?? []

  const enabledModules = useMemo(() => {
    const list = studio?.modules ?? DEFAULT_FALLBACK_MODULES
    return new Set(list)
  }, [studio?.modules])

  const studioAll = Boolean(studio?.studio_all)
  const moduleControls = useMemo(() => {
    if (studioAll) return {}
    if (studio?.module_controls) return studio.module_controls
    if (studio?.modules) return {}
    return DEFAULT_FALLBACK_CONTROLS
  }, [studio?.module_controls, studio?.modules, studioAll])

  const showDesignPresets = activeBase === 'modern' || studioAll

  const allParts = useMemo<PartMeta[]>(
    () => [
      {
        id: 'base',
        group: 'base',
        name: t('Base'),
        description: t('De qual desenho a sua UI parte.'),
        iconPath: 'M2 4l6-2.5L14 4l-6 2.5zM2 8l6 2.5L14 8M2 12l6 2.5L14 12',
      },
      {
        id: 'window',
        group: 'windows',
        name: t('Fundo e borda'),
        description: t('A cor de dentro das janelas, dos painéis e o contorno.'),
        iconPath: 'M2 3h12v10H2zM2 6h12',
        overridable: true,
      },
      {
        id: 'title',
        group: 'windows',
        name: t('Topo'),
        description: t('A faixa do título, de ponta a ponta ou só em volta do nome.'),
        iconPath: 'M2 3h12v4H2zM4 10h8M4 13h5',
        overridable: true,
      },
      {
        id: 'corners',
        group: 'windows',
        name: t('Cantos'),
        description: t('O corte dos cantos e o enfeite que vai em cima deles.'),
        iconPath: 'M2 14V7l5-5h7',
        overridable: true,
      },
      {
        id: 'pattern',
        group: 'windows',
        name: t('Trama'),
        description: t('O desenho repetido por cima da cor de fundo.'),
        iconPath: 'M2 6l4-4M2 11l9-9M2 14.5L14.5 2M6 14l8-8M11 14l3-3',
        overridable: true,
      },
      {
        id: 'buttons',
        group: 'controls',
        name: t('Botões'),
        description: t('Um ajuste vale para os quatro estados: normal, com o mouse, apertado e desativado.'),
        iconPath: 'M2 5h12v6H2zM5 8h6',
        overridable: true,
      },
      {
        id: 'topButtons',
        group: 'controls',
        name: t('Fechar, ? e config'),
        description: t('Os botões pequenos no topo de cada janela.'),
        iconPath: 'M3 3l10 10M13 3L3 13',
        overridable: true,
      },
      {
        id: 'slots',
        group: 'controls',
        name: t('Slots e campos'),
        description: t('Mochila, loja, atalhos e as caixinhas de número.'),
        iconPath: 'M2 2h5v5H2zM9 2h5v5H9zM2 9h5v5H2zM9 9h5v5H9z',
        overridable: true,
      },
      {
        id: 'images',
        group: 'screens',
        name: t('Imagens'),
        description: t('Uma imagem sua no fundo de uma janela. Slots, botões e textos ficam por cima.'),
        iconPath: 'M2 3h12v10H2zM2 11l4-4 3 3 2-2 3 3M10.5 6h.01',
      },
      {
        id: 'character',
        group: 'screens',
        name: t('Tela C'),
        description: t('A tela do personagem, com a sua imagem de fundo.'),
        iconPath: 'M2 2h12v12H2zM2 11l4-4 3 3 2-2 3 3',
      },
      {
        id: 'hud',
        group: 'screens',
        name: t('Foto e barras'),
        description: t('A moldura da foto, a placa e as barras.'),
        iconPath: 'M6 5a3 3 0 1 1 0 6a3 3 0 0 1 0-6ZM10 6h5M10 10h5',
      },
      {
        id: 'icons',
        group: 'details',
        name: t('Ícones'),
        description: t('Os botões da barra de baixo e as medalhas dos sprites.'),
        iconPath: 'M8 2l1.8 3.9 4.2.5-3.1 2.9.8 4.2L8 11.4 4.3 13.5l.8-4.2L2 6.4l4.2-.5z',
      },
      {
        id: 'text',
        group: 'details',
        name: t('Textos'),
        description: t('A cor das letras e o nome que aparece no login.'),
        iconPath: 'M3 4V2.5h10V4M8 2.5v11M6 13.5h4',
      },
    ],
    [t],
  )

  const visibleParts = useMemo(
    () => allParts.filter((part) => part.id === 'base' || enabledModules.has(part.id)),
    [allParts, enabledModules],
  )

  const navGroups = useMemo(() => {
    const groups: Array<{ key: PartMeta['group']; label: string; items: PartMeta[] }> = [
      { key: 'base', label: t('Projeto'), items: visibleParts.filter((p) => p.group === 'base') },
      { key: 'windows', label: t('Janelas'), items: visibleParts.filter((p) => p.group === 'windows') },
      { key: 'controls', label: t('Controles'), items: visibleParts.filter((p) => p.group === 'controls') },
      { key: 'screens', label: t('Telas'), items: visibleParts.filter((p) => p.group === 'screens') },
      { key: 'details', label: t('Detalhes'), items: visibleParts.filter((p) => p.group === 'details') },
    ]
    return groups.filter((g) => g.items.length > 0)
  }, [t, visibleParts])

  // Se o módulo ativo deixar de estar disponível, cai para o primeiro módulo liberado.
  useEffect(() => {
    if (!visibleParts.some((p) => p.id === activePart)) {
      const firstMod = visibleParts.find((p) => p.id !== 'base') ?? visibleParts[0]
      if (firstMod) setActivePart(firstMod.id)
    }
  }, [activePart, visibleParts])

  const deriveInBackground = useCallback((nextSimple: ThemeSimple) => {
    const seq = ++deriveSeqRef.current
    // Arrastar no seletor de cor muda o valor dezenas de vezes por segundo: só a última conta.
    window.clearTimeout(deriveTimerRef.current)
    deriveTimerRef.current = window.setTimeout(() => {
      void themeApi.derive(nextSimple).then(
        ({ recipe: derived }) => {
          if (seq === deriveSeqRef.current) {
            useThemeStudio.setState({ recipe: derived })
          }
        },
        () => undefined,
      )
    }, 120)
  }, [])

  const pushUndoSnapshot = useCallback((coalesceKey?: string) => {
    const cur = useThemeStudio.getState()
    if (coalesceKey && activeCoalesceRef.current === coalesceKey) return
    activeCoalesceRef.current = coalesceKey ?? null
    setHistory((prev) => [
      ...prev.slice(-29),
      {
        recipeV2: cur.recipeV2,
        simple: cur.simple,
        recipe: cur.recipe,
        activePresetId: cur.activePresetId,
        coalesceKey,
      },
    ])
  }, [])

  const endDrag = useCallback(() => {
    activeCoalesceRef.current = null
  }, [])

  const applyLoadedState = useCallback((state: ThemeStudioState, allowAutoRecipe = false) => {
    setStudio(state)
    setBusy(state.busy)
    const current = useThemeStudio.getState()
    const mods = state.modules ?? DEFAULT_FALLBACK_MODULES
    const modernPainterReady = activeBase === 'modern' && mods.includes('corners') && mods.includes('title')

    if (allowAutoRecipe && state.is_studio_project && state.saved_recipe && loadedRecipeForRoot.current !== projectRoot) {
      loadedRecipeForRoot.current = projectRoot
      const v2 = state.saved_recipe.v2
        ? validateRecipeV2(state.saved_recipe.v2)
        : recipeV2FromSimple(state.saved_recipe.simple, state.saved_recipe.recipe)
      useThemeStudio.setState({
        activePresetId: null,
        simple: { ...state.saved_recipe.simple },
        recipe: state.saved_recipe.recipe,
        recipeV2: v2,
      })
      setProjectNameDraft(state.project_name || v2.name || 'Minha UI')
      setDirty(false)
      setHistory([])
    } else if (!current.recipe) {
      if (modernPainterReady || state.studio_all) {
        const capitania = DESIGN_PRESETS.find((p) => p.id === 'design_capitania') ?? DESIGN_PRESETS[0]
        const nextSimple = recipeV2ToSimple(capitania.recipe, current.simple)
        useThemeStudio.setState({
          activePresetId: capitania.id,
          recipeV2: capitania.recipe,
          simple: nextSimple,
        })
        setActivePart('corners')
        deriveInBackground(nextSimple)
      } else if (state.presets.length > 0) {
        const first = state.presets[0]
        const v2 = recipeV2FromSimple(first.simple, first.recipe)
        useThemeStudio.setState({
          activePresetId: first.id,
          simple: { ...first.simple },
          recipe: first.recipe,
          recipeV2: v2,
        })
      }
      setProjectNameDraft(state.project_name || 'Minha UI')
    }

    if (state.atlases.length > 0) {
      const stillExists = current.selectedAtlas && state.atlases.some((a) => a.file === current.selectedAtlas)
      if (!stillExists) useThemeStudio.setState({ selectedAtlas: state.atlases[0].file })
    } else if (current.selectedAtlas) {
      useThemeStudio.setState({ selectedAtlas: null })
    }
  }, [activeBase, deriveInBackground, projectRoot])

  // Carrega estado do backend ao abrir, trocar projeto ou trocar base.
  useEffect(() => {
    if (!open) {
      loadedRecipeForRoot.current = null
      return
    }
    let alive = true
    void themeApi.state(activeBase).then(
      (state) => {
        if (alive) applyLoadedState(state, true)
      },
      (err) => {
        if (alive) flashBanner(errorText(err))
      },
    )
    return () => {
      alive = false
    }
  }, [open, projectRoot, activeBase, applyLoadedState, flashBanner])

  // Move foco para o diálogo ao abrir.
  useEffect(() => {
    if (open) {
      window.requestAnimationFrame(() => dialogRef.current?.focus())
    }
  }, [open])

  // Monitora base na pasta do jogo a cada 2s quando ainda não está pronta.
  useEffect(() => {
    if (!open || (baseReady && !modernMissingXmls)) return
    let alive = true
    const timer = window.setInterval(() => {
      void themeApi
        .probeBase(activeBase)
        .then((next) => {
          if (!alive) return
          const nextBase = next.bases?.[activeBase]
          if (!baseReady && nextBase?.ready) {
            applyLoadedState(next)
            showStatus(
              activeBase === 'modern'
                ? t('Base UI Violet detectada e salva para gerar temas.')
                : t('Base UI Padrão (oficial) detectada e salva.'),
              8,
            )
          } else if (modernMissingXmls && nextBase?.has_xmls) {
            applyLoadedState(next)
            showStatus(t('Base UI Violet atualizada com os XMLs originais.'), 8)
          }
        })
        .catch(() => undefined)
    }, 2000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [open, baseReady, modernMissingXmls, activeBase, applyLoadedState, t])

  // Eventos de progresso e conclusão vindos do Python.
  useEffect(() => {
    const offProgress = on('theme_progress', (payload) => {
      setProgress(payload as ThemeProgressEvent)
    })
    const offDone = on('theme_done', (payload) => {
      const data = payload as ThemeDoneEvent
      setBusy(false)
      setProgress(null)
      if (!data.ok) {
        void message('error', t('Falha ao aplicar tema'), data.error ?? t('Erro inesperado.'))
        return
      }
      setCreateOpen(false)
      setDirty(false)
      if (data.action === 'create' && data.created_root) {
        showStatus(
          t('Projeto "{name}" criado com {dds} textura(s) estilizada(s).', {
            name: data.created_name ?? '',
            dds: data.dds_processed ?? 0,
          }),
          10,
        )
        closeThemeStudio()
        void openProject(data.created_root)
        return
      }
      setStudio((prev) =>
        prev
          ? {
              ...prev,
              has_backup: true,
              busy: false,
              is_studio_project: data.action === 'missing_only' ? prev.is_studio_project : true,
              missing_atlases: data.action === 'missing_only' ? [] : prev.missing_atlases,
            }
          : prev,
      )
      showStatus(
        t('Tema aplicado: {dds} textura(s) e {xml} XML(s) atualizados. Backup salvo em Versões.', {
          dds: data.dds_processed ?? 0,
          xml: data.xml_updated ?? 0,
        }),
        10,
      )
      useShell.setState((state) => ({ revision: state.revision + 1 }))
    })
    return () => {
      offProgress()
      offDone()
    }
  }, [t])

  // Lista de presets ("Pontos de partida"): na base Moderna entram os 6 do desenho + os 10 atuais, sem repetidos.
  const presetItems = useMemo<PresetCardItem[]>(() => {
    const backendCards: PresetCardItem[] = (studio?.presets ?? []).map((p) => ({
      id: p.id,
      name: p.name,
      recipe: recipeV2FromSimple(p.simple, p.recipe),
      extraFillStops: p.simple.fill?.stops ?? null,
      fillDirection: p.simple.fill?.direction,
    }))
    if (!showDesignPresets) return backendCards
    const designCards: PresetCardItem[] = DESIGN_PRESETS.map((p) => ({
      id: p.id,
      name: p.name,
      recipe: p.recipe,
    }))
    const seenNames = new Set(designCards.map((c) => c.name.toLowerCase()))
    return [...designCards, ...backendCards.filter((c) => !seenNames.has(c.name.toLowerCase()))]
  }, [showDesignPresets, studio?.presets])

  const presetById = useMemo(() => {
    const map = new Map<string, ThemePreset>()
    for (const p of studio?.presets ?? []) map.set(p.id, p)
    return map
  }, [studio?.presets])

  const handleUndo = useCallback(() => {
    setHistory((prev) => {
      const last = prev[prev.length - 1]
      if (!last) return prev
      activeCoalesceRef.current = null
      useThemeStudio.setState({
        recipeV2: last.recipeV2,
        simple: last.simple,
        recipe: last.recipe,
        activePresetId: last.activePresetId,
      })
      if (!last.recipe) deriveInBackground(last.simple)
      return prev.slice(0, -1)
    })
  }, [deriveInBackground])

  const requestClose = useCallback(async () => {
    if (busy) return
    if (dirty) {
      const ok = await confirm(
        t('Descartar alterações?'),
        t('Você fez ajustes que ainda não foram aplicados. Fechar o Estúdio mesmo assim?'),
        { no: t('Continuar editando'), yes: t('Fechar') },
      )
      if (!ok) return
    }
    setCreateOpen(false)
    setDirty(false)
    closeThemeStudio()
  }, [busy, dirty, t])

  const handlePatchModule = useCallback(
    <M extends ModuleId>(mod: M, patch: Partial<RecipeV2[M]>, coalesceKey?: string) => {
      pushUndoSnapshot(coalesceKey)
      const cur = useThemeStudio.getState()
      const isLocal =
        enabledModules.has('windows') &&
        scope !== 'all' &&
        (WINDOW_OVERRIDE_MODULES as readonly string[]).includes(mod)

      let nextV2: RecipeV2
      if (isLocal) {
        const wMod = mod as WindowOverrideModuleId
        const prevWin: WindowOverride = cur.recipeV2.windows[scope] ?? {}
        const prevSec = (prevWin[wMod] ?? {}) as Record<string, unknown>
        nextV2 = {
          ...cur.recipeV2,
          windows: {
            ...cur.recipeV2.windows,
            [scope]: {
              ...prevWin,
              [wMod]: { ...prevSec, ...patch },
            },
          },
        }
      } else {
        nextV2 = {
          ...cur.recipeV2,
          [mod]: { ...cur.recipeV2[mod], ...patch },
        }
      }

      const nextSimple = isLocal ? cur.simple : recipeV2ToSimple(nextV2, cur.simple)
      useThemeStudio.setState({ recipeV2: nextV2, simple: nextSimple, activePresetId: null })
      setDirty(true)
      if (!isLocal) deriveInBackground(nextSimple)
    },
    [deriveInBackground, enabledModules, pushUndoSnapshot, scope],
  )

  const handleUpdateSimple = useCallback(
    (patch: Partial<ThemeSimple>, coalesceKey?: string) => {
      pushUndoSnapshot(coalesceKey)
      const cur = useThemeStudio.getState()
      const nextSimple: ThemeSimple = { ...cur.simple, ...patch }
      useThemeStudio.setState({ simple: nextSimple, activePresetId: null })
      setDirty(true)
      deriveInBackground(nextSimple)
    },
    [deriveInBackground, pushUndoSnapshot],
  )

  const handleSelectPreset = useCallback(
    (item: PresetCardItem) => {
      pushUndoSnapshot()
      const cur = useThemeStudio.getState()
      const mergedV2 = applyWithLocks(cur.recipeV2, item.recipe, locks)
      const backendPreset = presetById.get(item.id)
      const hasAnyLock = Object.values(locks).some(Boolean)

      if (backendPreset && !hasAnyLock) {
        const masks = cur.simple.protected_masks
        const nextSimple: ThemeSimple =
          cur.simple.base === 'current'
            ? {
                ...backendPreset.simple,
                base: 'current',
                brightness: cur.simple.brightness ?? 0,
                xml_font_sync: cur.simple.xml_font_sync,
                protected_masks: masks,
              }
            : { ...backendPreset.simple, protected_masks: masks }
        useThemeStudio.setState({
          activePresetId: item.id,
          recipeV2: mergedV2,
          simple: nextSimple,
          recipe:
            cur.simple.base === 'current'
              ? cur.recipe
              : masks
                ? { ...backendPreset.recipe, protected_masks: masks }
                : backendPreset.recipe,
        })
        if (cur.simple.base === 'current') deriveInBackground(nextSimple)
      } else {
        const designPreset = DESIGN_PRESETS.find((p) => p.id === item.id)
        const baseSimple: ThemeSimple = designPreset ? { ...cur.simple, mode: designPreset.mode } : cur.simple
        const nextSimple = recipeV2ToSimple(mergedV2, baseSimple)
        useThemeStudio.setState({
          activePresetId: item.id,
          recipeV2: mergedV2,
          simple: nextSimple,
        })
        deriveInBackground(nextSimple)
      }
      setDirty(true)
    },
    [deriveInBackground, locks, presetById, pushUndoSnapshot],
  )

  const handleRandomize = useCallback(() => {
    pushUndoSnapshot()
    const cur = useThemeStudio.getState()
    const pool = presetItems.length > 0 ? presetItems.map((p) => p.recipe) : DESIGN_PRESETS.map((p) => p.recipe)
    const nextV2 = randomizeRecipeV2(cur.recipeV2, pool, locks)
    const nextSimple = recipeV2ToSimple(nextV2, cur.simple)
    useThemeStudio.setState({ recipeV2: nextV2, simple: nextSimple, activePresetId: null })
    setDirty(true)
    deriveInBackground(nextSimple)
  }, [deriveInBackground, locks, presetItems, pushUndoSnapshot])

  const handleImages = useCallback(
    (images: Record<string, WindowImage>, coalesceKey?: string) => {
      pushUndoSnapshot(coalesceKey)
      useThemeStudio.setState({ recipeV2: { ...useThemeStudio.getState().recipeV2, images }, activePresetId: null })
      setDirty(true)
    },
    [pushUndoSnapshot],
  )

  const handleHarmony = useCallback(
    (nextV2: RecipeV2, first: boolean) => {
      if (first) pushUndoSnapshot()
      const nextSimple = recipeV2ToSimple(nextV2, useThemeStudio.getState().simple)
      useThemeStudio.setState({ recipeV2: nextV2, simple: nextSimple, activePresetId: null })
      setDirty(true)
      deriveInBackground(nextSimple)
    },
    [deriveInBackground, pushUndoSnapshot],
  )

  const handleImageColors = useCallback(
    (event: ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0]
      event.target.value = ''
      if (!file) return
      const reader = new FileReader()
      reader.onload = () => {
        if (typeof reader.result !== 'string') return
        const img = new Image()
        img.onload = () => {
          const canvas = document.createElement('canvas')
          canvas.width = 40
          canvas.height = 40
          const ctx = canvas.getContext('2d')
          if (!ctx) return
          ctx.drawImage(img, 0, 0, 40, 40)
          const imgData = ctx.getImageData(0, 0, 40, 40).data
          pushUndoSnapshot()
          const cur = useThemeStudio.getState()
          const nextV2 = extractPaletteFromImageData(imgData, cur.recipeV2, locks)
          const nextSimple = recipeV2ToSimple(nextV2, cur.simple)
          useThemeStudio.setState({ recipeV2: nextV2, simple: nextSimple, activePresetId: null })
          setDirty(true)
          deriveInBackground(nextSimple)
          flashBanner(t('Cores puxadas da imagem'))
        }
        img.src = reader.result
      }
      reader.readAsDataURL(file)
    },
    [deriveInBackground, flashBanner, locks, pushUndoSnapshot, t],
  )

  const handleClearWindowOverride = useCallback(() => {
    if (scope === 'all') return
    pushUndoSnapshot()
    const cur = useThemeStudio.getState()
    const nextWindows = { ...cur.recipeV2.windows }
    delete nextWindows[scope]
    useThemeStudio.setState({ recipeV2: { ...cur.recipeV2, windows: nextWindows } })
    setDirty(true)
  }, [pushUndoSnapshot, scope])

  const handleCommitMasks = useCallback(
    (nextList: ThemeMaskRect[]) => {
      const atlasKey = selectedAtlas?.toLowerCase() ?? ''
      if (!atlasKey || !recipe) return
      const nextMap: ThemeMasksMap = { ...(simple.protected_masks ?? {}) }
      if (nextList.length > 0) nextMap[atlasKey] = nextList
      else delete nextMap[atlasKey]
      useThemeStudio.setState({
        simple: { ...simple, protected_masks: nextMap },
        recipe: { ...recipe, protected_masks: nextMap },
      })
      setDirty(true)
    },
    [recipe, selectedAtlas, simple],
  )

  const handleSampleCurrent = async () => {
    try {
      const result = await themeApi.sampleCurrent()
      pushUndoSnapshot()
      const nextV2 = recipeV2FromSimple(result.simple, result.recipe)
      useThemeStudio.setState({
        activePresetId: null,
        simple: { ...result.simple },
        recipe: result.recipe,
        recipeV2: nextV2,
      })
      if (missingAtlases.length > 0) {
        useThemeStudio.setState({ selectedAtlas: missingAtlases[0] })
      }
      setDirty(true)
      showStatus(
        t('Paleta puxada de {file}: fundo {surface}, destaque {accent}.', {
          file: result.sampled.sampled_from,
          surface: result.sampled.surface,
          accent: result.sampled.accent,
        }),
        8,
      )
    } catch (err) {
      void message('error', t('Falha ao puxar cores'), errorText(err))
    }
  }

  const handleImportBaseFolder = async () => {
    try {
      const result = await themeApi.importBaseFolder()
      if (result.cancelled) return
      if (result.state) applyLoadedState(result.state)
      if (!result.ok) {
        void message(
          'warning',
          t('Base UI Violet não encontrada'),
          result.error ?? t('Escolha uma pasta com as texturas roxas originais da UI Violet.'),
        )
        return
      }
      showStatus(t('{count} textura(s) da base UI Violet importada(s).', { count: result.captured ?? 0 }), 8)
    } catch (err) {
      void message('error', t('Falha ao importar base'), errorText(err))
    }
  }

  const ensureDerivedRecipe = async (): Promise<{ rec: ThemeRecipe; sim: ThemeSimple; v2: RecipeV2 } | null> => {
    const cur = useThemeStudio.getState()
    if (cur.recipe) return { rec: cur.recipe, sim: cur.simple, v2: cur.recipeV2 }
    const derived = await themeApi.derive(cur.simple)
    useThemeStudio.setState({ recipe: derived.recipe })
    return { rec: derived.recipe, sim: cur.simple, v2: cur.recipeV2 }
  }

  const handleCreateProject = async () => {
    if (!baseReady || busy) return
    const cleanName = projectNameDraft.trim()
    if (!cleanName) return
    setBusy(true)
    setProgress({ done: 0, total: 1, file: '' })
    try {
      const ready = await ensureDerivedRecipe()
      if (!ready) return
      const v2Named: RecipeV2 = { ...ready.v2, name: cleanName }
      const simNamed: ThemeSimple = { ...ready.sim, name: cleanName }
      const started = await themeApi.createProject(cleanName, ready.rec, simNamed, {
        inherit_layout: isSameBaseStudioProject,
        recipe_v2: v2Named,
      })
      if (!started.started) {
        setBusy(false)
        setProgress(null)
      }
    } catch (err) {
      setBusy(false)
      setProgress(null)
      void message('error', t('Falha ao criar projeto'), errorText(err))
    }
  }

  const handleApplyFull = async (forceReplaceExternal = false) => {
    if (!studio?.has_project || !baseReady || busy) return
    const text = forceReplaceExternal
      ? t(
          'Atenção: esta UI não foi criada pelo Estúdio. Substituir todas as texturas vai sobrescrever a arte original dela. Um backup automático será salvo em Versões e _theme_backup.',
        )
      : t(
          'Isso vai atualizar as texturas deste projeto com a paleta atual. Um backup automático é salvo em Versões e os originais ficam em _theme_backup.',
        )
    const ok = await confirm(
      forceReplaceExternal ? t('Substituir todas as texturas?') : t('Atualizar este projeto'),
      text,
      { no: t('Cancelar'), yes: forceReplaceExternal ? t('Substituir tudo') : t('Atualizar agora') },
    )
    if (!ok) return
    setBusy(true)
    setProgress({ done: 0, total: 1, file: '' })
    try {
      const ready = await ensureDerivedRecipe()
      if (!ready) return
      const started = await themeApi.apply(ready.rec, {
        mode: 'full',
        simple: ready.sim,
        recipe_v2: ready.v2,
      })
      if (!started.started) {
        setBusy(false)
        setProgress(null)
      }
    } catch (err) {
      setBusy(false)
      setProgress(null)
      void message('error', t('Falha ao aplicar tema'), errorText(err))
    }
  }

  const handleApplyMissingOnly = async () => {
    if (!studio?.has_project || !baseReady || !missingAtlases.length || busy) return
    const sampleNames = missingAtlases.slice(0, 6).join(', ')
    const extra = missingAtlases.length > 6 ? ` (+${missingAtlases.length - 6})` : ''
    const ok = await confirm(
      t('Colorir só telas faltantes'),
      t(
        'Isso vai gerar apenas {count} arquivo(s) que faltam ou ainda estão no padrão oficial ({files}), mantendo toda a arte customizada desta UI intacta.',
        { count: missingAtlases.length, files: `${sampleNames}${extra}` },
      ),
      { no: t('Cancelar'), yes: t('Aplicar só faltantes') },
    )
    if (!ok) return
    setBusy(true)
    setProgress({ done: 0, total: missingAtlases.length, file: '' })
    try {
      const ready = await ensureDerivedRecipe()
      if (!ready) return
      const started = await themeApi.apply(ready.rec, {
        mode: 'missing_only',
        simple: ready.sim,
        recipe_v2: ready.v2,
      })
      if (!started.started) {
        setBusy(false)
        setProgress(null)
      }
    } catch (err) {
      setBusy(false)
      setProgress(null)
      void message('error', t('Falha ao aplicar tema'), errorText(err))
    }
  }

  const handleRestore = async () => {
    if (!studio?.has_backup || busy) return
    const ok = await confirm(
      t('Restaurar originais'),
      t('Voltar as texturas e XMLs deste projeto para os arquivos originais guardados antes de aplicar temas?'),
      { no: t('Cancelar'), yes: t('Restaurar') },
    )
    if (!ok) return
    try {
      const result = await themeApi.restoreOriginals()
      setStudio((prev) => (prev ? { ...prev, has_backup: result.has_backup } : prev))
      useShell.setState((state) => ({ revision: state.revision + 1 }))
      showStatus(t('{count} arquivo(s) restaurado(s) do backup.', { count: result.restored }), 10)
    } catch (err) {
      void message('error', t('Falha ao restaurar'), errorText(err))
    }
  }

  const handleExportJson = () => {
    const payload = validateRecipeV2(recipeV2)
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${(payload.name || 'tema').toLowerCase().replace(/[^a-z0-9-_]+/g, '-')}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  const handleImportJson = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    try {
      const parsed = JSON.parse(await file.text()) as Record<string, unknown>
      if (!parsed || typeof parsed !== 'object') {
        throw new Error(t('Arquivo JSON não parece ser uma receita de tema válida.'))
      }
      pushUndoSnapshot()
      if (parsed.schema === 2 || parsed.window || parsed.corners || parsed.title) {
        const nextV2 = validateRecipeV2(parsed)
        const nextSimple = recipeV2ToSimple(nextV2, simple)
        useThemeStudio.setState({ activePresetId: null, recipeV2: nextV2, simple: nextSimple })
        deriveInBackground(nextSimple)
        setDirty(true)
        flashBanner(t('Receita importada: {name}', { name: nextV2.name }))
        return
      }
      if (parsed.palette && typeof parsed.palette === 'object') {
        const legacy = parsed as unknown as ThemeRecipe
        const nextSimple: ThemeSimple = {
          ...simple,
          name: legacy.name || simple.name,
          base:
            legacy.base_type === 'official_ornate'
              ? 'official'
              : legacy.base_type === 'neutral_preserve'
                ? 'current'
                : 'modern',
          fill: (parsed.fill as ThemeSimple['fill']) ?? null,
          pattern: (parsed.pattern as ThemeSimple['pattern']) ?? null,
          mode: legacy.mode === 'light' ? 'light' : 'dark',
        }
        const nextV2 = recipeV2FromSimple(nextSimple, legacy)
        useThemeStudio.setState({
          activePresetId: null,
          simple: nextSimple,
          recipe: legacy,
          recipeV2: nextV2,
        })
        setDirty(true)
        flashBanner(t('Receita importada: {name}', { name: legacy.name || file.name }))
        return
      }
      throw new Error(t('Arquivo JSON não parece ser uma receita de tema válida.'))
    } catch (err) {
      void message('error', t('Receita inválida'), errorText(err))
    }
  }

  const sourceLabel = (source: ThemeBaseSource): string => {
    switch (source) {
      case 'cached_violet':
        return t('Base: UI Violet')
      case 'official_cache':
        return t('Base: UI Padrão (oficial)')
      case 'project_backup':
        return activeBase === 'modern' ? t('Base: UI Violet') : t('Base: backup do projeto')
      case 'project':
        return t('Base: projeto atual')
      case 'project_current':
        return t('Base: desenho atual (preservado)')
      default:
        return ''
    }
  }

  // Teclado contido no diálogo (sem escuta global): Esc, Ctrl+Z e focus trap com Tab.
  const handleDialogKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (createOpen) return
    event.stopPropagation()

    if ((event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === 'z') {
      const tag = (event.target as HTMLElement | null)?.tagName
      if (tag !== 'INPUT' && tag !== 'TEXTAREA') {
        event.preventDefault()
        handleUndo()
        return
      }
    }

    if (event.key === 'Escape') {
      event.preventDefault()
      void requestClose()
      return
    }

    if (event.key === 'Tab') {
      const container = dialogRef.current
      if (!container) return
      const focusables = Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR))
      if (!focusables.length) return
      const first = focusables[0]
      const last = focusables[focusables.length - 1]
      if (event.shiftKey && (document.activeElement === first || document.activeElement === container)) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }
  }

  if (!open) return null

  const currentPartMeta = visibleParts.find((p) => p.id === activePart) ?? visibleParts[0]
  const effectiveWindow =
    scope !== 'all' && enabledModules.has('windows')
      ? resolveWindowRecipe(recipeV2, scope)
      : {
          window: recipeV2.window,
          title: recipeV2.title,
          corners: recipeV2.corners,
          pattern: recipeV2.pattern,
          buttons: recipeV2.buttons,
          topButtons: recipeV2.topButtons,
          slots: recipeV2.slots,
        }

  const atlasKey = selectedAtlas?.toLowerCase() ?? ''
  const currentMasks: ThemeMaskRect[] = atlasKey ? (simple.protected_masks?.[atlasKey] ?? []) : []

  return (
    <div className="gf-ts-overlay" data-testid="theme-studio-overlay">
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={t('Estúdio de Temas')}
        className="gf-ts-dialog"
        data-testid="theme-studio-dialog"
        onKeyDown={handleDialogKeyDown}
      >
        <header className="gf-ts-header">
          <h1 className="gf-ts-title">{t('Estúdio de Temas')}</h1>
          <span className="gf-ts-name-chip">{studio?.project_name || projectNameDraft || recipeV2.name}</span>
          {baseReady && baseStatus?.source && (
            <span className="gf-ts-base-chip">{sourceLabel(baseStatus.source)}</span>
          )}
          <span
            className="gf-ts-game-note"
            data-testid="theme-studio-game"
            title={t('Em outros servidores, a UI criada pode ter controles que o jogo não conhece.')}
          >
            <GameText text={t('Testado no {game}')} />
          </span>

          <div className="flex-1" />

          <button
            type="button"
            className="gf-ts-btn"
            disabled={history.length === 0 || busy}
            onClick={handleUndo}
            data-testid="studio-undo"
          >
            {t('Desfazer')}
          </button>

          <button
            type="button"
            className="gf-ts-btn"
            disabled={busy}
            title={t('Mistura cores e formas. O que estiver travado não muda.')}
            onClick={handleRandomize}
            data-testid="studio-randomize"
          >
            {t('Sortear')}
          </button>

          <HarmonyMenu recipe={recipeV2} locks={locks} disabled={busy} onApply={handleHarmony} />

          <label className="gf-ts-btn gf-ts-file-btn">
            {t('Cores de uma imagem')}
            <input
              type="file"
              accept="image/*"
              aria-label={t('Puxar cores de uma imagem')}
              disabled={busy}
              onChange={handleImageColors}
            />
          </label>

          <button
            type="button"
            className="gf-ts-btn gf-ts-btn-primary"
            disabled={busy}
            onClick={() => {
              setBannerMsg('')
              setCreateOpen(true)
            }}
            data-testid="studio-open-create"
          >
            {t('Criar UI…')}
          </button>

          <button
            type="button"
            className="icon-button"
            title={t('Fechar')}
            aria-label={t('Fechar')}
            disabled={busy}
            onClick={() => void requestClose()}
            data-testid="studio-close"
          >
            <Icon name="x" size={18} />
          </button>
        </header>

        <div className="gf-ts-workspace">
          <nav aria-label={t('Partes da UI')} className="gf-ts-rail" data-testid="studio-rail">
            {navGroups.map((group) => (
              <div key={group.key} className="gf-ts-rail-group">
                <div className="gf-ts-rail-heading">{group.label}</div>
                {group.items.map((item) => {
                  const isActive = item.id === activePart
                  const isMod = item.id !== 'base'
                  const locked = isMod ? Boolean(locks[item.id as ModuleId]) : false
                  return (
                    <div key={item.id} className={`gf-ts-rail-row ${isActive ? 'is-active' : ''}`}>
                      <button
                        type="button"
                        className="gf-ts-rail-btn"
                        aria-pressed={isActive}
                        data-part-id={item.id}
                        onClick={() => setActivePart(item.id)}
                      >
                        <svg
                          width="16"
                          height="16"
                          viewBox="0 0 16 16"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="1.4"
                          strokeLinejoin="round"
                          strokeLinecap="round"
                          aria-hidden="true"
                        >
                          <path d={item.iconPath} />
                        </svg>
                        <span className="truncate">{item.name}</span>
                      </button>
                      {isMod && (
                        <button
                          type="button"
                          className={`gf-ts-lock-btn ${locked ? 'is-locked' : ''}`}
                          aria-pressed={locked}
                          aria-label={
                            locked
                              ? t('Destravar {name}', { name: item.name })
                              : t('Travar {name}', { name: item.name })
                          }
                          title={
                            locked
                              ? t('Destravar {name}', { name: item.name })
                              : t('Travar {name}', { name: item.name })
                          }
                          data-lock-id={item.id}
                          onClick={() =>
                            setLocks((prev) => ({
                              ...prev,
                              [item.id]: !prev[item.id as ModuleId],
                            }))
                          }
                        >
                          <svg
                            width="14"
                            height="14"
                            viewBox="0 0 16 16"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="1.5"
                            strokeLinecap="round"
                            aria-hidden="true"
                          >
                            <path d={locked ? LOCK_CLOSED_PATH : LOCK_OPEN_PATH} />
                          </svg>
                        </button>
                      )}
                    </div>
                  )
                })}
              </div>
            ))}
          </nav>

          <main className="gf-ts-center">
            <div className="gf-ts-subbar">
              <div role="group" aria-label={t('Visão')} className="gf-ts-view-tabs">
                <button
                  type="button"
                  aria-pressed={centerView === 'scene'}
                  className={centerView === 'scene' ? 'is-active' : ''}
                  onClick={() => setCenterView('scene')}
                >
                  {t('No jogo')}
                </button>
                <button
                  type="button"
                  aria-pressed={centerView === 'textures'}
                  className={centerView === 'textures' ? 'is-active' : ''}
                  onClick={() => setCenterView('textures')}
                >
                  {t('Texturas')}
                </button>
              </div>

              {centerView === 'scene' && (
                <span className="gf-ts-subbar-hint">{t('Clique em qualquer peça para editar.')}</span>
              )}
            </div>

            <div className="gf-ts-stage-area">
              {centerView === 'scene' && activeBase === 'modern' ? (
                <RealScene
                  recipe={recipeV2}
                  focus={activePart === 'images' ? imageWindow : null}
                  enabledModules={enabledModules}
                  onPickModule={(modId) => setActivePart(modId)}
                />
              ) : centerView === 'scene' ? (
                <GameScene
                  recipe={applicableRecipe(recipeV2, enabledModules, moduleControls)}
                  uploadImageUrl={uploadImageUrl}
                  extraFillStops={simple.fill?.stops}
                  fillDirection={simple.fill?.direction}
                  enabledModules={enabledModules}
                  onPickModule={(modId) => {
                    if (enabledModules.has(modId)) setActivePart(modId)
                  }}
                />
              ) : (
                <TexturePreview
                  active={open && centerView === 'textures'}
                  activeBase={activeBase}
                  baseReady={baseReady}
                  atlases={studio?.atlases ?? []}
                  selectedAtlas={selectedAtlas}
                  recipe={recipe}
                  recipeV2={recipeV2}
                  currentMasks={currentMasks}
                  onSelectAtlas={(file) => useThemeStudio.setState({ selectedAtlas: file })}
                  onCommitMasks={handleCommitMasks}
                  onImportBaseFolder={() => void handleImportBaseFolder()}
                />
              )}
            </div>

            <PresetStrip items={presetItems} activeId={activePresetId} onSelect={handleSelectPreset} />
          </main>

          <StudioInspector
            part={currentPartMeta}
            recipe={recipeV2}
            effectiveWindow={effectiveWindow}
            simple={simple}
            studio={studio}
            scope={scope}
            enabledModules={enabledModules}
            moduleControls={moduleControls}
            studioAll={studioAll}
            imageWindow={imageWindow}
            onSelectImageWindow={setImageWindow}
            onChangeImages={handleImages}
            uploadImageUrl={uploadImageUrl}
            busy={busy}
            activeBase={activeBase}
            baseReady={baseReady}
            modernMissingXmls={modernMissingXmls}
            isExternalProject={isExternalProject}
            isSameBaseStudioProject={isSameBaseStudioProject}
            missingCount={missingAtlases.length}
            onChangeScope={setScope}
            onClearWindowOverride={handleClearWindowOverride}
            onPatchModule={handlePatchModule}
            onEndDrag={endDrag}
            onUpdateSimple={handleUpdateSimple}
            onUploadCharacterImage={(dataUrl) => {
              setUploadImageUrl(dataUrl)
              handlePatchModule('character', { image: 'upload' })
            }}
            onImportBaseFolder={() => void handleImportBaseFolder()}
            onSampleCurrent={() => void handleSampleCurrent()}
            onExportJson={handleExportJson}
            onImportJson={(e) => void handleImportJson(e)}
            onApplyMissing={() => void handleApplyMissingOnly()}
            onApplyExternalReplace={() => void handleApplyFull(true)}
            onRestoreOriginals={() => void handleRestore()}
          />
        </div>

        <CreateDialog
          open={createOpen}
          projectName={projectNameDraft}
          recipe={recipeV2}
          baseReady={baseReady}
          busy={busy}
          progress={progress}
          hasProject={Boolean(studio?.has_project)}
          isSameBaseStudioProject={isSameBaseStudioProject}
          isCurrentBase={activeBase === 'current'}
          isExternalProject={isExternalProject}
          missingCount={missingAtlases.length}
          showSignCheck={enabledModules.has('text') && studioAll}
          onChangeName={setProjectNameDraft}
          onClose={() => setCreateOpen(false)}
          onCreateProject={() => void handleCreateProject()}
          onApplyProject={() => void handleApplyFull(false)}
          onApplyMissing={() => void handleApplyMissingOnly()}
        />

        {bannerMsg && (
          <div role="status" className="gf-ts-toast">
            {bannerMsg}
          </div>
        )}
      </div>
    </div>
  )
}
