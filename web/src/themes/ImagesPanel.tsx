/** Imagem de fundo por janela: escolher a janela, a imagem e o enquadramento. */
import { useState, type ChangeEvent, type ReactNode } from 'react'
import { useT } from '../i18n'
import { message } from '../ui/dialogs'
import type { RecipeV2, WindowImage } from './recipe'
import { CHARACTER_IMAGE_ASSETS } from './recipe'

const MAX_SIDE = 1280
const NEW_IMAGE: Omit<WindowImage, 'image'> = { area: 'window', opacity: 85, veil: 30, x: 50, y: 50, zoom: 100 }

/** Reduz e converte para JPEG: a imagem vai dentro da receita e a janela do jogo é pequena. */
function toDataUrl(source: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => {
      const ratio = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight))
      const canvas = document.createElement('canvas')
      canvas.width = Math.max(1, Math.round(img.naturalWidth * ratio))
      canvas.height = Math.max(1, Math.round(img.naturalHeight * ratio))
      const ctx = canvas.getContext('2d')
      if (!ctx) return reject(new Error('canvas'))
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
      resolve(canvas.toDataURL('image/jpeg', 0.92))
    }
    img.onerror = () => reject(new Error('image'))
    img.src = source
  })
}

interface ImagesPanelProps {
  images: RecipeV2['images']
  windowId: string
  onSelectWindow: (id: string) => void
  onChange: (next: Record<string, WindowImage>, coalesceKey?: string) => void
  range: (props: { label: string; value: number; min: number; max: number; unit: string; onChange: (value: number) => void }) => ReactNode
}

export function ImagesPanel({ images = {}, windowId, onSelectWindow, onChange, range }: ImagesPanelProps) {
  const t = useT()
  const [loading, setLoading] = useState(false)
  const current = images[windowId]
  const names: [string, string][] = [
    ['SelfEquipment', t('Personagem (tela C)')],
    ['ItemMallHot', t('Loja de Itens')],
    ['SelectCharacterWnd', t('Seleção de personagem')],
    ['AuctionBuy', t('Leilão: comprar')],
    ['AuctionSell', t('Leilão: vender')],
    ['Shop', t('Loja de NPC')],
    ['MailList', t('Correio: lista')],
    ['MailRead', t('Correio: ler')],
    ['MailSend', t('Correio: enviar')],
    ['Fellowship_friends', t('Amigos')],
    ['Fellowship_family', t('Família')],
    ['Diary_Achievement', t('Conquistas')],
    ['OptimizeRecommendedEvents', t('Eventos recomendados')],
    ['Gallery', t('Galeria')],
    ['Territory', t('Território')],
    ['Settings', t('Configurações')],
  ]

  const choose = async (source: string) => {
    setLoading(true)
    try {
      const image = await toDataUrl(source)
      onChange({ ...images, [windowId]: { ...(current ?? NEW_IMAGE), image } })
    } catch {
      await message('warning', t('Imagens'), t('Não deu para abrir essa imagem. Tente um PNG ou JPG.'))
    } finally {
      setLoading(false)
    }
  }
  const handleFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    const url = URL.createObjectURL(file)
    void choose(url).finally(() => URL.revokeObjectURL(url))
  }
  const patch = (key: keyof WindowImage, value: number | string) =>
    onChange({ ...images, [windowId]: { ...current, [key]: value } as WindowImage }, `images.${windowId}.${key}`)
  const remove = () => {
    const next = { ...images }
    delete next[windowId]
    onChange(next)
  }

  const slider = (key: 'opacity' | 'veil' | 'x' | 'y' | 'zoom', label: string, min: number, max: number) =>
    range({ label, value: current[key], min, max, unit: '%', onChange: (value) => patch(key, value) })

  return (
    <>
      <label className="gf-ts-field-col">
        <span>{t('Janela')}</span>
        <select className="field" value={windowId} onChange={(event) => onSelectWindow(event.target.value)} data-testid="studio-image-window">
          {names.map(([id, label]) => (
            <option key={id} value={id}>
              {images[id] ? `● ${label}` : label}
            </option>
          ))}
        </select>
      </label>

      {current && <img className="gf-ts-image-thumb" src={current.image} alt={t('Imagem escolhida')} />}
      <div className="gf-ts-image-actions">
        <label className="gf-ts-btn gf-ts-file-btn">
          {loading ? t('Abrindo…') : current ? t('Trocar imagem…') : t('Escolher imagem…')}
          <input type="file" accept="image/*" disabled={loading} aria-label={t('Escolher imagem…')} onChange={handleFile} />
        </label>
        {current && (
          <button type="button" className="gf-ts-btn" onClick={remove} data-testid="studio-image-remove">
            {t('Tirar')}
          </button>
        )}
      </div>

      {!current && (
        <div className="gf-ts-image-samples">
          <span>{t('Ou teste com um exemplo')}</span>
          <div>
            {Object.entries(CHARACTER_IMAGE_ASSETS).map(([id, url]) => (
              <button key={id} type="button" disabled={loading} aria-label={t('Imagem de exemplo')} data-sample={id} onClick={() => void choose(url)}>
                <img src={url} alt="" />
              </button>
            ))}
          </div>
        </div>
      )}

      {current && (
        <>
          <div className="gf-ts-seg gf-ts-seg-2">
            {(['window', 'panel'] as const).map((area) => (
              <button key={area} type="button" className={current.area === area ? 'is-active' : ''} onClick={() => patch('area', area)}>
                {area === 'window' ? t('Janela toda') : t('Só o painel maior')}
              </button>
            ))}
          </div>
          {slider('opacity', t('Opacidade'), 10, 100)}
          {slider('veil', t('Escurecer as bordas'), 0, 100)}
          {slider('zoom', t('Zoom'), 100, 400)}
          {slider('x', t('Posição horizontal'), 0, 100)}
          {slider('y', t('Posição vertical'), 0, 100)}
        </>
      )}
    </>
  )
}
