// Avisos acima do canvas, como os da clássica: controles novos que a atualização do jogo trouxe
// para o XML aberto, UI oficial não guardada e as cópias que o F5 guardou de arquivos editados fora.
import type { ReactNode } from 'react'
import { useT } from '../i18n'
import { useShell } from '../store'
import { Icon } from '../ui/Icon'
import { dismissOfficialBanner, openOfficialCompare, openOfficialFixAll, openOfficialReference, showGameBackups } from './flows'
import { officialKey, useOfficial } from './official'
import { acknowledgeTextUpdates, useTextUpdates, type GameLanguage } from './textUpdates'
import { publishToGame } from '../actions'
import { useListAnimation } from '../ui/animate'

function Banner({ children, action, onAction, onDismiss, testId }: { children: ReactNode; action?: string; onAction?: () => void; onDismiss: () => void; testId: string }) {
  const t = useT()
  return (
    <div className="flex items-center gap-2.5 border-b border-warning-border bg-warning-bg px-3.5 py-2 text-[12.5px] text-warning" data-testid={testId}>
      <Icon name="info" size={17} className="text-gold" />
      <div className="min-w-0 flex-1 leading-snug">{children}</div>
      {action && (
        <button className="btn h-7 border-warning-border bg-transparent text-warning" onClick={onAction}>
          {action}
        </button>
      )}
      <button className="icon-button text-warning" title={t('Dispensar')} aria-label={t('Dispensar')} onClick={onDismiss}>
        <Icon name="x" size={15} />
      </button>
    </div>
  )
}

export default function Banners() {
  const animate = useListAnimation()
  const t = useT()
  const shell = useShell((state) => state.shell)
  const { status, diffs, dismissed, projectBannerDismissed, referenceDismissed, gameBackups } = useOfficial()
  const key = officialKey(shell?.project?.ui_dir, shell?.open_path)
  const diff = key ? diffs[key] : undefined
  const showOfficial = Boolean(diff?.new_ids.length) && key != null && !dismissed.includes(key)
  const outdated = Object.values(diffs)
    .filter((item) => item.new_ids.length > 0)
    .sort((a, b) => a.relative.localeCompare(b.relative))
  const totalNew = outdated.reduce((sum, item) => sum + item.new_ids.length, 0)
  const showProjectOutdated = Boolean(shell?.project) && !showOfficial && outdated.length > 0 && !projectBannerDismissed
  const showReference = Boolean(status?.has_list && !status.ready && !referenceDismissed)
  const { report, dismissed: textsDismissed } = useTextUpdates()
  const textUpdate = report?.update
  const reverted = report?.reverted.length ?? 0
  const languages = { pt: t('português'), en: t('inglês'), es: t('espanhol'), fr: t('francês') }
  const otherLanguages = report
    ? (Object.entries(report.other_languages) as [GameLanguage, number][]).map(([language, count]) =>
        t('Você tem {count} edição(ões) de texto em {language}. O jogo está em {current}. Suas edições voltam a valer quando o launcher voltar para {language}.', {
          count, language: languages[language], current: languages[report.game_language],
        }),
      )
    : []
  const textParts = [
    report?.previous_language && !otherLanguages.length
      ? t('O launcher mudou o idioma do jogo de {previous} para {current}.', {
          previous: languages[report.previous_language], current: languages[report.game_language],
        })
      : '',
    ...otherLanguages,
    textUpdate
      ? t('O jogo atualizou os textos: {new} ID(s) novo(s) e {changed} texto(s) oficial(is) alterado(s).', {
          new: textUpdate.new_ids,
          changed: textUpdate.changed_texts,
        })
      : '',
    reverted
      ? report?.previous_language
        ? t('{count} edição(ões) de texto do idioma atual podem ser reenviadas (F5).', { count: reverted })
        : t('{count} edição(ões) de texto deste projeto foram desfeitas pela atualização: envie de novo (F5).', { count: reverted })
      : '',
    report?.official_changed.length
      ? t('{count} texto(s) editado(s) mudaram no jogo por baixo da edição: confira antes de enviar.', { count: report.official_changed.length })
      : '',
  ].filter(Boolean)
  return (
    <div ref={animate}>
      {!textsDismissed && textParts.length > 0 && (
        <Banner
          testId="text-updates-banner"
          action={reverted ? t('Reenviar edições') : t('Entendi')}
          onAction={() => void (reverted ? publishToGame().then(() => acknowledgeTextUpdates()) : acknowledgeTextUpdates())}
          onDismiss={() => void acknowledgeTextUpdates()}
        >
          {textParts.join(' ')}
        </Banner>
      )}
      {showProjectOutdated && (
        <Banner
          testId="official-project-banner"
          action={t('Corrigir agora')}
          onAction={() => void openOfficialFixAll()}
          onDismiss={() => useOfficial.setState({ projectBannerDismissed: true })}
        >
          {t('Esta UI está desatualizada: faltam {controls} controle(s) novo(s) do jogo em {files} arquivo(s) ({names}), o que pode causar erro no jogo.', {
            controls: totalNew,
            files: outdated.length,
            names: outdated.slice(0, 3).map((item) => item.relative).join(', ') + (outdated.length > 3 ? '…' : ''),
          })}
        </Banner>
      )}
      {showOfficial && diff && (
        <Banner testId="official-banner" action={t('Ver e adicionar')} onAction={() => void openOfficialCompare()} onDismiss={dismissOfficialBanner}>
          {t('A atualização do jogo trouxe {count} controle(s) que este arquivo não tem ({ids}).', {
            count: diff.new_ids.length,
            ids: diff.new_ids.slice(0, 6).join(', ') + (diff.new_ids.length > 6 ? '…' : ''),
          })}
        </Banner>
      )}
      {showReference && (
        <Banner
          testId="reference-banner"
          action={status?.downloading ? undefined : t('Baixar UI oficial')}
          onAction={() => void openOfficialReference()}
          onDismiss={() => useOfficial.setState({ referenceDismissed: true })}
        >
          {status?.downloading
            ? t('Baixando a UI oficial do site do jogo para comparar com a sua. Leva alguns segundos e só acontece quando o jogo muda.')
            : t('Não foi possível baixar a UI oficial: sem ela o editor não avisa o que falta na sua. Confira a internet e tente de novo.')}
        </Banner>
      )}
      {gameBackups > 0 && (
        <Banner testId="backup-banner" action={t('Ver')} onAction={() => void showGameBackups()} onDismiss={() => useOfficial.setState({ gameBackups: 0 })}>
          {t('{count} arquivo(s) da pasta do jogo estavam diferentes do que o editor enviou (editados fora?) e foram substituídos pelo envio; a versão de antes ficou guardada.', {
            count: gameBackups,
          })}
        </Banner>
      )}
    </div>
  )
}
