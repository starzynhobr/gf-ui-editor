// Painel direito "Ajustes": parte "Base" e controles dos módulos liberados da receita v2.
import { useRef, type ChangeEvent, type CSSProperties } from 'react'
import { useT } from '../i18n'
import {
  CHARACTER_IMAGE_ASSETS,
  SCENE_WINDOWS,
  WINDOW_OVERRIDE_MODULES,
  type ButtonFill,
  type ButtonShape,
  type CharacterLayout,
  type CornerOrnament,
  type CornerShape,
  type CornerWhere,
  type HudChargeShape,
  type HudPhotoShape,
  type HudPlace,
  type HudPlateShape,
  type IconColorMode,
  type MedalShape,
  type ModuleId,
  type PatternKindV2,
  type RecipeV2,
  type ResolvedWindowRecipe,
  type SlotShape,
  type StudioPartId,
  type TitleStyle,
  type TopButtonShape,
  type WindowOverrideModuleId,
} from './recipe'
import { HudModelGrid, useHudModels } from './HudModels'
import { ImagesPanel } from './ImagesPanel'
import type { WindowImage } from './recipe'
import { BUTTON_CLIPS, PLATE_CLIPS, SHAPE_CLIPS, contrastRatio, cornerClipPath, patternLayerCss } from './shapes'
import type {
  ThemeBase,
  ThemeFillDirection,
  ThemeHpMode,
  ThemeMode,
  ThemeSimple,
  ThemeStudioState,
} from './themeApi'

export interface PartMeta {
  id: StudioPartId
  group: 'base' | 'windows' | 'controls' | 'screens' | 'details'
  name: string
  description: string
  iconPath: string
  overridable?: boolean
}

interface OptionChoice<T extends string> {
  value: T
  label: string
  previewStyle?: CSSProperties
}

function ColorRow({
  label,
  value,
  onChange,
  onRelease,
}: {
  label: string
  value: string
  onChange: (hex: string) => void
  onRelease: () => void
}) {
  return (
    <label className="gf-ts-ctrl-color">
      <span className="gf-ts-ctrl-label">{label}</span>
      <span className="gf-ts-ctrl-hex">{value}</span>
      <input
        type="color"
        value={value}
        onInput={(e) => onChange((e.target as HTMLInputElement).value.toLowerCase())}
        onChange={(e) => onChange(e.target.value.toLowerCase())}
        onBlur={onRelease}
      />
    </label>
  )
}

function RangeRow({
  label,
  value,
  min,
  max,
  step = 1,
  unit = '',
  onChange,
  onRelease,
}: {
  label: string
  value: number
  min: number
  max: number
  step?: number
  unit?: string
  onChange: (next: number) => void
  onRelease: () => void
}) {
  return (
    <label className="gf-ts-ctrl-range">
      <span className="gf-ts-ctrl-range-head">
        <span className="gf-ts-ctrl-label">{label}</span>
        <span className="gf-ts-ctrl-val">
          {value}
          {unit}
        </span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        onPointerUp={onRelease}
        onKeyUp={onRelease}
        onBlur={onRelease}
      />
    </label>
  )
}

function CheckRow({
  label,
  checked,
  onChange,
}: {
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
}) {
  return (
    <label className="gf-ts-ctrl-check">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span className="gf-ts-ctrl-label">{label}</span>
    </label>
  )
}

