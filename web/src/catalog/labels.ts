// Textos do catálogo que dependem de código (tipos, selos, ordem, erros), traduzidos.
import { t } from '../i18n'
import type { ComponentKind } from '../project/toolsApi'
import type { Badge, CatalogError, PackageType, Rarity, Sort } from './catalogApi'

export const LANGUAGE_NAMES: Record<string, string> = { pt: 'Português', en: 'English', es: 'Español', fr: 'Français' }

export function typeLabel(type: PackageType): string {
  if (type === 'ui') return t('UI completa')
  if (type === 'texts') return t('Kit de textos')
  if (type === 'icons') return t('Ícones de skill')
  if (type === 'component') return t('Componente')
  return t('Ajuste parcial')
}

/** A peça de um componente. */
export function pieceLabel(kind: ComponentKind): string {
  if (kind === 'plate') return t('Placa de HP e MP')
  return kind === 'target' ? t('Alvo') : t('Tela C')
}

/** O que cada tipo de pacote leva (ajuda do formulário, legenda do filtro e dica do card). */
export function typeHelp(type: PackageType): string {
  if (type === 'ui') return t('A interface inteira do projeto (todas as janelas e texturas que você mudou). Instalar troca a UI do jogo por esta.')
  if (type === 'texts') return t('Só textos do jogo (data/Translate), como descrições e nomes. Não muda nenhuma janela. Tem idioma.')
  if (type === 'component') return t('Uma peça só (placa de HP e MP, alvo ou tela C) para usar dentro da sua UI, nas cores dela ou como o autor fez.')
  if (type === 'icons') {
    return t('Troca ícones de habilidades (pasta UI/skillicon), por exemplo para diferenciar skills com ícones parecidos. Vai por cima de qualquer UI.')
  }
  return t('Poucas janelas ou texturas para usar por cima de qualquer UI (ex.: só a Mesa de Encantamentos maior).')
}

export function badgeLabel(badge: Badge): string {
  if (badge === 'official') return 'STZ Labs'
  if (badge === 'tested') return t('Testado')
  return t('Aprovado')
}

export function rarityLabel(rarity: Rarity): string {
  if (rarity === 'legendary') return t('Lendária')
  if (rarity === 'epic') return t('Épica')
  return t('Rara')
}

export function sortLabel(sort: Sort): string {
  if (sort === 'trending') return t('Em alta')
  if (sort === 'downloads') return t('Mais baixados')
  if (sort === 'likes') return t('Mais curtidos')
  return t('Mais recentes')
}

export function statusLabel(status: string): string {
  if (status === 'approved') return t('Aprovado')
  if (status === 'rejected') return t('Recusado')
  if (status === 'removed') return t('Removido')
  if (status === 'uploading') return t('Enviando')
  return t('Na fila')
}

export function reportCategoryLabel(category: string): string {
  if (category === 'inappropriate') return t('Impróprio')
  if (category === 'mine') return t('É meu')
  if (category === 'scam') return t('Golpe')
  return t('Outro')
}

function detail(error: CatalogError, key: string): string {
  const value = error.details?.[key]
  return typeof value === 'string' ? value : ''
}

/** Mensagem para um erro do catálogo (código estável da ponte). */
export function errorMessage(error: CatalogError): string {
  const code = error.error
  switch (code) {
    case 'offline':
      return t('Sem conexão com o catálogo. Confira a internet e tente de novo.')
    case 'not_found':
      return t('Este pacote não está mais no catálogo.')
    case 'update_editor':
      return t('Esta UI precisa de uma versão mais nova do STZ GF UI. Atualize o editor para instalar.')
    case 'game_required':
      return t('Escolha a pasta do jogo antes de instalar.')
    case 'language_mismatch':
      return t('Este kit é em {kit} e o jogo está em {game}. Troque o idioma no launcher para instalar.', {
        kit: LANGUAGE_NAMES[detail(error, 'kit')] ?? detail(error, 'kit'),
        game: LANGUAGE_NAMES[detail(error, 'game')] ?? detail(error, 'game'),
      })
    case 'game_language_unknown':
      return t('Não deu para saber o idioma do jogo (Launcher.ini).')
    case 'official_list_missing':
      return t('O GameDataFileList.txt do jogo não foi encontrado: sem ele não dá para restaurar a UI oficial.')
    case 'official_unavailable':
      return t('Nenhum arquivo da UI oficial está disponível para servir de base.')
    case 'text_columns':
      return t('Um texto do kit não tem o mesmo número de campos do jogo ({place}).', {
        place: `${detail(error, 'file')} #${detail(error, 'record')}`,
      })
    case 'package_hash_mismatch':
      return t('O arquivo baixado não confere com o catálogo. Nada foi instalado.')
    case 'package_empty':
      return t('Nada do projeto difere da UI oficial: não há o que enviar.')
    case 'package_icon_too_large':
      return t('Um ícone do pacote é grande demais (até 128×128).')
    case 'package_bad_type':
      return t('O pacote mistura tipos: ícones de skill vão num pacote só de ícones.')
    case 'no_other_layout':
      return t('Esta UI não tem a outra versão de HP e MP no catálogo.')
    case 'component_no_install':
      return t('Componente entra num projeto: abra a sua UI e clique em Usar no meu projeto.')
    case 'icons_no_project':
      return t('Pacote de ícones não vira projeto: use Instalar.')
    case 'icons_not_installed_here':
      return t('Este pacote de ícones não está instalado neste jogo.')
    case 'texts_no_project':
      return t('Kit de textos não vira projeto: use Instalar.')
    case 'texts_not_installed_here':
      return t('Este kit de textos não está instalado neste jogo.')
    case 'package_language_required':
      return t('Escolha o idioma do kit de textos.')
    case 'login_required':
    case 'unauthorized':
      return t('Entre com o Discord para continuar.')
    case 'not_installed':
      return t('Só quem instalou o pacote pode curtir.')
    case 'daily_limit':
      return t('Você chegou ao limite de envios de hoje.')
    case 'submit_terms':
      return t('Aceite os termos de envio para continuar.')
    case 'submit_bad_cover':
      return t('Não deu para gerar a capa.')
    case 'submit_bad_image':
    case 'submit_image_too_large':
      return t('Imagem inválida ou grande demais.')
    case 'submit_too_many_screenshots':
      return t('No máximo 4 capturas.')
    case 'no_project':
      return t('Abra um projeto para enviar.')
    case 'forbidden':
      return t('Esta ação é exclusiva para moderadores.')
    case 'reason_too_short':
      return t('Escreva um motivo com pelo menos 3 caracteres.')
    case 'no_review':
      return t('Nenhuma submissão aberta para revisão.')
    default:
      if (code.startsWith('package_')) {
        const info = error.detail ? `${code.slice(8)} — ${error.detail}` : code.slice(8)
        return t('O pacote não passou na verificação de segurança ({code}).', { code: info })
      }
      const detailText = (error.message || error.detail || '').trim().replace(/\.+$/, '')
      const info = detailText && detailText !== code ? `${code} — ${detailText}` : code
      return t('O catálogo respondeu com um erro ({code}).', { code: info })
  }
}
