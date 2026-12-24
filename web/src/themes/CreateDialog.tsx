// Subdiálogo "Criar UI": revisão rápida, nome do projeto, criar novo projeto ou aplicar no projeto aberto.
import { useEffect, useRef, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { useT } from '../i18n'
import type { RecipeV2 } from './recipe'
import { contrastRatio } from './shapes'
import type { ThemeProgressEvent } from './themeApi'

interface CreateDialogProps {
  open: boolean
  projectName: string
  recipe: RecipeV2
  baseReady: boolean
  busy: boolean
  progress: ThemeProgressEvent | null
  hasProject: boolean
  isSameBaseStudioProject: boolean
  isCurrentBase: boolean
  isExternalProject: boolean
  missingCount: number
  showSignCheck: boolean
  onChangeName: (value: string) => void
  onClose: () => void
  onCreateProject: () => void
  onApplyProject: () => void
  onApplyMissing: () => void
}

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

export function CreateDialog({
  open,
  projectName,
  recipe,
  baseReady,
  busy,
  progress,
  hasProject,
  isSameBaseStudioProject,
  isCurrentBase,
  isExternalProject,
  missingCount,
  showSignCheck,
  onChangeName,
  onClose,
  onCreateProject,
  onApplyProject,
  onApplyMissing,
}: CreateDialogProps) {
  const t = useT()
  const panelRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (open) {
      inputRef.current?.focus()
      inputRef.current?.select()
    }
  }, [open])

  if (!open) return null

  const contrast = contrastRatio(recipe.text.color, recipe.window.panel)
  const contrastOk = contrast >= 4.5
  const overrideCount = Object.keys(recipe.windows).length
  const pct = progress && progress.total > 0 ? Math.min(100, Math.round((progress.done / progress.total) * 100)) : 0
  const canApplyDirect = hasProject && (isSameBaseStudioProject || isCurrentBase)

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    event.stopPropagation()
    if (event.key === 'Escape' && !busy) {
      event.preventDefault()
      onClose()
      return
    }
    if (event.key !== 'Tab') return
    const container = panelRef.current
    if (!container) return
    const items = Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR))
    if (!items.length) return
    const first = items[0]
    const last = items[items.length - 1]
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
  }

  return (
    <div className="gf-ts-modal-backdrop" onKeyDown={handleKeyDown}>
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="gf-ts-create-title"
        className="gf-ts-modal-box"
        data-testid="studio-create-dialog"
      >
        <h2 id="gf-ts-create-title" className="gf-ts-modal-title">
          {t('Criar UI')}
        </h2>

        <label className="gf-ts-field-col">
          <span>{t('Nome do projeto')}</span>
          <input
            ref={inputRef}
            type="text"
            className="gf-ts-text-input"
            value={projectName}
            disabled={busy}
            onChange={(e) => onChangeName(e.target.value)}
            data-testid="studio-project-name-input"
          />
        </label>

        <div className="gf-ts-check-list">
          <div className="gf-ts-check-row">
            <strong className={contrastOk ? 'is-ok' : 'is-warn'}>
              {contrastOk ? t('Certo') : t('Atenção')}
            </strong>
            <span>
              {contrastOk
                ? t('Os textos têm bom contraste com o fundo.')
                : t('Os textos estão difíceis de ler no fundo.')}
            </span>
          </div>

          <div className="gf-ts-check-row">
            <strong className="is-ok">{t('Certo')}</strong>
            <span>
              {overrideCount > 0
                ? t('327 janelas recebem este estilo, {count} com ajuste próprio.', { count: overrideCount })
                : t('327 janelas recebem este estilo.')}
            </span>
          </div>

          {showSignCheck && (
            <div className="gf-ts-check-row">
              <strong className={recipe.text.sign ? 'is-ok' : 'is-warn'}>
                {recipe.text.sign ? t('Certo') : t('Atenção')}
              </strong>
              <span>
                {recipe.text.sign
                  ? t('O letreiro do login vai mostrar "{name}".', { name: recipe.text.sign })
                  : t('Sem letreiro: o login fica com o logo do jogo.')}
              </span>
            </div>
          )}

          {!baseReady && (
            <div className="gf-ts-check-row">
              <strong className="is-warn">{t('Atenção')}</strong>
              <span>{t('A base selecionada ainda não está pronta. Configure na parte Base.')}</span>
            </div>
          )}

          {isExternalProject && !isCurrentBase && (
            <div className="gf-ts-check-row">
              <strong className="is-warn">{t('Atenção')}</strong>
              <span>{t('UI externa aberta: criar projeto novo mantém a original intacta.')}</span>
            </div>
          )}
        </div>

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

        <div className="gf-ts-modal-actions">
          <button type="button" className="gf-ts-btn" disabled={busy} onClick={onClose}>
            {t('Continuar editando')}
          </button>

          {canApplyDirect && (
            <button
              type="button"
              className="gf-ts-btn"
              disabled={!baseReady || busy}
              onClick={onApplyProject}
              data-testid="theme-studio-apply"
            >
              {busy ? t('Aplicando tema…') : t('Atualizar este projeto')}
            </button>
          )}

          {!canApplyDirect && hasProject && missingCount > 0 && (
            <button
              type="button"
              className="gf-ts-btn"
              disabled={!baseReady || busy}
              onClick={onApplyMissing}
              data-testid="theme-studio-apply-missing"
            >
              {t('Colorir só faltantes ({count})', { count: missingCount })}
            </button>
          )}

          <button
            type="button"
            className="gf-ts-btn gf-ts-btn-primary"
            disabled={!baseReady || busy || !projectName.trim()}
            onClick={onCreateProject}
            data-testid="theme-studio-create"
          >
            {busy ? t('Criando projeto…') : t('Criar projeto')}
          </button>
        </div>
      </div>
    </div>
  )
}
