// Editor flutuante da capa automática ("Cover studio"): cena 5:3 à esquerda com arraste por
// ponteiro e ajuste fino pelas setas (1 px; Shift+setas 10 px), lista de elementos com caixas
// marcadas à direita, foco preso e Esc para fechar sem alterar a capa.
import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useT } from '../i18n'
import { Icon } from '../ui/Icon'
import type { CoverStudioElement, CoverStudioScene } from './catalogApi'

export interface CoverStudioProps {
  scene: CoverStudioScene
  initialElements: CoverStudioElement[]
  onApply: (elements: CoverStudioElement[]) => void | Promise<void>
  onClose: () => void
}

interface DragState {
  id: string
  pointerId: number
  startX: number
  startY: number
  origX: number
  origY: number
}

const FOCUSABLE = 'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])'

function cloneElements(elements: CoverStudioElement[]): CoverStudioElement[] {
  return elements.map((item) => ({ ...item }))
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value))
}

function elementLabel(t: (key: string) => string, item: CoverStudioElement): string {
  switch (item.id) {
    case 'BasicChar':
      return t('Personagem')
    case 'Target':
      return t('Alvo')
    case 'SelectCharacterWnd':
      return t('Seleção de personagem')
    case 'SelfEquipment':
      return t('Equipamentos')
    case 'OptimizeRecommendedEvents':
      return t('Eventos recomendados')
    case 'ElfLotteryList':
      return t('Alquimia')
    case 'ItemMallHot':
      return t('Loja de itens')
    case 'Inventory':
      return t('Mochila')
    case 'ElfInventory':
      return t('Mochila do Sprite')
    case 'Menu':
      return t('Barra de atalhos')
    case 'logo':
      return t('Letreiro')
    default:
      return item.label
  }
}

