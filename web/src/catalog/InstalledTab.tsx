// Instalados: projetos que vieram do catálogo, com versão nova (Atualizar) e "removido do catálogo".
import { useEffect, useState } from 'react'
import { openProject } from '../actions'
import { useT } from '../i18n'
import { Icon } from '../ui/Icon'
import { catalogApi, type InstalledRow } from './catalogApi'
import { closeCatalog, showDetail, showTab } from './index'
import { typeLabel } from './labels'
import { installVariant, languageName, reapplyTexts, removeIcons, removeTexts, updateInstalled } from './actions'

export default function InstalledTab() {
  const t = useT()
  const [rows, setRows] = useState<InstalledRow[] | null>(null)
  const [offline, setOffline] = useState(false)
  const [busy, setBusy] = useState(false)

  const load = async () => {
    const result = await catalogApi.installed()
    setRows(result.items)
    setOffline(result.offline)
  }

  useEffect(() => {
    void load()
  }, [])

  const update = async (row: InstalledRow) => {
    if (!row.update) return
    setBusy(true)
    try {
      if (await updateInstalled(row.root, row.name ?? row.project ?? '', row.update.version)) await load()
    } finally {
      setBusy(false)
    }
  }

  if (!rows) return <div className="gf-catalog-empty">{t('Carregando…')}</div>
  return (
    <div className="gf-catalog-installed" data-testid="catalog-installed">
      {offline && <div className="hint-warning gf-catalog-error">{t('Sem conexão: não deu para conferir versões novas agora.')}</div>}
      {rows.length === 0 && (
        <div className="gf-catalog-empty">
          {t('Nenhum pacote instalado pelo catálogo ainda.')}
          <button className="btn mt-3" onClick={() => showTab('explore')}>{t('Explorar')}</button>
        </div>
      )}
      {rows.map((row) => (
        <div key={row.root} className="gf-catalog-row" data-testid="catalog-installed-row">
          <Icon name="package" size={20} className="text-icon" />
          <div className="min-w-0 flex-1">
            <div className="gf-catalog-name">{row.name ?? row.project}</div>
            <div className="gf-catalog-meta">
              {row.type ? typeLabel(row.type) : ''} · {t('versão {version}', { version: row.version ?? '?' })}
              {row.language ? ` · ${languageName(row.language)}` : ''} ·{' '}
              {row.type === 'icons'
                ? t('{count} ícones, por cima da UI', { count: row.count ?? 0 })
                : row.root.startsWith('texts:')
                  ? t('{count} textos, direto no jogo', { count: row.count ?? 0 })
                  : t('projeto "{project}"', { project: row.project ?? '' })}
            </div>
            {!!row.pending && !row.other_language && (
              <div className="gf-catalog-language-row text-warning" data-testid="catalog-texts-pending">
                {t('O jogo atualizou e desfez {count} textos deste kit.', { count: row.pending })}
              </div>
            )}
            {row.removed && <div className="chip chip-warning mt-1">{t('Removido do catálogo: sua cópia continua funcionando.')}</div>}
            {row.other_language && (
              // O launcher trocou de idioma depois de instalar: as edições do idioma antigo ficam
              // guardadas no projeto (D13) e voltam a valer quando ele voltar.
              <div className="gf-catalog-language-row text-warning" data-testid="catalog-other-language">
                {row.variant
                  ? t('Kit em {kit}; o launcher está em {game}. As edições em {kit} ficam guardadas e voltam quando o launcher voltar para {kit}.', {
                      kit: languageName(row.language),
                      game: languageName(row.game_language),
                    })
                  : t('Kit em {kit}; o launcher está em {game} e ainda não há versão deste kit em {game}. As edições em {kit} ficam guardadas e voltam quando o launcher voltar para {kit}.', {
                      kit: languageName(row.language),
                      game: languageName(row.game_language),
                    })}
              </div>
            )}
          </div>
          {row.other_language && row.variant && (
            <button
              className="btn btn-primary"
              disabled={busy}
              data-testid="catalog-install-variant"
              onClick={() => void installVariant(row.variant!.id)}
            >
              <Icon name="arrow-down" size={14} />
              {t('Instalar a versão em {language}', { language: languageName(row.variant.language) })}
            </button>
          )}
          {row.update && (
            <button className="btn btn-primary" disabled={busy} onClick={() => void update(row)} data-testid="catalog-update">
              <Icon name="arrow-down" size={14} />
              {t('Atualizar para {version}', { version: row.update.version })}
            </button>
          )}
          {!row.removed && (
            <button
              className="btn btn-ghost"
              onClick={() => {
                showTab('explore')
                showDetail(row.package_id)
              }}
            >
              {t('Detalhes')}
            </button>
          )}
          {!!row.pending && !row.other_language && (
            <button
              className="btn btn-primary"
              disabled={busy}
              data-testid="catalog-reapply-texts"
              onClick={() =>
                void reapplyTexts().then(async (done) => {
                  if (done) await load()
                })
              }
            >
              {t('Reaplicar')}
            </button>
          )}
          {row.root.startsWith('texts:') ? (
            <button
              className="btn"
              disabled={busy}
              data-testid="catalog-remove-texts"
              onClick={() =>
                void removeTexts(row.package_id, row.name ?? '').then(async (done) => {
                  if (done) await load()
                })
              }
            >
              {t('Remover')}
            </button>
          ) : row.type === 'icons' ? (
            <button
              className="btn"
              disabled={busy}
              data-testid="catalog-remove-icons"
              onClick={() =>
                void removeIcons(row.package_id, row.name ?? '').then(async (done) => {
                  if (done) await load()
                })
              }
            >
              {t('Remover')}
            </button>
          ) : (
            <button
              className="btn"
              onClick={() => {
                closeCatalog()
                void openProject(row.root)
              }}
            >
              {t('Abrir projeto')}
            </button>
          )}
        </div>
      ))}
    </div>
  )
}
