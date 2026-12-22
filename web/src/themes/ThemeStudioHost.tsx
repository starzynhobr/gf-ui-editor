// Estúdio de Temas: presets, bases limpas (UI Violet / UI Padrão), preview rápido e aplicação segura.
import { useEffect, useRef, useState, type ChangeEvent, type PointerEvent as ReactPointerEvent, type WheelEvent as ReactWheelEvent } from 'react'
import { on } from '../bridge'
import { errorText } from '../api'
import { useT } from '../i18n'
import { showStatus, useShell } from '../store'
import { Icon } from '../ui/Icon'
import { confirm, message } from '../ui/dialogs'
import { closeThemeStudio, useThemeStudio } from './index'
import {
  themeApi,
  type ThemeBase,
  type ThemeBaseSource,
  type ThemeDoneEvent,
  type ThemeFinish,
  type ThemeHpMode,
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
  const [compare, setCompare] = useState<CompareView>('after')
  const [cropMode, setCropMode] = useState(true)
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
  const previewSeq = useRef(0)

  const activeBase: ThemeBase = simple.base === 'official' ? 'official' : 'modern'
  const baseStatus = studio?.bases?.[activeBase] ?? null
  const baseReady = Boolean(baseStatus?.ready)

  const applyLoadedState = (state: ThemeStudioState) => {
    setStudio(state)
    setBusy(state.busy)
    const current = useThemeStudio.getState()
    if (!current.recipe && state.presets.length > 0) {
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
    if (!open) return
    let alive = true
    void themeApi.state(activeBase).then(
      (state) => {
        if (alive) applyLoadedState(state)
      },
      (err) => {
        if (alive) setPreviewError(errorText(err))
      },
    )
    return () => {
      alive = false
    }
  }, [open, projectRoot, activeBase])

  // Se a base escolhida ainda não está guardada, monitora a pasta UI do jogo a cada 2s.
  useEffect(() => {
    if (!open || !studio?.has_project || baseReady) return
    let alive = true
    const timer = window.setInterval(() => {
      void themeApi.probeBase(activeBase).then((next) => {
        if (!alive) return
        if (next.bases?.[activeBase]?.ready) {
          applyLoadedState(next)
          showStatus(
            activeBase === 'modern'
              ? t('Base UI Violet detectada e salva para gerar temas.')
              : t('Base UI Padrão (oficial) detectada e salva.'),
            8,
          )
        }
      }).catch(() => undefined)
    }, 2000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [open, studio?.has_project, baseReady, activeBase, t])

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
      if (data.ok) {
        setStudio((prev) => (prev ? { ...prev, has_backup: true, busy: false } : prev))
        showStatus(
          t('Tema aplicado: {dds} textura(s) e {xml} XML(s) atualizados. Backup salvo em Versões.', {
            dds: data.dds_processed ?? 0,
            xml: data.xml_updated ?? 0,
          }),
          10,
        )
        useShell.setState((state) => ({ revision: state.revision + 1 }))
      } else {
        void message('error', t('Falha ao aplicar tema'), data.error ?? t('Erro inesperado.'))
      }
    })
    return () => {
      offProgress()
      offDone()
    }
  }, [t])

  // Preview com debounce ao alterar receita, atlas ou modo de recorte.
  useEffect(() => {
    if (!open || !studio?.has_project || !baseReady || !recipe || !selectedAtlas) return
    const seq = ++previewSeq.current
    const timer = window.setTimeout(() => {
      setPreviewLoading(true)
      setPreviewError(null)
      void themeApi.preview(recipe, selectedAtlas, cropMode).then(
        (result) => {
          if (seq !== previewSeq.current) return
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
  }, [open, studio?.has_project, baseReady, recipe, selectedAtlas, cropMode])

  // Reseta zoom apenas ao trocar de atlas ou modo de recorte (editar cores/presets mantém o foco).
  useEffect(() => {
    setFit(true)
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }, [selectedAtlas, cropMode])

  if (!open) return null

  const computeFitScale = (): number => {
    const pane = paneRef.current ?? stageRef.current
    if (!pane || !preview?.width || !preview?.height) return 1
    const rect = pane.getBoundingClientRect()
    const availW = Math.max(64, rect.width - 24)
    const availH = Math.max(64, rect.height - 24)
    return Math.min(1, availW / preview.width, availH / preview.height)
  }

  const effectiveZoom = fit ? computeFitScale() : zoom
  const displayPct = Math.round(effectiveZoom * 100)

  const handleZoomBy = (factor: number) => {
    const base = fit ? computeFitScale() : zoom
    setFit(false)
    setZoom(clampZoom(base * factor))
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

  const handleWheel = (event: ReactWheelEvent<HTMLDivElement>) => {
    if (!preview?.ready) return
    event.preventDefault()
    handleZoomBy(event.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP)
  }

  const handlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!preview?.ready || event.button !== 0) return
    if ((event.target as HTMLElement).closest('.gf-ts-zoom-bar')) return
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
    const drag = dragRef.current
    if (!drag) return
    setPan({ x: drag.px + (event.clientX - drag.x), y: drag.py + (event.clientY - drag.y) })
  }

  const handlePointerEnd = () => {
    dragRef.current = null
    setPanning(false)
  }

  const handleDoubleClick = (event: React.MouseEvent<HTMLDivElement>) => {
    if (!preview?.ready || (event.target as HTMLElement).closest('.gf-ts-zoom-bar')) return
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

  const pickPreset = (preset: ThemePreset) => {
    useThemeStudio.setState({
      activePresetId: preset.id,
      simple: { ...preset.simple },
      recipe: preset.recipe,
    })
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

  const handleApply = async () => {
    if (!recipe || !studio?.has_project || !baseReady || busy) return
    const ok = await confirm(
      t('Aplicar tema no projeto'),
      t('Isso vai recolorir as texturas da UI atual. Um backup automático é salvo em Versões e os originais ficam guardados em _theme_backup.'),
      { no: t('Cancelar'), yes: t('Aplicar agora') },
    )
    if (!ok) return
    setBusy(true)
    setProgress({ done: 0, total: 1, file: '' })
    try {
      const started = await themeApi.apply(recipe)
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
          base: parsed.base_type === 'official_ornate' ? 'official' : 'modern',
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
              <div className="gf-ts-section">
                <span className="gf-ts-label">{t('Base da interface')}</span>
                <div className="gf-ts-seg gf-ts-seg-2">
                  {([['modern', t('Moderna')], ['official', t('Oficial (arabescos)')]] as [ThemeBase, string][]).map(([val, label]) => (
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
              <button
                className="btn btn-primary w-full"
                disabled={!studio?.has_project || !baseReady || !recipe || busy}
                onClick={() => void handleApply()}
                data-testid="theme-studio-apply"
              >
                {busy ? t('Aplicando tema…') : t('Aplicar no projeto')}
              </button>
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

              <div className="flex-1" />
              {preview?.ready && preview.width && preview.height && (
                <span className="shrink-0 font-mono text-[11.5px] text-muted">
                  {preview.width}×{preview.height} · {preview.ms} ms
                </span>
              )}
            </div>

            <div
              ref={stageRef}
              className={`gf-ts-stage ${compare === 'split' ? 'is-split' : ''} ${preview?.ready ? (panning ? 'is-panning' : 'is-pannable') : ''}`}
              onWheel={handleWheel}
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerEnd}
              onPointerCancel={handlePointerEnd}
              onDoubleClick={handleDoubleClick}
            >
              {!studio?.has_project ? (
                <div className="rounded-lg border border-border bg-card px-5 py-4 text-center text-[13px] text-muted">
                  {t('Abra um projeto para visualizar e aplicar temas.')}
                </div>
              ) : !baseReady ? (
                <div className="flex max-w-md flex-col items-center gap-3 rounded-xl border border-warning/40 bg-card px-6 py-5 text-center shadow-lg">
                  <Icon name="info" size={24} className="text-warning" />
                  <h2 className="m-0 text-[15px] font-semibold text-bright">
                    {activeBase === 'modern'
                      ? t('Precisamos da base UI Violet uma vez')
                      : t('Precisamos da base UI Padrão uma vez')}
                  </h2>
                  <p className="m-0 text-[12.5px] leading-relaxed text-muted">
                    {activeBase === 'modern'
                      ? t('Este projeto já está colorido com outra paleta. No launcher do jogo, selecione UI Violet e clique em Jogar uma vez — detectamos automaticamente.')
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
              ) : compare === 'split' ? (
                <>
                  <div ref={paneRef} className="gf-ts-pane">
                    <span className="gf-ts-img-tag">{t('Antes')}</span>
                    <img
                      src={preview.before}
                      alt={t('Antes')}
                      draggable={false}
                      className={`gf-ts-img ${fit ? 'is-fit' : ''} ${!fit && zoom >= 1.5 ? 'is-pixelated' : ''} ${previewLoading ? 'is-loading' : ''}`}
                      style={
                        fit
                          ? undefined
                          : {
                              width: preview.width,
                              height: preview.height,
                              maxWidth: 'none',
                              maxHeight: 'none',
                              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                              transformOrigin: 'center center',
                            }
                      }
                    />
                  </div>
                  <div className="gf-ts-pane">
                    <span className="gf-ts-img-tag">{t('Depois')}</span>
                    <img
                      src={preview.after}
                      alt={t('Depois')}
                      draggable={false}
                      className={`gf-ts-img ${fit ? 'is-fit' : ''} ${!fit && zoom >= 1.5 ? 'is-pixelated' : ''} ${previewLoading ? 'is-loading' : ''}`}
                      style={
                        fit
                          ? undefined
                          : {
                              width: preview.width,
                              height: preview.height,
                              maxWidth: 'none',
                              maxHeight: 'none',
                              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                              transformOrigin: 'center center',
                            }
                      }
                    />
                  </div>
                </>
              ) : (
                <div ref={paneRef} className="gf-ts-pane">
                  <span className="gf-ts-img-tag">{compare === 'before' ? t('Antes') : t('Depois')}</span>
                  <img
                    src={compare === 'before' ? preview.before : preview.after}
                    alt={compare === 'before' ? t('Antes') : t('Depois')}
                    draggable={false}
                    className={`gf-ts-img ${fit ? 'is-fit' : ''} ${!fit && zoom >= 1.5 ? 'is-pixelated' : ''} ${previewLoading ? 'is-loading' : ''}`}
                    style={
                      fit
                        ? undefined
                        : {
                            width: preview.width,
                            height: preview.height,
                            maxWidth: 'none',
                            maxHeight: 'none',
                            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                            transformOrigin: 'center center',
                          }
                    }
                  />
                </div>
              )}

              {preview?.ready && baseReady && studio?.has_project && (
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
