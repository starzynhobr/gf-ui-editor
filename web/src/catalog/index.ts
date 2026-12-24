// Estado do catálogo flutuante (aberto, aba, pacote em detalhe) e o rascunho do envio, que
// fica na memória enquanto o editor estiver aberto (trocar de aba ou fechar não o perde).
// A tela fica em CatalogHost.
import { create } from 'zustand'
import { t } from '../i18n'
import {
  catalogApi,
  type CatalogState,
  type CoverStudioElement,
  type CoverStudioScene,
  type CustomCover,
  type PublishedItem,
  type Screenshot,
  type SubmitForm,
  type SubmitInfo,
  type VariantParent,
} from './catalogApi'

export type CatalogTab = 'explore' | 'installed' | 'submit' | 'moderation'

interface Catalog {
  open: boolean
  tab: CatalogTab
  /** Pacote aberto no detalhe (tela C), por cima da lista. */
  detail: string | null
  state: CatalogState | null
  /** Catálogo dormente: o ícone só aparece com o manifesto remoto ou a prévia das Configurações. */
  visible: boolean
  /** Minhas UIs publicadas, já lidas: a tela inicial volta sem piscar. */
  published: PublishedItem[]
}

export const useCatalog = create<Catalog>(() => ({ open: false, tab: 'explore', detail: null, state: null, visible: false, published: [] }))

/** Relê se o catálogo aparece (ao abrir o editor e ao mudar a prévia). Escondido: fecha. */
export async function refreshCatalogVisibility(): Promise<boolean> {
  let visible = false
  try {
    visible = (await catalogApi.visibility()).visible
  } catch {
    visible = false
  }
  useCatalog.setState(visible ? { visible } : { visible, open: false, detail: null })
  return visible
}

/** Rascunho do envio ("Enviar UI"), de um projeto. */
export interface SubmitDraft {
  root: string | null
  info: SubmitInfo | null
  form: SubmitForm | null
  shots: Screenshot[]
  /** XMLs marcados para a capa (UI completa e ajuste parcial). */
  coverFiles: string[]
  /** Ajuste parcial: arquivos alterados que vão no pacote. */
  partialFiles: string[]
  /** Exemplos marcados do kit de textos ("arquivo#id"), na ordem em que aparecem. */
  sampleKeys: string[]
  /** Pacote de ícones: ícones que aparecem na capa (até 12), na ordem marcada. */
  iconKeys: string[]
  cover: string | null
  /** Modo da capa para UI completa: cena automática (padrão) ou seletor de janelas. */
  coverMode: 'studio' | 'scenes'
  /** Cena original vinda de `catalog_cover_studio` (usada no botão "Voltar ao padrão"). */
  studioScene: CoverStudioScene | null
  /** Arranjo editado pelo usuário no Cover studio (null = padrão). */
  studioElements: CoverStudioElement[] | null
  /** true se `catalog_cover_studio` falhou para este projeto (cai para o modo de janelas). */
  studioFailed: boolean
  /** Capa personalizada escolhida pelo autor (substitui a gerada quando preenchida). */
  customCover: CustomCover | null
  /** Kit de textos: pacotes meus que aceitam uma variante de idioma (null = ainda não lidos). */
  variantParents: VariantParent[] | null
  /** A pessoa já mexeu em algo: fechar pergunta antes de descartar. */
  dirty: boolean
}

const EMPTY_DRAFT: SubmitDraft = {
  root: null,
  info: null,
  form: null,
  shots: [],
  coverFiles: [],
  partialFiles: [],
  sampleKeys: [],
  iconKeys: [],
  cover: null,
  coverMode: 'studio',
  studioScene: null,
  studioElements: null,
  studioFailed: false,
  customCover: null,
  variantParents: null,
  dirty: false,
}

export const useSubmitDraft = create<SubmitDraft>(() => EMPTY_DRAFT)

/** Muda o rascunho por ação da pessoa (marca como preenchido). */
export function editDraft(change: Partial<SubmitDraft>): void {
  useSubmitDraft.setState({ ...change, dirty: true })
}

/** Joga o rascunho fora (e as capturas guardadas no Python). */
export function discardDraft(): void {
  const { shots, customCover } = useSubmitDraft.getState()
  for (const shot of shots) void catalogApi.removeScreenshot(shot.token)
  if (customCover) void catalogApi.removeCover?.(customCover.token)
  useSubmitDraft.setState(EMPTY_DRAFT)
}

export function openCatalog(tab: CatalogTab = useCatalog.getState().tab): void {
  if (!useCatalog.getState().visible) return
  useCatalog.setState({ open: true, tab, detail: tab === 'explore' ? useCatalog.getState().detail : null })
}

export function closeCatalog(): void {
  const isMod = useCatalog.getState().state?.user?.role === 'moderator'
  useCatalog.setState({ open: false })
  if (isMod) void catalogApi.modClose?.()
}

/** Fechar pelo X, "Fechar", Esc ou o botão da barra: com envio preenchido, pergunta antes. */
export async function requestCloseCatalog(): Promise<boolean> {
  if (useSubmitDraft.getState().dirty) {
    const { confirm } = await import('../ui/dialogs')
    const discard = await confirm(
      t('Descartar o envio em andamento?'),
      t('O formulário de "Enviar UI" tem coisas preenchidas. Fechar o catálogo agora descarta o que você escreveu, as capturas e as escolhas da capa.'),
      { no: t('Continuar editando'), yes: t('Descartar') },
    )
    if (!discard) return false
    discardDraft()
  }
  closeCatalog()
  return true
}

export function toggleCatalog(): void {
  if (useCatalog.getState().open) void requestCloseCatalog()
  else openCatalog()
}

export function showTab(tab: CatalogTab): void {
  useCatalog.setState({ tab, detail: null })
}

export function showDetail(id: string | null): void {
  useCatalog.setState({ detail: id })
}
