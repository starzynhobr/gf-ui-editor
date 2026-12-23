// Imagens fora da UI: números de dano e OK do sprite (effect/texture, elf/texture), guardadas em <projeto>/extras.
import { useState } from 'react'
import { errorText } from '../api'
import { t, useT } from '../i18n'
import { message, Modal, openDialog } from '../ui/dialogs'
import { Icon } from '../ui/Icon'
import { toolsApi, type GameExtra } from './toolsApi'

function label(key: string): string {
  if (key.endsWith('algorism.dds')) return t('Dígitos do dano')
  if (key.endsWith('critical01.dds')) return t('Explosão do crítico')
  if (key.endsWith('critical02.dds')) return t('Explosão do crítico (2)')
  if (key.endsWith('F95005.dds')) return t('OK do sprite')
  if (key.startsWith('elf/')) return t('Balão do sprite {number}', { number: key.slice(-6, -4) })
  return t('Aviso de erro (MISS)')
}

export function Extras({ initial, onDone }: { initial: GameExtra[]; onDone: () => void }) {
  useT()
  const [items, setItems] = useState(initial)
  const run = async (action: () => Promise<void>) => {
    try {
      await action()
    } catch (error) {
      await message('error', t('Imagens fora da UI'), errorText(error))
    }
  }
  const choose = (key: string) =>
    run(async () => {
      const result = await toolsApi.extrasChoose(key)
      if (result.size) {
        await message('warning', t('Imagens fora da UI'), t('A imagem precisa ter {size} pixels, como a do jogo.', { size: result.size }))
      } else if (result.items) setItems(result.items)
    })
  return (
    <Modal
      title={t('Imagens fora da UI')}
      width={620}
      onClose={onDone}
      footer={
        <button className="btn" onClick={onDone}>
          {t('Fechar')}
        </button>
      }
    >
      <div className="space-y-3 text-[12.5px]" data-testid="extras-dialog">
        <p className="text-muted">
          {t('Estas imagens ficam fora da pasta UI. O Enviar para o jogo as copia e guarda as originais; enviar um projeto sem elas devolve as originais. Reabra o jogo para ver.')}
        </p>
        <div className="grid grid-cols-2 gap-3">
          {items.map((item) => (
            <div key={item.key} className="rounded-md border border-border p-2.5" data-testid={`extra-${item.key}`}>
              <div className="flex h-24 items-center justify-center overflow-hidden rounded bg-[#46603f]">
                {item.preview ? <img src={item.preview} alt="" className="max-h-full max-w-full object-contain" /> : <span className="text-muted">{t('Não encontrada no jogo')}</span>}
              </div>
              <div className="mt-2 flex items-baseline justify-between gap-2">
                <span className="font-semibold text-bright">{label(item.key)}</span>
                <span className={item.edited ? 'text-accent-text' : 'text-muted'}>
                  {item.edited ? (item.in_game ? t('No jogo') : t('Falta enviar')) : t('Original')}
                </span>
              </div>
              <div className="mt-2 flex gap-1.5">
                <button className="btn" onClick={() => void choose(item.key)} disabled={!item.preview} title={t('.dds ou .png de {size} pixels', { size: `${item.width}x${item.height}` })}>
                  <Icon name="file-import" size={14} />
                  <span>{t('Trocar…')}</span>
                </button>
                <button className="btn" onClick={() => void run(async () => void (await toolsApi.extrasSaveCopy(item.key)))} disabled={!item.preview} title={t('Salvar em .png para editar em outro programa')}>
                  {t('Salvar .png…')}
                </button>
                {item.edited && (
                  <button className="btn" onClick={() => void run(async () => setItems(await toolsApi.extrasRemove(item.key)))}>
                    {t('Usar original')}
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </Modal>
  )
}

export function openExtrasDialog(initial: GameExtra[]): Promise<void> {
  return new Promise((resolve) => {
    openDialog((close) => (
      <Extras
        initial={initial}
        onDone={() => {
          close()
          resolve()
        }}
      />
    ))
  })
}
