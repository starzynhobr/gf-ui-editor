// Estúdio de Temas: gerador de nova UI (Home ou projeto) e modo cirúrgico seguro para UIs externas.
import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react'
import { on } from '../bridge'
import { errorText } from '../api'
import { openProject } from '../actions'
import { useNavigationStyle } from '../canvas/navigationStyle'
import { wheelAction } from '../canvas/wheel'
import { useT } from '../i18n'
import { showStatus, useShell } from '../store'
import { GameText } from '../ui/GameNotice'
import { Icon } from '../ui/Icon'
import { confirm, message, prompt } from '../ui/dialogs'
import { closeThemeStudio, useThemeStudio } from './index'
import {
  themeApi,
  type ThemeBase,
  type ThemeBaseSource,
  type ThemeDoneEvent,
  type ThemeFill,
  type ThemeFillDirection,
  type ThemePattern,
  type ThemePatternKind,
  type ThemeFinish,
  type ThemeHpMode,
  type ThemeMaskRect,
  type ThemeMasksMap,
  type ThemeMode,
  type ThemePreset,
  type ThemePreviewResult,
  type ThemeProgressEvent,
  type ThemeRecipe,
  type ThemeSimple,
  type ThemeStudioState,
} from './themeApi'
import './themes.css'

type CompareView = 'after' | 'before' | 'split'

const ZOOM_MIN = 0.25
const ZOOM_MAX = 6.0
const ZOOM_STEP = 1.18

function clampZoom(value: number): number {
  return Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, value))
}