export default function CoverStudio({ scene, initialElements, onApply, onClose }: CoverStudioProps) {
  const t = useT()
  const [sceneW, sceneH] = scene.size
  const [items, setItems] = useState<CoverStudioElement[]>(() => cloneElements(initialElements))
  const [selectedId, setSelectedId] = useState<string | null>(
    () => initialElements.find((item) => item.visible)?.id ?? initialElements[0]?.id ?? null,
  )
  const [applying, setApplying] = useState(false)
  const dialogRef = useRef<HTMLDivElement>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<DragState | null>(null)

  // Ordem estável na lista da direita (a mesma da cena original), independente da ordem Z.
  const listOrder = useMemo(() => scene.elements.map((item) => item.id), [scene.elements])
  const byId = useMemo(() => new Map(items.map((item) => [item.id, item])), [items])
  const orderedList = useMemo(() => {
    const seen = new Set<string>()
    const result: CoverStudioElement[] = []
    for (const id of listOrder) {
      const found = byId.get(id)
      if (found) {
        result.push(found)
        seen.add(id)
      }
    }
    for (const item of items) {
      if (!seen.has(item.id)) result.push(item)
    }
    return result
  }, [items, listOrder, byId])

  const bringToFront = (id: string) => {
    setSelectedId(id)
    setItems((current) => {
      const idx = current.findIndex((item) => item.id === id)
      if (idx < 0 || idx === current.length - 1) return current
      const next = [...current]
      const [picked] = next.splice(idx, 1)
      next.push(picked)
      return next
    })
  }

  const toggleVisible = (id: string, visible: boolean) => {
    setItems((current) => current.map((item) => (item.id === id ? { ...item, visible } : item)))
    if (visible) setSelectedId(id)
  }

  const nudgeSelected = (dx: number, dy: number) => {
    if (!selectedId) return
    setItems((current) =>
      current.map((item) => {
        if (item.id !== selectedId || !item.visible) return item
        return {
          ...item,
          x: clamp(item.x + dx, 0, Math.max(0, sceneW - item.w)),
          y: clamp(item.y + dy, 0, Math.max(0, sceneH - item.h)),
        }
      }),
    )
  }

  // Foco entra no diálogo ao abrir e volta ao elemento anterior ao fechar.
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    dialogRef.current?.focus({ preventScroll: true })
    return () => {
      if (previous?.isConnected) previous.focus({ preventScroll: true })
    }
  }, [])

  // Esc fecha só o Cover studio; Tab fica preso dentro do diálogo; setas movem o elemento selecionado.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        event.stopPropagation()
        onClose()
        return
      }
      if (event.key === 'Tab' && dialogRef.current) {
        const focusables = [...dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
          (node) => node.tabIndex >= 0 && !node.hasAttribute('disabled'),
        )
        if (!focusables.length) return
        const first = focusables[0]
        const last = focusables[focusables.length - 1]
        const active = document.activeElement as HTMLElement | null
        if (event.shiftKey) {
          if (!active || active === first || !dialogRef.current.contains(active)) {
            event.preventDefault()
            last.focus()
          }
        } else if (!active || active === last || !dialogRef.current.contains(active)) {
          event.preventDefault()
          first.focus()
        }
        return
      }
      if (
        event.key === 'ArrowLeft' ||
        event.key === 'ArrowRight' ||
        event.key === 'ArrowUp' ||
        event.key === 'ArrowDown'
      ) {
        if (!selectedId) return
        const step = event.shiftKey ? 10 : 1
        const dx = event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0
        const dy = event.key === 'ArrowUp' ? -step : event.key === 'ArrowDown' ? step : 0
        event.preventDefault()
        event.stopPropagation()
        nudgeSelected(dx, dy)
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onClose, selectedId, sceneW, sceneH])

  const handlePointerDown = (event: React.PointerEvent<HTMLDivElement>, item: CoverStudioElement) => {
    if (event.button !== 0 && event.pointerType === 'mouse') return
    event.preventDefault()
    event.stopPropagation()
    bringToFront(item.id)
    dragRef.current = {
      id: item.id,
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      origX: item.x,
      origY: item.y,
    }
    try {
      event.currentTarget.setPointerCapture?.(event.pointerId)
    } catch {
      // Alguns ambientes de teste (jsdom) não suportam pointer capture.
    }
  }

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>, item: CoverStudioElement) => {
    const drag = dragRef.current
    if (!drag || drag.id !== item.id || drag.pointerId !== event.pointerId) return
    const rect = stageRef.current?.getBoundingClientRect()
    if (!rect || rect.width <= 0 || rect.height <= 0) return
    const dx = ((event.clientX - drag.startX) / rect.width) * sceneW
    const dy = ((event.clientY - drag.startY) / rect.height) * sceneH
    const nextX = clamp(Math.round(drag.origX + dx), 0, Math.max(0, sceneW - item.w))
    const nextY = clamp(Math.round(drag.origY + dy), 0, Math.max(0, sceneH - item.h))
    setItems((current) => current.map((el) => (el.id === item.id ? { ...el, x: nextX, y: nextY } : el)))
  }

  const handlePointerUp = (event: React.PointerEvent<HTMLDivElement>, item: CoverStudioElement) => {
    const drag = dragRef.current
    if (!drag || drag.id !== item.id || drag.pointerId !== event.pointerId) return
    dragRef.current = null
    try {
      event.currentTarget.releasePointerCapture?.(event.pointerId)
    } catch {
      // Ignora em ambientes sem pointer capture.
    }
  }

  const resetDefaults = () => {
    const defaults = cloneElements(scene.elements)
    setItems(defaults)
    setSelectedId(defaults.find((item) => item.visible)?.id ?? defaults[0]?.id ?? null)
  }

  const apply = async () => {
    if (applying) return
    setApplying(true)
    try {
      await onApply(cloneElements(items))
    } finally {
      setApplying(false)
    }
  }

  return createPortal(
    <div
      className="gf-studio-overlay"
      data-testid="cover-studio-overlay"
      onMouseDown={(event) => {
        event.stopPropagation()
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="gf-studio-title"
        className="gf-studio-dialog"
        data-testid="cover-studio-dialog"
      >
        <header className="gf-studio-header">
          <div className="gf-studio-title-wrap">
            <Icon name="layout" size={16} className="text-accent-text" />
            <h2 id="gf-studio-title">{t('Editar capa')}</h2>
          </div>
          <span className="gf-studio-hint">
            {t('Arraste as janelas para reorganizar. Setas movem 1 px (Shift + setas: 10 px).')}
          </span>
          <button
            type="button"
            className="icon-button h-8 w-8"
            title={t('Fechar')}
            aria-label={t('Fechar')}
            onClick={onClose}
            data-testid="cover-studio-close"
          >
            <Icon name="x" size={16} />
          </button>
        </header>

        <div className="gf-studio-body">
          <div className="gf-studio-stage-wrap">
            <div ref={stageRef} className="gf-studio-stage" data-testid="cover-studio-stage">
              <img
                src={scene.background}
                alt=""
                aria-hidden="true"
                className="gf-studio-bg"
                draggable={false}
              />
              {items.map((item) => {
                if (!item.visible) return null
                const selected = item.id === selectedId
                return (
                  <div
                    key={item.id}
                    role="button"
                    tabIndex={0}
                    aria-label={elementLabel(t, item)}
                    aria-pressed={selected}
                    data-testid={`cover-studio-item-${item.id}`}
                    data-selected={selected ? 'true' : 'false'}
                    data-x={item.x}
                    data-y={item.y}
                    className={`gf-studio-item ${selected ? 'is-selected' : ''}`}
                    style={{
                      left: `${(item.x / sceneW) * 100}%`,
                      top: `${(item.y / sceneH) * 100}%`,
                      width: `${(item.w / sceneW) * 100}%`,
                      height: `${(item.h / sceneH) * 100}%`,
                    }}
                    onPointerDown={(event) => handlePointerDown(event, item)}
                    onPointerMove={(event) => handlePointerMove(event, item)}
                    onPointerUp={(event) => handlePointerUp(event, item)}
                    onPointerCancel={(event) => handlePointerUp(event, item)}
                    onFocus={() => setSelectedId(item.id)}
                  >
                    <img src={item.image} alt={elementLabel(t, item)} draggable={false} />
                  </div>
                )
              })}
            </div>
          </div>

          <aside className="gf-studio-sidebar" aria-label={t('Elementos da capa')}>
            <div className="section-label">{t('Elementos da capa')}</div>
            <ul className="gf-studio-list" data-testid="cover-studio-list">
              {orderedList.map((item) => {
                const selected = item.id === selectedId
                const label = elementLabel(t, item)
                return (
                  <li
                    key={item.id}
                    className={`gf-studio-row ${selected ? 'is-selected' : ''} ${item.visible ? '' : 'is-hidden'}`}
                    data-testid={`cover-studio-row-${item.id}`}
                    data-selected={selected ? 'true' : 'false'}
                    onClick={() => bringToFront(item.id)}
                  >
                    <input
                      type="checkbox"
                      checked={item.visible}
                      aria-label={label}
                      data-testid={`cover-studio-toggle-${item.id}`}
                      onClick={(event) => event.stopPropagation()}
                      onChange={(event) => toggleVisible(item.id, event.currentTarget.checked)}
                    />
                    <span className="gf-studio-row-name">{label}</span>
                  </li>
                )
              })}
            </ul>
          </aside>
        </div>

        <footer className="gf-studio-footer">
          <button
            type="button"
            className="btn btn-ghost"
            onClick={resetDefaults}
            data-testid="cover-studio-reset"
          >
            <Icon name="undo" size={14} />
            {t('Voltar ao padrão')}
          </button>
          <div className="gf-studio-footer-right">
            <button
              type="button"
              className="btn"
              onClick={onClose}
              data-testid="cover-studio-cancel"
            >
              {t('Cancelar')}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={applying}
              onClick={() => void apply()}
              data-testid="cover-studio-apply"
            >
              {t('Usar esta capa')}
            </button>
          </div>
        </footer>
      </div>
    </div>,
    document.body,
  )
}