function OptionGrid<T extends string>({
  label,
  value,
  options,
  columns = 3,
  onSelect,
}: {
  label: string
  value: T
  options: readonly OptionChoice<T>[]
  columns?: number
  onSelect: (val: T) => void
}) {
  return (
    <div role="group" aria-label={label} className="gf-ts-ctrl-group">
      <span className="gf-ts-ctrl-label">{label}</span>
      <div className="gf-ts-opt-grid" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
        {options.map((opt) => {
          const active = value === opt.value
          return (
            <button
              key={opt.value}
              type="button"
              className={`gf-ts-opt-btn ${active ? 'is-active' : ''}`}
              aria-pressed={active}
              onClick={() => onSelect(opt.value)}
            >
              {opt.previewStyle && <span className="gf-ts-opt-preview" style={opt.previewStyle} aria-hidden="true" />}
              <span>{opt.label}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

export interface StudioInspectorProps {
  part: PartMeta
  recipe: RecipeV2
  effectiveWindow: ResolvedWindowRecipe
  simple: ThemeSimple
  studio: ThemeStudioState | null
  scope: string
  enabledModules: ReadonlySet<string>
  moduleControls: Record<string, string[]>
  studioAll: boolean
  imageWindow: string
  onSelectImageWindow: (id: string) => void
  onChangeImages: (next: Record<string, WindowImage>, coalesceKey?: string) => void
  uploadImageUrl: string | null
  busy: boolean
  activeBase: ThemeBase
  baseReady: boolean
  modernMissingXmls: boolean
  isExternalProject: boolean
  isSameBaseStudioProject: boolean
  missingCount: number
  onChangeScope: (scope: string) => void
  onClearWindowOverride: () => void
  onPatchModule: <M extends ModuleId>(module: M, patch: Partial<RecipeV2[M]>, coalesceKey?: string) => void
  onEndDrag: () => void
  onUpdateSimple: (patch: Partial<ThemeSimple>, coalesceKey?: string) => void
  onUploadCharacterImage: (dataUrl: string) => void
  onImportBaseFolder: () => void
  onSampleCurrent: () => void
  onExportJson: () => void
  onImportJson: (event: ChangeEvent<HTMLInputElement>) => void
  onApplyMissing: () => void
  onApplyExternalReplace: () => void
  onRestoreOriginals: () => void
}

export function StudioInspector({
  part,
  recipe,
  effectiveWindow,
  simple,
  studio,
  scope,
  enabledModules,
  moduleControls,
  studioAll,
  imageWindow,
  onSelectImageWindow,
  onChangeImages,
  uploadImageUrl,
  busy,
  activeBase,
  baseReady,
  modernMissingXmls,
  isExternalProject,
  isSameBaseStudioProject,
  missingCount,
  onChangeScope,
  onClearWindowOverride,
  onPatchModule,
  onEndDrag,
  onUpdateSimple,
  onUploadCharacterImage,
  onImportBaseFolder,
  onSampleCurrent,
  onExportJson,
  onImportJson,
  onApplyMissing,
  onApplyExternalReplace,
  onRestoreOriginals,
}: StudioInspectorProps) {
  const t = useT()
  const jsonInputRef = useRef<HTMLInputElement>(null)

  const hasControl = (mod: ModuleId, field: string): boolean => {
    if (studioAll) return true
    const allowed = moduleControls[mod]
    if (!allowed || allowed.length === 0) return true
    return allowed.includes(field)
  }

  const isOverridable =
    part.id !== 'base' &&
    enabledModules.has('windows') &&
    (WINDOW_OVERRIDE_MODULES as readonly string[]).includes(part.id)
  const hasOwnOverride =
    isOverridable &&
    scope !== 'all' &&
    Boolean(recipe.windows[scope]?.[part.id as WindowOverrideModuleId])

  const shapePreview = (clip: string): CSSProperties => ({
    width: 30,
    height: 30,
    background: 'var(--color-icon)',
    clipPath: clip,
  })

  const photoOptions: OptionChoice<HudPhotoShape>[] = [
    { value: 'square', label: t('Quadro'), previewStyle: shapePreview(SHAPE_CLIPS.square) },
    { value: 'round', label: t('Redondo'), previewStyle: shapePreview(SHAPE_CLIPS.round) },
    { value: 'crystal', label: t('Cristal'), previewStyle: shapePreview(SHAPE_CLIPS.crystal) },
    { value: 'helm', label: t('Timão'), previewStyle: shapePreview(SHAPE_CLIPS.helm) },
    { value: 'shield', label: t('Escudo'), previewStyle: shapePreview(SHAPE_CLIPS.shield) },
    { value: 'diamond', label: t('Losango'), previewStyle: shapePreview(SHAPE_CLIPS.diamond) },
    { value: 'heart', label: t('Coração'), previewStyle: shapePreview(SHAPE_CLIPS.heart) },
  ]

  const plateOptions: OptionChoice<HudPlateShape>[] = [
    { value: 'straight', label: t('Reta'), previewStyle: { width: 58, height: 20, background: 'var(--color-icon)', clipPath: PLATE_CLIPS.straight } },
    { value: 'chamfer', label: t('Chanfro'), previewStyle: { width: 58, height: 20, background: 'var(--color-icon)', clipPath: PLATE_CLIPS.chamfer } },
    { value: 'blade', label: t('Lâmina'), previewStyle: { width: 58, height: 20, background: 'var(--color-icon)', clipPath: PLATE_CLIPS.blade } },
    { value: 'ribbon', label: t('Fita'), previewStyle: { width: 58, height: 20, background: 'var(--color-icon)', clipPath: PLATE_CLIPS.ribbon } },
    { value: 'wing', label: t('Asa'), previewStyle: { width: 58, height: 20, background: 'var(--color-icon)', clipPath: PLATE_CLIPS.wing } },
  ]

  const handleCharFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') onUploadCharacterImage(reader.result)
    }
    reader.readAsDataURL(file)
  }

  const hudModels = useHudModels(recipe, part.id === 'hud' && activeBase === 'modern')

  const w = effectiveWindow.window
  const ti = effectiveWindow.title
  const co = effectiveWindow.corners
  const pa = effectiveWindow.pattern
  const bt = effectiveWindow.buttons
  const tb = effectiveWindow.topButtons
  const sl = effectiveWindow.slots

  const fillStops = simple.fill?.stops ?? [w.color.toUpperCase(), w.color2.toUpperCase()]
  const fillDir: ThemeFillDirection = simple.fill?.direction ?? 'diagonal'

  const updateGradientStops = (stops: string[], coalesceKey?: string) => {
    const first = stops[0].toLowerCase()
    const last = stops[stops.length - 1].toLowerCase()
    onUpdateSimple({ fill: { stops: stops.map((c) => c.toUpperCase()), direction: fillDir } }, coalesceKey)
    onPatchModule('window', { fill: 'gradient', color: first, color2: last }, coalesceKey)
  }

  const textContrast = contrastRatio(recipe.text.color, recipe.window.panel)
  const titleContrast = contrastRatio(
    recipe.text.titleColor,
    recipe.title.style === 'line' ? recipe.window.color : recipe.title.top,
  )
  const worstContrast = Math.min(textContrast, titleContrast)

  const fullPatternSupport = studioAll || !moduleControls.pattern?.length
  const legacyEngineWindowControls = !studioAll && activeBase !== 'modern'

  const supportedPatternOptions: OptionChoice<PatternKindV2>[] = [
    {
      value: 'none',
      label: t('Sem trama'),
      previewStyle: { width: 62, height: 34, background: 'var(--color-border-strong)' },
    },
    {
      value: 'carbon',
      label: t('Carbono'),
      previewStyle: { width: 62, height: 34, background: `${patternLayerCss('carbon', '#ffffff', 90, 12)}, linear-gradient(#2b3040, #2b3040)` },
    },
    {
      value: 'grid',
      label: t('Quadriculado'),
      previewStyle: { width: 62, height: 34, background: `${patternLayerCss('grid', '#ffffff', 90, 12)}, linear-gradient(#2b3040, #2b3040)` },
    },
    ...(fullPatternSupport
      ? [
          {
            value: 'diamond' as const,
            label: t('Losangos'),
            previewStyle: { width: 62, height: 34, background: `${patternLayerCss('diamond', '#ffffff', 90, 12)}, linear-gradient(#2b3040, #2b3040)` },
          },
        ]
      : []),
    {
      value: 'lines',
      label: t('Linhas'),
      previewStyle: { width: 62, height: 34, background: `${patternLayerCss('lines', '#ffffff', 90, 12)}, linear-gradient(#2b3040, #2b3040)` },
    },
    {
      value: 'dots',
      label: t('Pontos'),
      previewStyle: { width: 62, height: 34, background: `${patternLayerCss('dots', '#ffffff', 90, 12)}, linear-gradient(#2b3040, #2b3040)` },
    },
    ...(fullPatternSupport
      ? [
          {
            value: 'planks' as const,
            label: t('Tábuas'),
            previewStyle: { width: 62, height: 34, background: `${patternLayerCss('planks', '#ffffff', 90, 12)}, linear-gradient(#2b3040, #2b3040)` },
          },
        ]
      : []),
  ]

  return (
    <aside aria-label={t('Ajustes')} className="gf-ts-inspector" data-testid="studio-inspector">
      <div className="gf-ts-inspector-head">
        <h2>{part.name}</h2>
        <p>{part.description}</p>
      </div>

      {isOverridable && (
        <div className="gf-ts-ctrl-group">
          <label htmlFor="gf-ts-scope-select" className="gf-ts-ctrl-label">
            {t('Vale para')}
          </label>
          <select
            id="gf-ts-scope-select"
            className="gf-ts-select"
            value={scope}
            onChange={(e) => onChangeScope(e.target.value)}
            data-testid="studio-scope-select"
          >
            <option value="all">{t('Todas as janelas')}</option>
            {SCENE_WINDOWS.map((win) => (
              <option key={win.id} value={win.id}>
                {t('Só {name}', { name: win.label })}
              </option>
            ))}
          </select>
          {hasOwnOverride && (
            <button type="button" className="gf-ts-link-btn" onClick={onClearWindowOverride}>
              {t('Voltar a seguir as outras janelas')}
            </button>
          )}
        </div>
      )}

      {/* ---- BASE ---- */}
      {part.id === 'base' && (
        <>
          {modernMissingXmls && (
            <div className="gf-ts-callout is-warn">
              <p>
                {t(
                  'A base UI Violet salva ainda não tem os XMLs originais. O preview funciona, mas para criar um projeto limpo sem misturar arquivos, selecione UI Violet no launcher uma vez ou importe a pasta.',
                )}
              </p>
              <button type="button" className="gf-ts-btn" onClick={onImportBaseFolder}>
                {t('Escolher pasta com UI Violet…')}
              </button>
            </div>
          )}

          {studio?.has_project && activeBase !== 'current' && !isSameBaseStudioProject && !isExternalProject && (
            <div className="gf-ts-callout">
              <p>
                {t('Criar novo projeto aqui usa a base limpa ({base}), sem misturar arquivos de "{project}".', {
                  base: activeBase === 'official' ? t('UI Padrão') : 'UI Violet',
                  project: studio.project_name ?? '',
                })}
              </p>
            </div>
          )}

          {isExternalProject && activeBase !== 'current' && (
            <div className="gf-ts-callout is-warn">
              <p>
                {t(
                  'UI customizada externa detectada. Suas texturas originais ficam protegidas — crie um projeto novo ou colora só as telas faltantes.',
                )}
              </p>
              {studio?.sampled_palette && (
                <button type="button" className="gf-ts-btn" onClick={onSampleCurrent}>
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

          <OptionGrid<ThemeBase>
            label={t('Base da interface')}
            value={activeBase}
            columns={studio?.has_project ? 3 : 2}
            options={
              studio?.has_project
                ? [
                    { value: 'modern', label: t('Moderna') },
                    { value: 'official', label: t('Oficial (arabescos)') },
                    { value: 'current', label: t('Projeto atual') },
                  ]
                : [
                    { value: 'modern', label: t('Moderna') },
                    { value: 'official', label: t('Oficial (arabescos)') },
                  ]
            }
            onSelect={(base) => onUpdateSimple({ base })}
          />

          <p className="gf-ts-base-help">
            {activeBase === 'official'
              ? t('Mantém os enfeites do desenho oficial e muda só as cores.')
              : activeBase === 'current'
                ? t('Recolore a UI que está aberta, sem trocar o desenho dela.')
                : t('Desenha a UI inteira do zero com as suas escolhas. É a base mais completa.')}
          </p>

          {activeBase !== 'modern' && (
            <OptionGrid<ThemeMode>
              label={t('Modo')}
              value={simple.mode}
              columns={2}
              options={[
                { value: 'dark', label: t('Escuro') },
                { value: 'light', label: t('Claro') },
              ]}
              onSelect={(mode) => {
                const surface = mode === 'light' ? '#f5f7fa' : '#181b22'
                onUpdateSimple({ mode, surface: surface.toUpperCase(), trim: '' })
                onPatchModule('window', { color: surface, color2: mode === 'light' ? '#e7edf5' : '#101116' })
              }}
            />
          )}

          {(activeBase === 'official' || activeBase === 'current') && (
            <RangeRow
              label={t('Brilho')}
              value={Math.round((simple.brightness ?? 0) * 100)}
              min={-20}
              max={20}
              unit="%"
              onChange={(v) => onUpdateSimple({ brightness: v / 100 }, 'brightness')}
              onRelease={onEndDrag}
            />
          )}

          <div className="gf-ts-ctrl-group">
            <span className="gf-ts-ctrl-label">{t('Receita')}</span>
            <div className="gf-ts-btn-row">
              <button
                type="button"
                className="gf-ts-btn flex-1"
                onClick={() => jsonInputRef.current?.click()}
                data-testid="studio-import-json"
              >
                {t('Importar JSON')}
              </button>
              <button
                type="button"
                className="gf-ts-btn flex-1"
                onClick={onExportJson}
                data-testid="studio-export-json"
              >
                {t('Exportar JSON')}
              </button>
              <input
                ref={jsonInputRef}
                type="file"
                accept=".json,application/json"
                className="hidden"
                data-testid="studio-import-json-input"
                onChange={onImportJson}
              />
            </div>
          </div>

          {!baseReady && activeBase === 'modern' && (
            <button type="button" className="gf-ts-btn" onClick={onImportBaseFolder}>
              {t('Escolher pasta com UI Violet…')}
            </button>
          )}

          {studio?.has_project && missingCount > 0 && activeBase !== 'current' && !isSameBaseStudioProject && (
            <button
              type="button"
              className="gf-ts-btn"
              disabled={!baseReady || busy}
              onClick={onApplyMissing}
            >
              {t('Colorir só telas faltantes ({count})', { count: missingCount })}
            </button>
          )}

          {isExternalProject && (
            <button
              type="button"
              className="gf-ts-btn gf-ts-btn-danger"
              disabled={!baseReady || busy}
              onClick={onApplyExternalReplace}
            >
              {t('Substituir todas as texturas deste projeto…')}
            </button>
          )}

          {studio?.has_backup && (
            <button type="button" className="gf-ts-btn" disabled={busy} onClick={onRestoreOriginals}>
              {t('Restaurar originais')}
            </button>
          )}
        </>
      )}

      {/* ---- WINDOW ---- */}
      {part.id === 'window' && (
        <>
          {hasControl('window', 'fill') && (activeBase !== 'official' || studioAll) && (
            <OptionGrid
              label={t('Preenchimento')}
              value={w.fill}
              columns={2}
              options={[
                { value: 'flat', label: t('Cor lisa') },
                { value: 'gradient', label: t('Degradê') },
              ]}
              onSelect={(fill) => {
                onPatchModule('window', { fill })
                if (fill === 'gradient') {
                  onUpdateSimple({
                    fill: {
                      stops: [w.color.toUpperCase(), w.color2.toUpperCase()],
                      direction: fillDir,
                    },
                  })
                } else {
                  onUpdateSimple({ fill: null })
                }
              }}
            />
          )}

          {hasControl('window', 'color') && (
            <ColorRow
              label={t('Fundo')}
              value={w.color}
              onChange={(color) => onPatchModule('window', { color }, 'window.color')}
              onRelease={onEndDrag}
            />
          )}

          {hasControl('window', 'color2') && w.fill === 'gradient' && (activeBase !== 'official' || studioAll) && (
            <>
              <ColorRow
                label={t('Fim do degradê')}
                value={w.color2}
                onChange={(color2) => onPatchModule('window', { color2 }, 'window.color2')}
                onRelease={onEndDrag}
              />

              {scope === 'all' && legacyEngineWindowControls && (
                <>
                  <div className="gf-ts-ctrl-group">
                    <div className="gf-ts-ctrl-range-head">
                      <span className="gf-ts-ctrl-label">{t('Cores do degradê')}</span>
                      <div className="flex gap-1">
                        {fillStops.length > 2 && (
                          <button
                            type="button"
                            className="gf-ts-mini-btn"
                            onClick={() => updateGradientStops(fillStops.slice(0, -1))}
                          >
                            −
                          </button>
                        )}
                        {fillStops.length < 5 && (
                          <button
                            type="button"
                            className="gf-ts-mini-btn"
                            onClick={() => updateGradientStops([...fillStops, w.color2.toUpperCase()])}
                          >
                            +
                          </button>
                        )}
                      </div>
                    </div>
                    <div className="gf-ts-stops-row">
                      {fillStops.map((stopHex, index) => (
                        <input
                          key={index}
                          type="color"
                          value={stopHex.toLowerCase()}
                          aria-label={t('Cor {n} do degradê', { n: index + 1 })}
                          onChange={(e) => {
                            const nextStops = fillStops.map((old, i) => (i === index ? e.target.value.toUpperCase() : old))
                            updateGradientStops(nextStops, `fill.stop.${index}`)
                          }}
                          onBlur={onEndDrag}
                        />
                      ))}
                    </div>
                  </div>

                  <OptionGrid<ThemeFillDirection>
                    label={t('Direção do degradê')}
                    value={fillDir}
                    columns={3}
                    options={[
                      { value: 'diagonal', label: t('Diagonal') },
                      { value: 'horizontal', label: t('Horizontal') },
                      { value: 'vertical', label: t('Vertical') },
                    ]}
                    onSelect={(direction) => onUpdateSimple({ fill: { stops: fillStops, direction } })}
                  />
                </>
              )}
            </>
          )}

          {hasControl('window', 'panel') && (
            <ColorRow
              label={t('Painéis de dentro')}
              value={w.panel}
              onChange={(panel) => onPatchModule('window', { panel }, 'window.panel')}
              onRelease={onEndDrag}
            />
          )}

          {hasControl('window', 'border') && (
            <>
              <ColorRow
                label={t('Contorno')}
                value={w.border}
                onChange={(border) => {
                  onPatchModule('window', { border }, 'window.border')
                  if (scope === 'all') onUpdateSimple({ outline: border.toUpperCase() }, 'window.border')
                }}
                onRelease={onEndDrag}
              />
              {legacyEngineWindowControls && scope === 'all' && (
                <CheckRow
                  label={t('Borda personalizada')}
                  checked={Boolean(simple.trim)}
                  onChange={(checked) => onUpdateSimple({ trim: checked ? w.border.toUpperCase() : '' })}
                />
              )}
            </>
          )}

          {hasControl('window', 'borderWidth') && (
            <RangeRow
              label={t('Grossura do contorno')}
              value={w.borderWidth}
              min={1}
              max={4}
              unit=" px"
              onChange={(borderWidth) => onPatchModule('window', { borderWidth }, 'window.borderWidth')}
              onRelease={onEndDrag}
            />
          )}
        </>
      )}

      {/* ---- TITLE ---- */}
      {part.id === 'title' && (
        <>
          <OptionGrid<TitleStyle>
            label={t('Formato')}
            value={ti.style}
            columns={3}
            options={[
              {
                value: 'band',
                label: t('Faixa'),
                previewStyle: { width: 58, height: 26, background: 'linear-gradient(var(--color-icon) 0 9px, var(--color-border-strong) 9px)' },
              },
              {
                value: 'plate',
                label: t('Placa'),
                previewStyle: { width: 58, height: 26, background: 'linear-gradient(var(--color-icon), var(--color-icon)) center top / 30px 9px no-repeat, var(--color-border-strong)' },
              },
              {
                value: 'line',
                label: t('Só a linha'),
                previewStyle: { width: 58, height: 26, background: 'linear-gradient(var(--color-border-strong) 0 8px, var(--color-icon) 8px 10px, var(--color-border-strong) 10px)' },
              },
            ]}
            onSelect={(style) => onPatchModule('title', { style })}
          />
          <ColorRow label={t('Cor de cima')} value={ti.top} onChange={(top) => onPatchModule('title', { top }, 'title.top')} onRelease={onEndDrag} />
          <ColorRow label={t('Cor de baixo')} value={ti.bottom} onChange={(bottom) => onPatchModule('title', { bottom }, 'title.bottom')} onRelease={onEndDrag} />
          <CheckRow label={t('Filete embaixo do topo')} checked={ti.line} onChange={(line) => onPatchModule('title', { line })} />
          {ti.line && (
            <ColorRow
              label={t('Cor do filete')}
              value={ti.lineColor}
              onChange={(lineColor) => onPatchModule('title', { lineColor }, 'title.lineColor')}
              onRelease={onEndDrag}
            />
          )}
        </>
      )}

      {/* ---- CORNERS ---- */}
      {part.id === 'corners' && (
        <>
          <OptionGrid<CornerShape>
            label={t('Corte')}
            value={co.shape}
            columns={3}
            options={(
              [
                ['square', t('Reto')],
                ['chamfer', t('Chanfro')],
                ['notch', t('Entalhe')],
                ['cut', t('Corte')],
                ['step', t('Degrau')],
                ['round', t('Redondo')],
              ] as [CornerShape, string][]
            ).map(([val, label]) => ({
              value: val,
              label,
              previewStyle: { width: 46, height: 28, background: 'var(--color-icon)', clipPath: cornerClipPath(val, 9, 'all') },
            }))}
            onSelect={(shape) => onPatchModule('corners', { shape })}
          />
          {co.shape !== 'square' && (
            <>
              <RangeRow
                label={t('Tamanho')}
                value={co.size}
                min={4}
                max={22}
                unit=" px"
                onChange={(size) => onPatchModule('corners', { size }, 'corners.size')}
                onRelease={onEndDrag}
              />
              <OptionGrid<CornerWhere>
                label={t('Quais cantos')}
                value={co.where}
                columns={4}
                options={(
                  [
                    ['all', t('Todos')],
                    ['top', t('Cima')],
                    ['bottom', t('Baixo')],
                    ['diagonal', t('Diagonal')],
                  ] as [CornerWhere, string][]
                ).map(([val, label]) => ({
                  value: val,
                  label,
                  previewStyle: { width: 40, height: 26, background: 'var(--color-icon)', clipPath: cornerClipPath(co.shape, 8, val) },
                }))}
                onSelect={(where) => onPatchModule('corners', { where })}
              />
            </>
          )}
          <OptionGrid<CornerOrnament>
            label={t('Enfeite')}
            value={co.ornament}
            columns={3}
            options={[
              { value: 'none', label: t('Nenhum') },
              { value: 'bracket', label: t('Cantoneira') },
              { value: 'rivet', label: t('Rebite') },
              { value: 'crystal', label: t('Cristal') },
              { value: 'leaf', label: t('Folha') },
            ]}
            onSelect={(ornament) => onPatchModule('corners', { ornament })}
          />
          {co.ornament !== 'none' && (
            <ColorRow
              label={t('Cor do enfeite')}
              value={co.ornamentColor}
              onChange={(ornamentColor) => onPatchModule('corners', { ornamentColor }, 'corners.ornamentColor')}
              onRelease={onEndDrag}
            />
          )}
        </>
      )}

      {/* ---- PATTERN ---- */}
      {part.id === 'pattern' && (
        <>
          {activeBase === 'official' && !studioAll ? (
            <p className="gf-ts-note">
              {t('A base Oficial não usa trama no fundo. Troque para Moderna ou Projeto atual em Base.')}
            </p>
          ) : (
            <>
              {hasControl('pattern', 'kind') && (
                <OptionGrid<PatternKindV2>
                  label={t('Desenho')}
                  value={pa.kind}
                  columns={3}
                  options={supportedPatternOptions}
                  onSelect={(kind) => onPatchModule('pattern', { kind })}
                />
              )}
              {pa.kind !== 'none' && (
                <>
                  {hasControl('pattern', 'strength') && (
                    <RangeRow
                      label={t('Intensidade')}
                      value={pa.strength}
                      min={fullPatternSupport ? 4 : 10}
                      max={100}
                      unit="%"
                      onChange={(strength) => onPatchModule('pattern', { strength }, 'pattern.strength')}
                      onRelease={onEndDrag}
                    />
                  )}
                  {hasControl('pattern', 'size') && (
                    <RangeRow
                      label={t('Tamanho')}
                      value={pa.size}
                      min={8}
                      max={36}
                      unit=" px"
                      onChange={(size) => onPatchModule('pattern', { size }, 'pattern.size')}
                      onRelease={onEndDrag}
                    />
                  )}
                  {hasControl('pattern', 'color') && (
                    <ColorRow
                      label={t('Cor da trama')}
                      value={pa.color}
                      onChange={(color) => onPatchModule('pattern', { color }, 'pattern.color')}
                      onRelease={onEndDrag}
                    />
                  )}
                  {hasControl('pattern', 'onTitle') && (
                    <CheckRow
                      label={t('Usar também no topo')}
                      checked={pa.onTitle}
                      onChange={(onTitle) => onPatchModule('pattern', { onTitle })}
                    />
                  )}
                </>
              )}
            </>
          )}
        </>
      )}

      {/* ---- BUTTONS ---- */}
      {part.id === 'buttons' && (
        <>
          {hasControl('buttons', 'shape') && (
            <OptionGrid<ButtonShape>
              label={t('Formato')}
              value={bt.shape}
              columns={3}
              options={(
                [
                  ['square', t('Reto')],
                  ['pill', t('Cápsula')],
                  ['chamfer', t('Chanfro')],
                  ['notch', t('Entalhe')],
                  ['point', t('Ponta')],
                ] as [ButtonShape, string][]
              ).map(([val, label]) => ({
                value: val,
                label,
                previewStyle: { width: 58, height: 22, background: 'var(--color-icon)', clipPath: BUTTON_CLIPS[val] },
              }))}
              onSelect={(shape) => onPatchModule('buttons', { shape })}
            />
          )}
          {hasControl('buttons', 'fill') && (
            <OptionGrid<ButtonFill>
              label={t('Preenchimento')}
              value={bt.fill}
              columns={3}
              options={[
                { value: 'gradient', label: t('Degradê') },
                { value: 'flat', label: t('Liso') },
                { value: 'outline', label: t('Contorno') },
              ]}
              onSelect={(fill) => onPatchModule('buttons', { fill })}
            />
          )}
          {hasControl('buttons', 'color') && (
            <ColorRow
              label={t('Cor')}
              value={bt.color}
              onChange={(color) => onPatchModule('buttons', { color }, 'buttons.color')}
              onRelease={onEndDrag}
            />
          )}
        </>
      )}

      {/* ---- TOP BUTTONS ---- */}
      {part.id === 'topButtons' && (
        <>
          <OptionGrid<TopButtonShape>
            label={t('Formato')}
            value={tb.shape}
            columns={3}
            options={[
              { value: 'square', label: t('Quadrado'), previewStyle: shapePreview(SHAPE_CLIPS.square) },
              { value: 'round', label: t('Redondo'), previewStyle: shapePreview(SHAPE_CLIPS.round) },
              { value: 'diamond', label: t('Losango'), previewStyle: shapePreview(SHAPE_CLIPS.diamond) },
              { value: 'crystal', label: t('Cristal'), previewStyle: shapePreview(SHAPE_CLIPS.crystal) },
              { value: 'symbol', label: t('Só o símbolo') },
            ]}
            onSelect={(shape) => onPatchModule('topButtons', { shape })}
          />
          <ColorRow
            label={t('Cor')}
            value={tb.color}
            onChange={(color) => onPatchModule('topButtons', { color }, 'topButtons.color')}
            onRelease={onEndDrag}
          />
          <CheckRow
            label={t('Fechar em vermelho')}
            checked={tb.redClose}
            onChange={(redClose) => onPatchModule('topButtons', { redClose })}
          />
        </>
      )}

      {/* ---- SLOTS ---- */}
      {part.id === 'slots' && (
        <>
          <OptionGrid<SlotShape>
            label={t('Formato')}
            value={sl.shape}
            columns={3}
            options={[
              { value: 'square', label: t('Reto'), previewStyle: { width: 30, height: 30, background: 'var(--color-icon)' } },
              { value: 'soft', label: t('Suave'), previewStyle: { width: 30, height: 30, background: 'var(--color-icon)', borderRadius: 7 } },
              { value: 'circle', label: t('Círculo'), previewStyle: { width: 30, height: 30, background: 'var(--color-icon)', borderRadius: '50%' } },
            ]}
            onSelect={(shape) => onPatchModule('slots', { shape })}
          />
          <ColorRow label={t('Fundo')} value={sl.color} onChange={(color) => onPatchModule('slots', { color }, 'slots.color')} onRelease={onEndDrag} />
          <ColorRow label={t('Contorno')} value={sl.border} onChange={(border) => onPatchModule('slots', { border }, 'slots.border')} onRelease={onEndDrag} />
        </>
      )}

      {part.id === 'images' && (
        <ImagesPanel
          images={recipe.images}
          windowId={imageWindow}
          onSelectWindow={onSelectImageWindow}
          onChange={onChangeImages}
          range={(props) => <RangeRow {...props} onRelease={onEndDrag} />}
        />
      )}

      {/* ---- CHARACTER ---- */}
      {part.id === 'character' && (
        <>
          <OptionGrid<string>
            label={t('Imagem')}
            value={recipe.character.image ?? 'none'}
            columns={3}
            options={[
              {
                value: 'none',
                label: t('Nenhuma'),
                previewStyle: {
                  width: 62,
                  height: 46,
                  background: 'repeating-linear-gradient(45deg, var(--color-border-strong) 0 4px, var(--color-panel) 4px 8px)',
                },
              },
              {
                value: 'bandeira',
                label: t('Bandeira'),
                previewStyle: { width: 62, height: 46, background: `url(${CHARACTER_IMAGE_ASSETS.bandeira}) center / cover` },
              },
              {
                value: 'velas',
                label: t('Velas'),
                previewStyle: { width: 62, height: 46, background: `url(${CHARACTER_IMAGE_ASSETS.velas}) center / cover` },
              },
              {
                value: 'cena',
                label: t('Floresta'),
                previewStyle: { width: 62, height: 46, background: `url(${CHARACTER_IMAGE_ASSETS.cena}) center / cover` },
              },
              ...(uploadImageUrl
                ? [
                    {
                      value: 'upload',
                      label: t('Minha'),
                      previewStyle: { width: 62, height: 46, background: `url(${uploadImageUrl}) center / cover` },
                    },
                  ]
                : []),
            ]}
            onSelect={(val) => onPatchModule('character', { image: val === 'none' ? null : val })}
          />
          <label className="gf-ts-btn gf-ts-file-btn">
            {t('Usar uma imagem minha…')}
            <input type="file" accept="image/*" aria-label={t('Usar uma imagem minha…')} onChange={handleCharFile} />
          </label>
          <OptionGrid<CharacterLayout>
            label={t('Modelo da tela')}
            value={recipe.character.layout}
            columns={3}
            options={[
              {
                value: 'columns',
                label: t('Colunas'),
                previewStyle: { width: 58, height: 32, background: 'linear-gradient(90deg, var(--color-icon) 0 13px, var(--color-border-strong) 13px 45px, var(--color-icon) 45px)' },
              },
              {
                value: 'side',
                label: t('Lateral'),
                previewStyle: { width: 58, height: 32, background: 'linear-gradient(90deg, var(--color-icon) 0 12px, var(--color-panel) 12px 14px, var(--color-icon) 14px 26px, var(--color-border-strong) 26px)' },
              },
              {
                value: 'full',
                label: t('Cena cheia'),
                previewStyle: { width: 58, height: 32, background: 'linear-gradient(90deg, var(--color-muted) 0 13px, var(--color-border-strong) 13px 45px, var(--color-muted) 45px)' },
              },
            ]}
            onSelect={(layout) => onPatchModule('character', { layout })}
          />
          {recipe.character.image && (
            <>
              <RangeRow
                label={t('Opacidade')}
                value={recipe.character.opacity}
                min={10}
                max={100}
                unit="%"
                onChange={(opacity) => onPatchModule('character', { opacity }, 'character.opacity')}
                onRelease={onEndDrag}
              />
              <RangeRow
                label={t('Escurecer as bordas')}
                value={recipe.character.veil}
                min={0}
                max={100}
                unit="%"
                onChange={(veil) => onPatchModule('character', { veil }, 'character.veil')}
                onRelease={onEndDrag}
              />
            </>
          )}
        </>
      )}

      {/* ---- HUD ---- */}
      {part.id === 'hud' && (
        <>
          {activeBase === 'modern' && hasControl('hud', 'place') && (
            <>
              <OptionGrid<HudPlace>
                label={t('Sua placa (nome, HP e MP)')}
                value={recipe.hud.place}
                columns={2}
                options={[
                  { value: 'top', label: t('Em cima') },
                  { value: 'bottom', label: t('Embaixo') },
                ]}
                onSelect={(place) => onPatchModule('hud', { place })}
              />
              <p className="gf-ts-base-help">
                {recipe.hud.place === 'bottom'
                  ? t('Fica acima da barra de skills, no lugar certo em cada resolução. A foto continua no canto: o jogo não deixa mover.')
                  : t('Fica ao lado da foto, no canto da tela.')}
              </p>
              <HudModelGrid
                label={t('Modelo da placa')}
                items={hudModels[recipe.hud.place]}
                value={recipe.hud.place === 'bottom' ? recipe.hud.bottomModel : recipe.hud.topModel}
                wide={recipe.hud.place === 'bottom'}
                onSelect={(id) => onPatchModule('hud', recipe.hud.place === 'bottom' ? { bottomModel: id } : { topModel: id })}
              />
              <HudModelGrid
                label={t('Modelo do alvo')}
                items={hudModels.target}
                value={recipe.hud.targetModel}
                onSelect={(targetModel) => onPatchModule('hud', { targetModel })}
              />
            </>
          )}
          {hasControl('hud', 'photo') && (
            <OptionGrid<HudPhotoShape>
              label={t('Moldura da sua foto')}
              value={recipe.hud.photo}
              columns={4}
              options={photoOptions}
              onSelect={(photo) => onPatchModule('hud', { photo })}
            />
          )}
          {hasControl('hud', 'plate') && (
            <OptionGrid<HudPlateShape>
              label={t('Sua placa')}
              value={recipe.hud.plate}
              columns={3}
              options={plateOptions}
              onSelect={(plate) => onPatchModule('hud', { plate })}
            />
          )}
          {hasControl('hud', 'targetPhoto') && (
            <OptionGrid<HudPhotoShape>
              label={t('Moldura do alvo')}
              value={recipe.hud.targetPhoto}
              columns={4}
              options={photoOptions}
              onSelect={(targetPhoto) => onPatchModule('hud', { targetPhoto })}
            />
          )}
          {hasControl('hud', 'targetPlate') && (
            <OptionGrid<HudPlateShape>
              label={t('Placa do alvo')}
              value={recipe.hud.targetPlate}
              columns={3}
              options={plateOptions}
              onSelect={(targetPlate) => onPatchModule('hud', { targetPlate })}
            />
          )}
          {hasControl('hud', 'charges') && (
            <OptionGrid<HudChargeShape>
              label={t('Cargas')}
              value={recipe.hud.charges}
              columns={3}
              options={[
                { value: 'diamond', label: t('Losango'), previewStyle: shapePreview(SHAPE_CLIPS.diamond) },
                { value: 'round', label: t('Bolinha'), previewStyle: shapePreview(SHAPE_CLIPS.round) },
                { value: 'square', label: t('Quadrado'), previewStyle: shapePreview(SHAPE_CLIPS.square) },
                { value: 'star', label: t('Estrela'), previewStyle: shapePreview(SHAPE_CLIPS.star) },
                { value: 'heart', label: t('Coração'), previewStyle: shapePreview(SHAPE_CLIPS.heart) },
                { value: 'crystal', label: t('Cristal'), previewStyle: shapePreview(SHAPE_CLIPS.crystal) },
              ]}
              onSelect={(charges) => onPatchModule('hud', { charges })}
            />
          )}
          {!studioAll && activeBase !== 'modern' && (
            <OptionGrid<ThemeHpMode>
              label={t('Barras HP / MP')}
              value={simple.hp_mode}
              columns={3}
              options={[
                { value: 'default', label: t('Padrão') },
                { value: 'harmonize', label: t('Harmonizar') },
                { value: 'custom', label: t('Escolher') },
              ]}
              onSelect={(hp_mode) => onUpdateSimple({ hp_mode })}
            />
          )}
          {hasControl('hud', 'hp') && (studioAll || activeBase === 'modern' || simple.hp_mode === 'custom') && (
            <ColorRow
              label={t('HP')}
              value={recipe.hud.hp}
              onChange={(hp) => onPatchModule('hud', { hp }, 'hud.hp')}
              onRelease={onEndDrag}
            />
          )}
          {hasControl('hud', 'mp') && (studioAll || activeBase === 'modern' || simple.hp_mode === 'custom') && (
            <ColorRow
              label={t('MP')}
              value={recipe.hud.mp}
              onChange={(mp) => onPatchModule('hud', { mp }, 'hud.mp')}
              onRelease={onEndDrag}
            />
          )}
          {hasControl('hud', 'exp') && (
            <ColorRow
              label={t('Experiência')}
              value={recipe.hud.exp}
              onChange={(exp) => onPatchModule('hud', { exp }, 'hud.exp')}
              onRelease={onEndDrag}
            />
          )}
        </>
      )}

      {/* ---- ICONS ---- */}
      {part.id === 'icons' && (
        <>
          <OptionGrid<IconColorMode>
            label={t('Cores dos ícones')}
            value={recipe.icons.mode}
            columns={2}
            options={[
              { value: 'multi', label: t('Uma para cada') },
              { value: 'single', label: t('Uma só') },
            ]}
            onSelect={(mode) => onPatchModule('icons', { mode })}
          />
          {recipe.icons.mode === 'single' && (
            <ColorRow
              label={t('Cor')}
              value={recipe.icons.color}
              onChange={(color) => onPatchModule('icons', { color }, 'icons.color')}
              onRelease={onEndDrag}
            />
          )}
          <OptionGrid<MedalShape>
            label={t('Medalhas dos sprites')}
            value={recipe.icons.medal}
            columns={4}
            options={[
              { value: 'crystal', label: t('Cristal'), previewStyle: shapePreview(SHAPE_CLIPS.crystal) },
              { value: 'round', label: t('Redonda'), previewStyle: shapePreview(SHAPE_CLIPS.round) },
              { value: 'helm', label: t('Timão'), previewStyle: shapePreview(SHAPE_CLIPS.helm) },
              { value: 'diamond', label: t('Losango'), previewStyle: shapePreview(SHAPE_CLIPS.diamond) },
              { value: 'shield', label: t('Escudo'), previewStyle: shapePreview(SHAPE_CLIPS.shield) },
              { value: 'heart', label: t('Coração'), previewStyle: shapePreview(SHAPE_CLIPS.heart) },
              { value: 'square', label: t('Quadrada'), previewStyle: shapePreview(SHAPE_CLIPS.square) },
            ]}
            onSelect={(medal) => onPatchModule('icons', { medal })}
          />
        </>
      )}

      {/* ---- TEXT ---- */}
      {part.id === 'text' && (
        <>
          {hasControl('text', 'xml_font_sync') && (
            <CheckRow
              label={t('Ajustar contraste dos textos nos XMLs')}
              checked={simple.xml_font_sync}
              onChange={(xml_font_sync) => onUpdateSimple({ xml_font_sync })}
            />
          )}
          {hasControl('text', 'color') && (
            <ColorRow
              label={t('Textos')}
              value={recipe.text.color}
              onChange={(color) => onPatchModule('text', { color }, 'text.color')}
              onRelease={onEndDrag}
            />
          )}
          {hasControl('text', 'titleColor') && (
            <ColorRow
              label={t('Títulos')}
              value={recipe.text.titleColor}
              onChange={(titleColor) => onPatchModule('text', { titleColor }, 'text.titleColor')}
              onRelease={onEndDrag}
            />
          )}
          {hasControl('text', 'color') && (
            <p className={`gf-ts-note ${worstContrast >= 4.5 ? 'is-ok' : 'is-warn'}`}>
              {worstContrast >= 4.5
                ? t('Dá para ler bem em todas as janelas.')
                : textContrast < titleContrast
                  ? t('Os textos somem no fundo. Use uma cor mais clara ou mais escura.')
                  : t('Os títulos somem no topo. Use uma cor mais clara ou mais escura.')}
            </p>
          )}
          {hasControl('text', 'sign') && (
            <label className="gf-ts-field-col">
              <span>{t('Letreiro')}</span>
              <input
                type="text"
                className="gf-ts-text-input"
                maxLength={22}
                value={recipe.text.sign}
                onChange={(e) => onPatchModule('text', { sign: e.target.value }, 'text.sign')}
                onBlur={onEndDrag}
              />
            </label>
          )}
        </>
      )}
    </aside>
  )
}