export default function ThemeStudioHost() {
  const t = useT()
  const open = useThemeStudio((state) => state.open)
  const simple = useThemeStudio((state) => state.simple)
  const recipe = useThemeStudio((state) => state.recipe)
  const activePresetId = useThemeStudio((state) => state.activePresetId)
  const selectedAtlas = useThemeStudio((state) => state.selectedAtlas)
  const projectRoot = useShell((state) => state.shell?.project?.root ?? null)

  const [studio, setStudio] = useState<ThemeStudioState | null>(null)
  const [preview, setPreview] = useState<ThemePreviewResult | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [compare, setCompare] = useState<CompareView>('split')
  const [cropMode, setCropMode] = useState(true)
  const [maskMode, setMaskMode] = useState(false)
  const [maskDraft, setMaskDraft] = useState<ThemeMaskRect | null>(null)
  const [fit, setFit] = useState(true)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [panning, setPanning] = useState(false)
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState<ThemeProgressEvent | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const paneRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<{ x: number; y: number; px: number; py: number } | null>(null)
  const maskDragRef = useRef<{ rect: DOMRect; startX: number; startY: number } | null>(null)
  const loadedRecipeForRoot = useRef<string | null>(null)
  const previewSeq = useRef(0)
  const previewRunning = useRef<Promise<unknown>>(Promise.resolve())
  const narrow = cropMode && compare === 'split'
  const navigation = useNavigationStyle()
  const viewRef = useRef<{
    fit: boolean
    zoom: number
    pan: { x: number; y: number }
    preview: ThemePreviewResult | null
    navigation: ReturnType<typeof useNavigationStyle>
    computeFitScale: () => number
  }>({
    fit: true,
    zoom: 1,
    pan: { x: 0, y: 0 },
    preview: null,
    navigation,
    computeFitScale: () => 1,
  })

  const atlasKey = selectedAtlas?.toLowerCase() ?? ''
  const currentMasks: ThemeMaskRect[] = atlasKey ? (simple.protected_masks?.[atlasKey] ?? []) : []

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

  const applyLoadedState = (state: ThemeStudioState, allowAutoRecipe = false) => {
    setStudio(state)
    setBusy(state.busy)
    const current = useThemeStudio.getState()
    if (allowAutoRecipe && state.is_studio_project && state.saved_recipe && loadedRecipeForRoot.current !== projectRoot) {
      loadedRecipeForRoot.current = projectRoot
      useThemeStudio.setState({
        activePresetId: null,
        simple: { ...state.saved_recipe.simple },
        recipe: state.saved_recipe.recipe,
      })
    } else if (!current.recipe && state.presets.length > 0) {
      const first = state.presets[0]
      useThemeStudio.setState({
        activePresetId: first.id,
        simple: { ...first.simple },
        recipe: first.recipe,
      })
    }
    if (state.atlases.length > 0) {
      const stillExists = current.selectedAtlas && state.atlases.some((a) => a.file === current.selectedAtlas)
      if (!stillExists) useThemeStudio.setState({ selectedAtlas: state.atlases[0].file })
    } else if (current.selectedAtlas) {
      useThemeStudio.setState({ selectedAtlas: null })
    }
  }

  // Carrega presets, bases e atlases ao abrir, trocar de projeto ou alternar base.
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
        if (alive) setPreviewError(errorText(err))
      },
    )
    return () => {
      alive = false
    }
  }, [open, projectRoot, activeBase])

  // Se a base escolhida ainda não está guardada (ou está sem XMLs), monitora a pasta UI do jogo a cada 2s.
  useEffect(() => {
    if (!open || (baseReady && !modernMissingXmls)) return
    let alive = true
    const timer = window.setInterval(() => {
      void themeApi.probeBase(activeBase).then((next) => {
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
      }).catch(() => undefined)
    }, 2000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [open, baseReady, modernMissingXmls, activeBase, t])

  // Fecha com Escape.
  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) closeThemeStudio()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, busy])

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

  // Preview com debounce ao alterar receita, atlas ou modo de recorte (funciona mesmo na Home!).
  useEffect(() => {
    if (!open || !baseReady || !recipe || !selectedAtlas) return
    const seq = ++previewSeq.current
    const timer = window.setTimeout(() => {
      setPreviewLoading(true)
      setPreviewError(null)
      // Uma prévia por vez: arrastar a cor pula as intermediárias em vez de empilhar pedidos.
      const ask = previewRunning.current.then(() =>
        seq === previewSeq.current ? themeApi.preview(recipe, selectedAtlas, cropMode, narrow) : null,
      )
      previewRunning.current = ask.catch(() => null)
      void ask.then(
        (result) => {
          if (seq !== previewSeq.current || !result) return
          setPreview(result)
          setPreviewLoading(false)
        },
        (err) => {
          if (seq !== previewSeq.current) return
          setPreviewError(errorText(err))
          setPreviewLoading(false)
        },
      )
    }, 180)
    return () => window.clearTimeout(timer)
  }, [open, baseReady, recipe, selectedAtlas, cropMode, narrow])

  // Reseta zoom apenas ao trocar de atlas ou modo de recorte (editar cores/presets mantém o foco).
  useEffect(() => {
    setFit(true)
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }, [selectedAtlas, cropMode, narrow])

  // Roda do mouse respeita o estilo de navegação (Configurações → Editor) e faz zoom no cursor.
  useEffect(() => {
    if (!open) return
    const node = stageRef.current
    if (!node) return
    const onWheel = (event: WheelEvent) => {
      const v = viewRef.current
      if (!v.preview?.ready) return
      const action = wheelAction(v.navigation, event)
      if (!action) return
      event.preventDefault()
      const z0 = v.fit ? v.computeFitScale() : v.zoom
      const p0 = v.fit ? { x: 0, y: 0 } : v.pan
      if (action.kind === 'pan') {
        if (v.fit) {
          setFit(false)
          setZoom(z0)
        }
        setPan({ x: p0.x + action.dx, y: p0.y + action.dy })
        return
      }
      const target = event.target as HTMLElement | null
      const pane = target?.closest('.gf-ts-pane') ?? paneRef.current ?? node
      const rect = pane.getBoundingClientRect()
      const mx = event.clientX - (rect.left + rect.width / 2)
      const my = event.clientY - (rect.top + rect.height / 2)
      const z1 = clampZoom(z0 * (action.zoomIn ? ZOOM_STEP : 1 / ZOOM_STEP))
      const ratio = z1 / z0
      setFit(false)
      setZoom(z1)
      setPan({ x: mx - (mx - p0.x) * ratio, y: my - (my - p0.y) * ratio })
    }
    node.addEventListener('wheel', onWheel, { passive: false })
    return () => node.removeEventListener('wheel', onWheel)
  }, [open])

  const computeFitScale = (): number => {
    const pane = paneRef.current ?? stageRef.current
    if (!pane || !preview?.width || !preview?.height) return 1
    const rect = pane.getBoundingClientRect()
    const availW = Math.max(64, rect.width - 24)
    const availH = Math.max(64, rect.height - 24)
    return Math.min(1, availW / preview.width, availH / preview.height)
  }

  viewRef.current = { fit, zoom, pan, preview, navigation, computeFitScale }

  if (!open) return null

  const effectiveZoom = fit ? computeFitScale() : zoom
  const displayPct = Math.round(effectiveZoom * 100)

  const handleZoomBy = (factor: number) => {
    const z0 = fit ? computeFitScale() : zoom
    const p0 = fit ? { x: 0, y: 0 } : pan
    const z1 = clampZoom(z0 * factor)
    const ratio = z1 / z0
    setFit(false)
    setZoom(z1)
    setPan({ x: p0.x * ratio, y: p0.y * ratio })
  }

  const handleZoomOneToOne = () => {
    setFit(false)
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }

  const handleZoomFit = () => {
    setFit(true)
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }

  const toDdsCoords = (rect: DOMRect, clientX: number, clientY: number): [number, number] => {
    const w = preview?.width ?? 1
    const h = preview?.height ?? 1
    const x = Math.max(0, Math.min(w, Math.round(((clientX - rect.left) / Math.max(1, rect.width)) * w)))
    const y = Math.max(0, Math.min(h, Math.round(((clientY - rect.top) / Math.max(1, rect.height)) * h)))
    return [x, y]
  }

  const commitMasksForAtlas = (nextList: ThemeMaskRect[]) => {
    if (!atlasKey || !recipe) return
    const nextMap: ThemeMasksMap = { ...(simple.protected_masks ?? {}) }
    if (nextList.length > 0) nextMap[atlasKey] = nextList
    else delete nextMap[atlasKey]
    const nextSimple: ThemeSimple = { ...simple, protected_masks: nextMap }
    const nextRecipe: ThemeRecipe = { ...recipe, protected_masks: nextMap }
    useThemeStudio.setState({ simple: nextSimple, recipe: nextRecipe })
  }

  const handleRemoveMask = (index: number) => {
    commitMasksForAtlas(currentMasks.filter((_, i) => i !== index))
  }

  const handleClearMasks = () => {
    commitMasksForAtlas([])
  }

  const handlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!preview?.ready) return
    const isPanButton = event.button === 1 || (event.button === 0 && event.altKey)
    if (event.button !== 0 && event.button !== 1) return
    const target = event.target as HTMLElement
    if (target.closest('.gf-ts-zoom-bar') || target.closest('.gf-ts-mask-del')) return
    if (event.button === 1) event.preventDefault()
    if (maskMode && !isPanButton) {
      const box = target.closest('.gf-ts-canvas-box') as HTMLElement | null
      if (!box) return
      const rect = box.getBoundingClientRect()
      const [sx, sy] = toDdsCoords(rect, event.clientX, event.clientY)
      maskDragRef.current = { rect, startX: sx, startY: sy }
      setMaskDraft([sx, sy, 0, 0])
      event.currentTarget.setPointerCapture(event.pointerId)
      return
    }
    const startZoom = fit ? computeFitScale() : zoom
    if (fit) {
      setFit(false)
      setZoom(startZoom)
    }
    dragRef.current = { x: event.clientX, y: event.clientY, px: pan.x, py: pan.y }
    setPanning(true)
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const mDrag = maskDragRef.current
    if (mDrag) {
      const [cx, cy] = toDdsCoords(mDrag.rect, event.clientX, event.clientY)
      const x = Math.min(mDrag.startX, cx)
      const y = Math.min(mDrag.startY, cy)
      setMaskDraft([x, y, Math.abs(cx - mDrag.startX), Math.abs(cy - mDrag.startY)])
      return
    }
    const drag = dragRef.current
    if (!drag) return
    setPan({ x: drag.px + (event.clientX - drag.x), y: drag.py + (event.clientY - drag.y) })
  }

  const handlePointerEnd = () => {
    if (maskDragRef.current) {
      const draft = maskDraft
      maskDragRef.current = null
      setMaskDraft(null)
      if (draft && draft[2] >= 6 && draft[3] >= 6) {
        commitMasksForAtlas([...currentMasks, draft])
      }
      return
    }
    dragRef.current = null
    setPanning(false)
  }

  const handleDoubleClick = (event: ReactMouseEvent<HTMLDivElement>) => {
    if (!preview?.ready || maskMode || (event.target as HTMLElement).closest('.gf-ts-zoom-bar')) return
    if (fit) {
      setFit(false)
      setZoom(2)
      setPan({ x: 0, y: 0 })
    } else {
      handleZoomFit()
    }
  }

  const updateSimple = (patch: Partial<ThemeSimple>) => {
    const next: ThemeSimple = { ...simple, ...patch }
    useThemeStudio.setState({ simple: next, activePresetId: null })
    void themeApi.derive(next).then(({ recipe: derived }) => {
      useThemeStudio.setState({ recipe: derived })
    })
  }

  const updateFill = (patch: Partial<ThemeFill>) => {
    if (simple.fill) updateSimple({ fill: { ...simple.fill, ...patch } })
  }

  const updatePattern = (patch: Partial<ThemePattern>) => {
    updateSimple({ pattern: { kind: 'carbon', strength: 50, size: 1, ...simple.pattern, ...patch } })
  }

  const pickPreset = (preset: ThemePreset) => {
    const masks = simple.protected_masks
    if (simple.base === 'current') {
      const next: ThemeSimple = {
        ...preset.simple,
        base: 'current',
        brightness: simple.brightness ?? 0,
        xml_font_sync: simple.xml_font_sync,
        protected_masks: masks,
      }
      useThemeStudio.setState({ activePresetId: preset.id, simple: next })
      void themeApi.derive(next).then(({ recipe: derived }) => {
        useThemeStudio.setState({ recipe: derived })
      })
      return
    }
    useThemeStudio.setState({
      activePresetId: preset.id,
      simple: { ...preset.simple, protected_masks: masks },
      recipe: masks ? { ...preset.recipe, protected_masks: masks } : preset.recipe,
    })
  }

  const handleSampleCurrent = async () => {
    try {
      const result = await themeApi.sampleCurrent()
      useThemeStudio.setState({
        activePresetId: null,
        simple: { ...result.simple },
        recipe: result.recipe,
      })
      if (missingAtlases.length > 0) {
        useThemeStudio.setState({ selectedAtlas: missingAtlases[0] })
      }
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
        void message('warning', t('Base UI Violet não encontrada'), result.error ?? t('Escolha uma pasta com as texturas roxas originais da UI Violet.'))
        return
      }
      showStatus(t('{count} textura(s) da base UI Violet importada(s).', { count: result.captured ?? 0 }), 8)
    } catch (err) {
      void message('error', t('Falha ao importar base'), errorText(err))
    }
  }

  const handleCreateNewProject = async () => {
    if (!recipe || !baseReady || busy) return
    const suggested = simple.name && simple.name !== 'Meu Tema' ? `STZ ${simple.name}` : 'STZ Novo Tema'
    const chosen = await prompt(t('Criar novo projeto'), t('Nome do novo projeto'), suggested)
    if (!chosen || !chosen.trim()) return
    setBusy(true)
    setProgress({ done: 0, total: 1, file: '' })
    try {
      const started = await themeApi.createProject(chosen.trim(), recipe, simple, {
        inherit_layout: isSameBaseStudioProject,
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

  const handleApplyMissingOnly = async () => {
    if (!recipe || !studio?.has_project || !baseReady || !missingAtlases.length || busy) return
    const sampleNames = missingAtlases.slice(0, 6).join(', ')
    const extra = missingAtlases.length > 6 ? ` (+${missingAtlases.length - 6})` : ''
    const ok = await confirm(
      t('Colorir só telas faltantes'),
      t('Isso vai gerar apenas {count} arquivo(s) que faltam ou ainda estão no padrão oficial ({files}), mantendo toda a arte customizada desta UI intacta.', {
        count: missingAtlases.length,
        files: `${sampleNames}${extra}`,
      }),
      { no: t('Cancelar'), yes: t('Aplicar só faltantes') },
    )
    if (!ok) return
    setBusy(true)
    setProgress({ done: 0, total: missingAtlases.length, file: '' })
    try {
      const started = await themeApi.apply(recipe, { mode: 'missing_only', simple })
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

  const handleApplyFull = async (forceReplaceExternal = false) => {
    if (!recipe || !studio?.has_project || !baseReady || busy) return
    const text = forceReplaceExternal
      ? t('Atenção: esta UI não foi criada pelo Estúdio. Substituir todas as texturas vai sobrescrever a arte original dela. Um backup automático será salvo em Versões e _theme_backup.')
      : t('Isso vai atualizar as texturas deste projeto com a paleta atual. Um backup automático é salvo em Versões e os originais ficam em _theme_backup.')
    const ok = await confirm(
      forceReplaceExternal ? t('Substituir todas as texturas?') : t('Atualizar este projeto'),
      text,
      { no: t('Cancelar'), yes: forceReplaceExternal ? t('Substituir tudo') : t('Atualizar agora') },
    )
    if (!ok) return
    setBusy(true)
    setProgress({ done: 0, total: 1, file: '' })
    try {
      const started = await themeApi.apply(recipe, { mode: 'full', simple })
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
    if (!recipe) return
    const blob = new Blob([JSON.stringify(recipe, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${(simple.name || 'tema').toLowerCase().replace(/[^a-z0-9-_]+/g, '-')}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  const handleImportJson = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    try {
      const parsed = JSON.parse(await file.text()) as ThemeRecipe
      if (!parsed || typeof parsed !== 'object' || !parsed.palette) {
        throw new Error(t('Arquivo JSON não parece ser uma receita de tema válida.'))
      }
      useThemeStudio.setState({
        activePresetId: null,
        simple: {
          ...simple,
          name: parsed.name || simple.name,
          base:
            parsed.base_type === 'official_ornate'
              ? 'official'
              : parsed.base_type === 'neutral_preserve'
                ? 'current'
                : 'modern',
          fill: (parsed as { fill?: ThemeFill }).fill ?? null,
          pattern: (parsed as { pattern?: ThemePattern }).pattern ?? null,
          mode: parsed.mode === 'light' ? 'light' : 'dark',
        },
        recipe: parsed,
      })
      showStatus(t('Receita importada: {name}', { name: parsed.name || file.name }), 6)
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
        return t('Base: backup do projeto')
      case 'project':
        return t('Base: projeto atual')
      case 'project_current':
        return t('Base: desenho atual (preservado)')
      default:
        return ''
    }
  }

  const pct = progress && progress.total > 0 ? Math.min(100, Math.round((progress.done / progress.total) * 100)) : 0
  const presets = studio?.presets ?? []

  return (
    <div className="gf-ts-overlay" role="dialog" aria-modal="true" aria-label={t('Estúdio de Temas')} data-testid="theme-studio-dialog">
      <div className="gf-ts-dialog">
        <header className="gf-ts-header">
          <div className="gf-ts-brand">
            <Icon name="palette" size={18} />
            <h1>{t('Estúdio de Temas')}</h1>
          </div>
          {studio?.project_name && (
            <span className="rounded-md border border-border bg-card px-2 py-0.5 text-[11.5px] text-muted">
              {studio.project_name}
            </span>
          )}
          {baseReady && baseStatus?.source && (
            <span className="rounded-md border border-accent-border/40 bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent-text">
              {sourceLabel(baseStatus.source)}
            </span>
          )}
          <span
            className="text-[12px] text-muted"
            data-testid="theme-studio-game"
            title={t('Em outros servidores, a UI criada pode ter controles que o jogo não conhece.')}
          >
            <GameText text={t('Testado no {game}')} />
          </span>
          <div className="flex-1" />
          <button
            className="icon-button"
            title={t('Fechar')}
            aria-label={t('Fechar')}
            disabled={busy}
            onClick={closeThemeStudio}
          >
            <Icon name="x" size={18} />
          </button>
        </header>

        <div className="gf-ts-body">
          <aside className="gf-ts-sidebar">
            <div className="gf-ts-controls">
              {modernMissingXmls && (
                <div className="flex flex-col gap-2 rounded-lg border border-warning/40 bg-warning/10 p-2.5 text-[12px]">
                  <p className="m-0 leading-snug text-text">
                    {t('A base UI Violet salva ainda não tem os XMLs originais. O preview funciona, mas para criar um projeto limpo sem misturar arquivos, selecione UI Violet no launcher uma vez ou importe a pasta.')}
                  </p>
                  <button
                    type="button"
                    className="btn h-7 text-[11.5px]"
                    onClick={() => void handleImportBaseFolder()}
                  >
                    {t('Escolher pasta com UI Violet…')}
                  </button>
                </div>
              )}

              {studio?.has_project && activeBase !== 'current' && !isSameBaseStudioProject && !isExternalProject && (
                <div className="flex flex-col gap-1 rounded-lg border border-border bg-card/70 p-2.5 text-[11.5px] text-muted">
                  <p className="m-0 leading-snug">
                    {t('Criar novo projeto aqui usa a base limpa ({base}), sem misturar arquivos de "{project}".', {
                      base: activeBase === 'official' ? t('UI Padrão') : 'UI Violet',
                      project: studio.project_name ?? '',
                    })}
                  </p>
                </div>
              )}

              {isExternalProject && activeBase !== 'current' && (
                <div className="flex flex-col gap-2 rounded-lg border border-warning/40 bg-warning/10 p-2.5 text-[12px]">
                  <p className="m-0 leading-snug text-text">
                    {t('UI customizada externa detectada. Suas texturas originais ficam protegidas — crie um projeto novo ou colora só as telas faltantes.')}
                  </p>
                  {studio?.sampled_palette && (
                    <button
                      type="button"
                      className="btn h-7 text-[11.5px]"
                      onClick={() => void handleSampleCurrent()}
                    >
                      <span className="gf-ts-swatches" aria-hidden="true">
                        {studio.sampled_palette.swatches.map((hex, i) => (
                          <span key={i} className="gf-ts-swatch" style={{ backgroundColor: hex }} />
                        ))}
                      </span>
                      {t('Puxar cores desta UI')}
                    </button>
                  )}
                </div>
              )}

              <div className="gf-ts-section">
                <span className="gf-ts-label">{t('Base da interface')}</span>
                <div className={`gf-ts-seg ${studio?.has_project ? 'gf-ts-seg-3' : 'gf-ts-seg-2'}`}>
                  {((studio?.has_project
                    ? [
                        ['modern', t('Moderna')],
                        ['official', t('Oficial (arabescos)')],
                        ['current', t('Projeto atual')],
                      ]
                    : [
                        ['modern', t('Moderna')],
                        ['official', t('Oficial (arabescos)')],
                      ]) as [ThemeBase, string][]
                  ).map(([val, label]) => (
                    <button
                      key={val}
                      className={simple.base === val ? 'is-active' : ''}
                      onClick={() => updateSimple({ base: val })}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="gf-ts-section">
                <span className="gf-ts-label">{t('Modo')}</span>
                <div className="gf-ts-seg gf-ts-seg-2">
                  {([['dark', t('Escuro')], ['light', t('Claro')]] as [ThemeMode, string][]).map(([val, label]) => (
                    <button
                      key={val}
                      className={simple.mode === val ? 'is-active' : ''}
                      onClick={() =>
                        updateSimple({
                          mode: val,
                          surface: val === 'light' ? '#F5F7FA' : '#181B22',
                          trim: '',
                        })
                      }
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="gf-ts-section">
                <span className="gf-ts-label">{t('Presets rápidos')}</span>
                <div className="gf-ts-presets">
                  {presets.map((preset) => (
                    <button
                      key={preset.id}
                      className={`gf-ts-preset ${activePresetId === preset.id ? 'is-active' : ''}`}
                      onClick={() => pickPreset(preset)}
                    >
                      <span className="gf-ts-swatches" aria-hidden="true">
                        {preset.swatches.map((hex, i) => (
                          <span key={i} className="gf-ts-swatch" style={{ backgroundColor: hex }} />
                        ))}
                      </span>
                      <span className="gf-ts-preset-name">{preset.name}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="gf-ts-section">
                <span className="gf-ts-label">{t('Cores principais')}</span>
                <div className="gf-ts-color-row">
                  <label htmlFor="ts-surface">{t('Fundo')}</label>
                  <div className="gf-ts-color-input">
                    <span className="gf-ts-hex">{simple.surface}</span>
                    <input
                      id="ts-surface"
                      type="color"
                      value={simple.surface}
                      onChange={(e) => updateSimple({ surface: e.target.value.toUpperCase() })}
                    />
                  </div>
                </div>
                <div className="gf-ts-color-row">
                  <label htmlFor="ts-accent">{t('Destaque')}</label>
                  <div className="gf-ts-color-input">
                    <span className="gf-ts-hex">{simple.accent}</span>
                    <input
                      id="ts-accent"
                      type="color"
                      value={simple.accent}
                      onChange={(e) => updateSimple({ accent: e.target.value.toUpperCase() })}
                    />
                  </div>
                </div>
                <div className="gf-ts-color-row">
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={Boolean(simple.trim)}
                      onChange={(e) => updateSimple({ trim: e.target.checked ? simple.accent : '' })}
                    />
                    {t('Borda personalizada')}
                  </label>
                  {simple.trim ? (
                    <div className="gf-ts-color-input">
                      <span className="gf-ts-hex">{simple.trim}</span>
                      <input
                        type="color"
                        value={simple.trim}
                        onChange={(e) => updateSimple({ trim: e.target.value.toUpperCase() })}
                      />
                    </div>
                  ) : (
                    <span className="text-[11.5px] text-muted">{t('Automática')}</span>
                  )}
                </div>
              </div>

              {simple.base !== 'official' && (
                <div className="gf-ts-section">
                  <span className="gf-ts-label">{t('Fundo das janelas')}</span>
                  <div className="gf-ts-seg gf-ts-seg-2">
                    <button className={simple.fill ? '' : 'is-active'} onClick={() => updateSimple({ fill: null })}>
                      {t('Cor lisa')}
                    </button>
                    <button
                      className={simple.fill ? 'is-active' : ''}
                      onClick={() => {
                        if (!simple.fill) {
                          updateSimple({ fill: { stops: [simple.accent, simple.surface], direction: 'diagonal' } })
                        }
                      }}
                    >
                      {t('Degradê')}
                    </button>
                  </div>
                  {simple.fill && (
                    <>
                      <div className="gf-ts-color-row">
                        <div className="gf-ts-color-input">
                          {simple.fill.stops.map((color, index) => (
                            <input
                              key={index}
                              type="color"
                              value={color}
                              aria-label={t('Cor {n} do degradê', { n: index + 1 })}
                              onChange={(e) =>
                                updateFill({
                                  stops: (simple.fill?.stops ?? []).map((old, i) =>
                                    i === index ? e.target.value.toUpperCase() : old,
                                  ),
                                })
                              }
                            />
                          ))}
                        </div>
                        <button
                          className="btn text-[12px]"
                          onClick={() => {
                            const stops = simple.fill?.stops ?? []
                            updateFill({ stops: stops.length > 2 ? stops.slice(0, 2) : [...stops, simple.surface] })
                          }}
                        >
                          {simple.fill.stops.length > 2 ? t('Usar 2 cores') : t('Usar 3 cores')}
                        </button>
                      </div>
                      <div className="gf-ts-seg gf-ts-seg-3">
                        {(
                          [
                            ['diagonal', t('Diagonal')],
                            ['horizontal', t('Horizontal')],
                            ['vertical', t('Vertical')],
                          ] as [ThemeFillDirection, string][]
                        ).map(([val, label]) => (
                          <button
                            key={val}
                            className={simple.fill?.direction === val ? 'is-active' : ''}
                            onClick={() => updateFill({ direction: val })}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                    </>
                  )}
                  <div className="gf-ts-color-row">
                    <span>{t('Trama')}</span>
                    <select
                      className="field min-w-0 max-w-[170px] flex-1 text-[12.5px]"
                      aria-label={t('Trama')}
                      data-testid="theme-pattern"
                      value={simple.pattern?.kind ?? ''}
                      onChange={(e) =>
                        e.target.value ? updatePattern({ kind: e.target.value as ThemePatternKind }) : updateSimple({ pattern: null })
                      }
                    >
                      <option value="">{t('Sem trama')}</option>
                      <option value="carbon">{t('Fibra de carbono')}</option>
                      <option value="grid">{t('Quadriculado')}</option>
                      <option value="diagonal">{t('Linhas diagonais')}</option>
                      <option value="dots">{t('Pontos')}</option>
                    </select>
                  </div>
                  {simple.pattern && (
                    <>
                      <label className="gf-ts-slider">
                        <span className="gf-ts-slider-head">
                          <span>{t('Intensidade da trama')}</span>
                          <span>{simple.pattern.strength}%</span>
                        </span>
                        <input
                          type="range"
                          min={10}
                          max={100}
                          step={5}
                          value={simple.pattern.strength}
                          onChange={(e) => updatePattern({ strength: Number(e.target.value) })}
                        />
                      </label>
                      <div className="gf-ts-seg gf-ts-seg-3">
                        {(
                          [
                            [1, t('Fina')],
                            [2, t('Média')],
                            [3, t('Grande')],
                          ] as [ThemePattern['size'], string][]
                        ).map(([val, label]) => (
                          <button
                            key={val}
                            className={simple.pattern?.size === val ? 'is-active' : ''}
                            onClick={() => updatePattern({ size: val })}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                    </>
                  )}
                  <div className="gf-ts-color-row">
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={Boolean(simple.outline)}
                        onChange={(e) => updateSimple({ outline: e.target.checked ? '#FFFFFF' : '' })}
                      />
                      {t('Contorno colorido')}
                    </label>
                    {simple.outline ? (
                      <div className="gf-ts-color-input">
                        <span className="gf-ts-hex">{simple.outline}</span>
                        <input
                          type="color"
                          value={simple.outline}
                          aria-label={t('Contorno colorido')}
                          onChange={(e) => updateSimple({ outline: e.target.value.toUpperCase() })}
                        />
                      </div>
                    ) : (
                      <span className="text-[11.5px] text-muted">{t('Automática')}</span>
                    )}
                  </div>
                </div>
              )}

              {simple.base === 'modern' && (
                <div className="gf-ts-section">
                  <span className="gf-ts-label">{t('Acabamento')}</span>
                  <div className="gf-ts-seg gf-ts-seg-3">
                    {(
                      [
                        ['flat', t('Clean')],
                        ['neumorphic', t('Suave')],
                        ['tactile_3d', t('Tátil 3D')],
                      ] as [ThemeFinish, string][]
                    ).map(([val, label]) => (
                      <button
                        key={val}
                        className={simple.finish === val ? 'is-active' : ''}
                        onClick={() => updateSimple({ finish: val })}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="gf-ts-section">
                <span className="gf-ts-label">{t('Barras HP / MP')}</span>
                <div className="gf-ts-seg gf-ts-seg-3">
                  {(
                    [
                      ['default', t('Padrão')],
                      ['harmonize', t('Harmonizar')],
                      ['custom', t('Escolher')],
                    ] as [ThemeHpMode, string][]
                  ).map(([val, label]) => (
                    <button
                      key={val}
                      className={simple.hp_mode === val ? 'is-active' : ''}
                      onClick={() => updateSimple({ hp_mode: val })}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                {simple.hp_mode === 'custom' && (
                  <div className="grid grid-cols-2 gap-1.5">
                    <div className="gf-ts-color-row">
                      <label htmlFor="ts-hp">HP</label>
                      <input
                        id="ts-hp"
                        type="color"
                        value={simple.hp_color}
                        onChange={(e) => updateSimple({ hp_color: e.target.value.toUpperCase() })}
                      />
                    </div>
                    <div className="gf-ts-color-row">
                      <label htmlFor="ts-mp">MP</label>
                      <input
                        id="ts-mp"
                        type="color"
                        value={simple.mp_color}
                        onChange={(e) => updateSimple({ mp_color: e.target.value.toUpperCase() })}
                      />
                    </div>
                  </div>
                )}
              </div>

              <details className="gf-ts-advanced">
                <summary>{t('Ajustes avançados')}</summary>
                <div className="gf-ts-advanced-body">
                  <label className="flex items-center gap-2 text-[12px] text-text">
                    <input
                      type="checkbox"
                      checked={simple.xml_font_sync}
                      onChange={(e) => updateSimple({ xml_font_sync: e.target.checked })}
                    />
                    {t('Ajustar contraste dos textos nos XMLs')}
                  </label>
                  {(simple.base === 'current' || simple.base === 'official') && (
                    <label className="gf-ts-slider">
                      <span className="gf-ts-slider-head">
                        <span>{t('Brilho')}</span>
                        <span>{Math.round((simple.brightness ?? 0) * 100) > 0 ? `+${Math.round((simple.brightness ?? 0) * 100)}%` : `${Math.round((simple.brightness ?? 0) * 100)}%`}</span>
                      </span>
                      <input
                        type="range"
                        min={-20}
                        max={20}
                        value={Math.round((simple.brightness ?? 0) * 100)}
                        onChange={(e) => updateSimple({ brightness: Number(e.target.value) / 100 })}
                      />
                    </label>
                  )}
                  {simple.base === 'modern' && simple.finish !== 'flat' && (
                    <>
                      <label className="gf-ts-slider">
                        <span className="gf-ts-slider-head">
                          <span>{t('Brilho da borda')}</span>
                          <span>{Math.round((simple.bevel_highlight_strength ?? 0.65) * 100)}%</span>
                        </span>
                        <input
                          type="range"
                          min={0}
                          max={100}
                          value={Math.round((simple.bevel_highlight_strength ?? 0.65) * 100)}
                          onChange={(e) => updateSimple({ bevel_highlight_strength: Number(e.target.value) / 100 })}
                        />
                      </label>
                      <label className="gf-ts-slider">
                        <span className="gf-ts-slider-head">
                          <span>{t('Profundidade da sombra')}</span>
                          <span>{Math.round((simple.bevel_shadow_strength ?? 0.6) * 100)}%</span>
                        </span>
                        <input
                          type="range"
                          min={0}
                          max={100}
                          value={Math.round((simple.bevel_shadow_strength ?? 0.6) * 100)}
                          onChange={(e) => updateSimple({ bevel_shadow_strength: Number(e.target.value) / 100 })}
                        />
                      </label>
                    </>
                  )}
                  <div className="flex gap-1.5">
                    <button className="btn flex-1 text-[12px]" onClick={() => fileInputRef.current?.click()}>
                      {t('Importar JSON')}
                    </button>
                    <button className="btn flex-1 text-[12px]" disabled={!recipe} onClick={handleExportJson}>
                      {t('Exportar JSON')}
                    </button>
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".json,application/json"
                      className="hidden"
                      onChange={(e) => void handleImportJson(e)}
                    />
                  </div>
                  {isExternalProject && (
                    <button
                      type="button"
                      className="btn btn-danger w-full text-[11.5px]"
                      disabled={!baseReady || !recipe || busy}
                      onClick={() => void handleApplyFull(true)}
                    >
                      {t('Substituir todas as texturas deste projeto…')}
                    </button>
                  )}
                </div>
              </details>
            </div>

            <footer className="gf-ts-footer">
              {progress && (
                <div className="gf-ts-progress">
                  <div className="flex justify-between gap-2">
                    <span className="truncate">{progress.file || t('Preparando…')}</span>
                    <span className="shrink-0 font-mono">{pct}%</span>
                  </div>
                  <div className="gf-ts-progress-bar">
                    <div style={{ width: `${pct}%` }} />
                  </div>
                </div>
              )}

              {!studio?.has_project ? (
                <button
                  className="btn btn-primary w-full"
                  disabled={!baseReady || !recipe || busy}
                  onClick={() => void handleCreateNewProject()}
                  data-testid="theme-studio-create"
                >
                  {busy ? t('Criando projeto…') : t('Criar novo projeto…')}
                </button>
              ) : activeBase === 'current' ? (
                <>
                  <button
                    className="btn btn-primary w-full"
                    disabled={!baseReady || !recipe || busy}
                    onClick={() => void handleCreateNewProject()}
                    data-testid="theme-studio-create"
                  >
                    {busy ? t('Criando projeto…') : t('Criar novo projeto…')}
                  </button>
                  <button
                    className="btn w-full text-[12px]"
                    disabled={!baseReady || !recipe || busy}
                    onClick={() => void handleApplyFull(false)}
                    data-testid="theme-studio-apply"
                  >
                    {busy ? t('Aplicando tema…') : t('Atualizar este projeto')}
                  </button>
                </>
              ) : isSameBaseStudioProject ? (
                <>
                  <button
                    className="btn btn-primary w-full"
                    disabled={!baseReady || !recipe || busy}
                    onClick={() => void handleApplyFull(false)}
                    data-testid="theme-studio-apply"
                  >
                    {busy ? t('Aplicando tema…') : t('Atualizar este projeto')}
                  </button>
                  <button
                    className="btn w-full text-[12px]"
                    disabled={!baseReady || !recipe || busy}
                    onClick={() => void handleCreateNewProject()}
                  >
                    {t('Salvar como novo projeto…')}
                  </button>
                </>
              ) : missingAtlases.length > 0 ? (
                <>
                  <button
                    className="btn btn-primary w-full"
                    disabled={!baseReady || !recipe || busy}
                    onClick={() => void handleApplyMissingOnly()}
                    data-testid="theme-studio-apply-missing"
                  >
                    {busy
                      ? t('Aplicando tema…')
                      : t('Colorir só telas faltantes ({count})', { count: missingAtlases.length })}
                  </button>
                  <button
                    className="btn w-full text-[12px]"
                    disabled={!baseReady || !recipe || busy}
                    onClick={() => void handleCreateNewProject()}
                  >
                    {t('Criar novo projeto…')}
                  </button>
                </>
              ) : (
                <button
                  className="btn btn-primary w-full"
                  disabled={!baseReady || !recipe || busy}
                  onClick={() => void handleCreateNewProject()}
                  data-testid="theme-studio-create"
                >
                  {busy ? t('Criando projeto…') : t('Criar novo projeto…')}
                </button>
              )}

              {studio?.has_backup && (
                <button
                  className="btn w-full text-[12px]"
                  disabled={busy}
                  onClick={() => void handleRestore()}
                >
                  {t('Restaurar originais')}
                </button>
              )}
              <p className="m-0 text-center text-[11px] text-muted">
                {t('Backup automático em Versões antes de aplicar.')}
              </p>
            </footer>
          </aside>

          <section className="gf-ts-preview">
            <div className="gf-ts-preview-bar">
              <select
                className="field min-w-0 max-w-[260px] flex-1 text-[12.5px]"
                value={selectedAtlas ?? ''}
                disabled={!studio?.atlases.length || !baseReady}
                onChange={(e) => useThemeStudio.setState({ selectedAtlas: e.target.value })}
                aria-label={t('Textura do preview')}
              >
                {(studio?.atlases ?? []).map((atlas) => (
                  <option key={atlas.file} value={atlas.file}>
                    {atlas.label}
                  </option>
                ))}
              </select>

              <div className="gf-ts-seg gf-ts-seg-2 w-[180px] shrink-0">
                <button className={cropMode ? 'is-active' : ''} onClick={() => setCropMode(true)}>
                  {t('Recorte 1:1')}
                </button>
                <button className={!cropMode ? 'is-active' : ''} onClick={() => setCropMode(false)}>
                  {t('Atlas inteiro')}
                </button>
              </div>

              <div className="gf-ts-seg gf-ts-seg-3 w-[230px] shrink-0">
                {(
                  [
                    ['after', t('Depois')],
                    ['before', t('Antes')],
                    ['split', t('Lado a lado')],
                  ] as [CompareView, string][]
                ).map(([val, label]) => (
                  <button
                    key={val}
                    className={compare === val ? 'is-active' : ''}
                    onClick={() => setCompare(val)}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <button
                type="button"
                className={`gf-ts-mask-btn ${maskMode ? 'is-active' : ''}`}
                disabled={!preview?.ready || !baseReady}
                onClick={() => setMaskMode((on) => !on)}
                title={t('Desenhe retângulos sobre áreas que o Estúdio não deve pintar')}
                data-testid="theme-studio-mask-toggle"
              >
                <Icon name="lock" size={14} />
                {t('Proteger área')}
                {currentMasks.length > 0 && <span className="gf-ts-mask-count">{currentMasks.length}</span>}
              </button>
              {currentMasks.length > 0 && (
                <button
                  type="button"
                  className="btn h-8 px-2.5 text-[11.5px]"
                  onClick={handleClearMasks}
                  title={t('Remover todas as máscaras deste atlas')}
                >
                  {t('Limpar')}
                </button>
              )}

              <div className="flex-1" />
              {preview?.ready && preview.width && preview.height && (
                <span className="shrink-0 font-mono text-[11.5px] text-muted">
                  {preview.width}×{preview.height} · {preview.ms} ms
                </span>
              )}
            </div>

            <div
              ref={stageRef}
              className={`gf-ts-stage ${compare === 'split' ? 'is-split' : ''} ${preview?.ready ? (maskMode ? 'is-masking' : panning ? 'is-panning' : 'is-pannable') : ''}`}
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerEnd}
              onPointerCancel={handlePointerEnd}
              onDoubleClick={handleDoubleClick}
            >
              {!baseReady ? (
                <div className="flex max-w-md flex-col items-center gap-3 rounded-xl border border-warning/40 bg-card px-6 py-5 text-center shadow-lg">
                  <Icon name="info" size={24} className="text-warning" />
                  <h2 className="m-0 text-[15px] font-semibold text-bright">
                    {activeBase === 'modern'
                      ? t('Precisamos da base UI Violet uma vez')
                      : t('Precisamos da base UI Padrão uma vez')}
                  </h2>
                  <p className="m-0 text-[12.5px] leading-relaxed text-muted">
                    {activeBase === 'modern'
                      ? t('No launcher do jogo, selecione UI Violet e clique em Jogar uma vez — detectamos automaticamente.')
                      : t('No launcher do jogo, selecione UI Padrão e clique em Jogar uma vez — detectamos automaticamente.')}
                  </p>
                  <span className="text-[11.5px] text-accent-text">
                    {t('Aguardando o launcher aplicar a UI…')}
                  </span>
                  {activeBase === 'modern' && (
                    <button className="btn mt-1" onClick={() => void handleImportBaseFolder()}>
                      {t('Escolher pasta com UI Violet…')}
                    </button>
                  )}
                </div>
              ) : previewError ? (
                <div className="rounded-lg border border-danger/40 bg-card px-5 py-4 text-center text-[13px] text-danger">
                  {previewError}
                </div>
              ) : !preview?.ready || !preview.before || !preview.after ? (
                <div className="rounded-lg border border-border bg-card px-5 py-4 text-center text-[13px] text-muted">
                  {t('Gerando preview…')}
                </div>
              ) : (() => {
                const pw = preview.width ?? 1
                const ph = preview.height ?? 1
                const boxStyle = fit
                  ? ({ '--ts-scale': effectiveZoom } as React.CSSProperties)
                  : ({
                      width: pw,
                      height: ph,
                      maxWidth: 'none',
                      maxHeight: 'none',
                      transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                      transformOrigin: 'center center',
                      '--ts-scale': zoom,
                    } as React.CSSProperties)
                const renderMaskLayer = (interactive: boolean) => (
                  <div className="gf-ts-mask-layer">
                    {currentMasks.map(([mx, my, mw, mh], idx) => (
                      <div
                        key={idx}
                        className="gf-ts-mask-rect"
                        style={{
                          left: `${(mx / pw) * 100}%`,
                          top: `${(my / ph) * 100}%`,
                          width: `${(mw / pw) * 100}%`,
                          height: `${(mh / ph) * 100}%`,
                        }}
                      >
                        {interactive && (
                          <button
                            type="button"
                            className="gf-ts-mask-del"
                            title={t('Remover máscara')}
                            aria-label={t('Remover máscara')}
                            onClick={(e) => {
                              e.stopPropagation()
                              handleRemoveMask(idx)
                            }}
                          >
                            ×
                          </button>
                        )}
                      </div>
                    ))}
                    {maskDraft && maskDraft[2] > 0 && maskDraft[3] > 0 && (
                      <div
                        className="gf-ts-mask-draft"
                        style={{
                          left: `${(maskDraft[0] / pw) * 100}%`,
                          top: `${(maskDraft[1] / ph) * 100}%`,
                          width: `${(maskDraft[2] / pw) * 100}%`,
                          height: `${(maskDraft[3] / ph) * 100}%`,
                        }}
                      />
                    )}
                  </div>
                )
                const renderBox = (src: string, alt: string, interactive: boolean) => (
                  <div className={`gf-ts-canvas-box ${fit ? 'is-fit' : ''}`} style={boxStyle}>
                    <img
                      src={src}
                      alt={alt}
                      draggable={false}
                      className={`gf-ts-img ${!fit && zoom >= 1.5 ? 'is-pixelated' : ''} ${previewLoading ? 'is-loading' : ''}`}
                      style={fit ? undefined : { width: pw, height: ph }}
                    />
                    {renderMaskLayer(interactive)}
                  </div>
                )
                return compare === 'split' ? (
                  <>
                    <div ref={paneRef} className="gf-ts-pane">
                      <span className="gf-ts-img-tag">{t('Antes')}</span>
                      {renderBox(preview.before, t('Antes'), true)}
                    </div>
                    <div className="gf-ts-pane">
                      <span className="gf-ts-img-tag">{t('Depois')}</span>
                      {renderBox(preview.after, t('Depois'), true)}
                    </div>
                  </>
                ) : (
                  <div ref={paneRef} className="gf-ts-pane">
                    <span className="gf-ts-img-tag">{compare === 'before' ? t('Antes') : t('Depois')}</span>
                    {renderBox(compare === 'before' ? preview.before : preview.after, compare === 'before' ? t('Antes') : t('Depois'), true)}
                  </div>
                )
              })()}

              {preview?.ready && baseReady && (
                <div className="gf-ts-zoom-bar" role="toolbar" aria-label={t('Controles de zoom')}>
                  <button type="button" title={t('Reduzir zoom')} aria-label={t('Reduzir zoom')} onClick={() => handleZoomBy(1 / ZOOM_STEP)}>
                    −
                  </button>
                  <span className="gf-ts-zoom-pct">{displayPct}%</span>
                  <button type="button" title={t('Aumentar zoom')} aria-label={t('Aumentar zoom')} onClick={() => handleZoomBy(ZOOM_STEP)}>
                    +
                  </button>
                  <button
                    type="button"
                    className={!fit && Math.abs(zoom - 1) < 0.02 ? 'is-active' : ''}
                    title={t('Tamanho real (1:1)')}
                    onClick={handleZoomOneToOne}
                  >
                    1:1
                  </button>
                  <button type="button" className={fit ? 'is-active' : ''} onClick={handleZoomFit}>
                    {t('Enquadrar')}
                  </button>
                </div>
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  )
}
