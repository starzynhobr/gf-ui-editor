// Ver a imagem maior (capa e capturas do catálogo e do envio), por cima do catálogo: fundo
// escuro, Esc / clique fora / X fecham, ← → passam entre as imagens. Só esconde a imagem: o
// catálogo e o rascunho do envio continuam como estavam por baixo.
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useT } from '../i18n'
import { Icon } from '../ui/Icon'
import './catalog.css' // o painel da tela inicial usa o zoom sem abrir o catálogo

export interface ZoomImage {
  src: string | null
  alt: string
  /** Versão maior carregada só ao abrir (ex.: a captura inteira guardada no Python). */
  load?: () => Promise<string | null>
}

export interface ZoomState {
  images: ZoomImage[]
  index: number
}

export function ImageZoom({ zoom, onClose }: { zoom: ZoomState; onClose: () => void }) {
  const t = useT()
  const [index, setIndex] = useState(zoom.index)
  const [loaded, setLoaded] = useState<Record<number, string | null>>({})
  const box = useRef<HTMLDivElement>(null)
  const count = zoom.images.length
  const image = zoom.images[index]
  const src = loaded[index] ?? image?.src ?? null

  useEffect(() => {
    box.current?.focus()
  }, [])

  useEffect(() => {
    if (!image?.load || index in loaded) return
    let active = true
    void image.load().then((url) => active && url && setLoaded((current) => ({ ...current, [index]: url })))
    return () => {
      active = false
    }
  }, [image, index, loaded])

  useEffect(() => {
    // Na captura: o Esc fecha só o zoom (o catálogo por baixo não vê a tecla).
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        event.stopPropagation()
        onClose()
      } else if (count > 1 && (event.key === 'ArrowRight' || event.key === 'ArrowLeft')) {
        event.preventDefault()
        event.stopPropagation()
        setIndex((current) => (current + (event.key === 'ArrowRight' ? 1 : count - 1)) % count)
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [count, onClose])

  if (!image) return null
  const step = (delta: number) => setIndex((current) => (current + delta + count) % count)
  return createPortal(
    <div
      className="gf-zoom-overlay"
      data-testid="image-zoom"
      onMouseDown={(event) => {
        event.stopPropagation()
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label={image.alt} className="gf-zoom">
        {src ? (
          <img className="gf-zoom-image" src={src} alt={image.alt} referrerPolicy="no-referrer" draggable={false} />
        ) : (
          <div className="gf-zoom-empty"><Icon name="image" size={40} /></div>
        )}
        <div className="gf-zoom-bar">
          <span className="gf-zoom-caption">{count > 1 ? `${image.alt} · ${index + 1}/${count}` : image.alt}</span>
          {count > 1 && (
            <>
              <button className="icon-button h-8 w-8" title={t('Anterior')} aria-label={t('Anterior')} onClick={() => step(-1)}>
                <Icon name="chevron-right" size={16} className="rotate-180" />
              </button>
              <button className="icon-button h-8 w-8" title={t('Próxima')} aria-label={t('Próxima')} onClick={() => step(1)}>
                <Icon name="chevron-right" size={16} />
              </button>
            </>
          )}
          <button className="icon-button h-8 w-8" title={t('Fechar')} aria-label={t('Fechar')} onClick={onClose} data-testid="image-zoom-close">
            <Icon name="x" size={16} />
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}

/** Miniatura que abre o zoom: botão com a imagem dentro e a lupa no canto. */
export function ZoomButton({
  label, onOpen, className = '', children, testId,
}: { label: string; onOpen: () => void; className?: string; children: React.ReactNode; testId?: string }) {
  const t = useT()
  return (
    <button type="button" className={`gf-zoom-thumb ${className}`} title={t('Ver maior')} aria-label={`${t('Ver maior')}: ${label}`} onClick={onOpen} data-testid={testId}>
      {children}
      <span className="gf-zoom-hint" aria-hidden="true"><Icon name="search" size={13} /></span>
    </button>
  )
}
