// Chamadas do catálogo (web_api/catalog.py) e tipos do contrato (vault/catalogo-api.md).
// Tudo que vem do servidor é dado de terceiros: mostrar só como texto (nada de HTML/Markdown).
import { call, type CanvasDocument } from '../bridge'
import type { ComponentKind } from '../project/toolsApi'
import { expireExplore } from './exploreCache'
import type { HudModelItem } from '../themes/themeApi'

export type PackageType = 'ui' | 'texts' | 'partial' | 'icons' | 'component'
export type Badge = 'official' | 'approved' | 'tested'
/** Raridade que só a moderação dá. */
export type Rarity = 'rare' | 'epic' | 'legendary'
export type Sort = 'recent' | 'trending' | 'downloads' | 'likes'

export interface Author {
  id: string
  name: string
  avatar_url: string | null
}

export interface InstalledRow {
  root: string
  project: string | null
  package_id: string
  name: string | null
  version: string | null
  type: PackageType | null
  language: string | null
  installed_at: string | null
  sent: boolean
  /** Onde HP e MP estão agora, numa UI que tem as duas versões. */
  layout?: LayoutId | null
  /** O projeto de onde publiquei a UI (não foi baixado). */
  mine?: boolean
  update?: { version: string } | null
  /** "Agora não" na tela inicial, para esta versão. */
  update_hidden?: boolean
  removed?: boolean
  /** Pacote de ícones ou kit de textos (instalados direto no jogo, sem projeto): quantos ícones ou textos. */
  count?: number
  /** Kit de textos: registros que o jogo perdeu (atualização) e Reaplicar grava de novo. */
  pending?: number
  /** Kit de textos de outro idioma (o launcher trocou depois de instalar). */
  other_language?: boolean
  game_language?: string | null
  /** Variante da mesma família no idioma atual do jogo, se houver. */
  variant?: Variant | null
}

/** Uma variante de idioma da família de um pacote. */
export interface Variant {
  id: string
  language: string | null
}

export interface PackageSummary {
  id: string
  slug: string
  name: string
  type: PackageType
  badges: Badge[]
  rarity?: Rarity | null
  author: Author
  summary: string
  language: string | null
  version: string
  cover_url: string | null
  changes: { xml: number; dds: number; texts: number; icons?: number; extras?: number }
  stats: { downloads: number; downloads_30d: number; likes: number }
  created_at?: string
  updated_at: string
  installed?: InstalledRow[]
  /** Tipo "component": qual peça é. */
  component?: ComponentKind | null
  /** Peças que dá para levar ao projeto: a do componente, ou as da UI, se o autor deixa. */
  pieces?: ComponentKind[]
  /** Família de variantes por idioma (id do principal) e quantas variantes ativas ela tem. */
  family?: string
  variant_count?: number
}

/** Exemplo "antes → depois" de um kit de textos (texto puro, sem os códigos $NN$). */
export interface TextSample {
  file: string
  id: string
  before: string
  after: string
}

export interface PackageDetail extends PackageSummary {
  description: string
  screenshots: string[]
  /** `icons`: nomes dentro de UI/skillicon (pacote de ícones). */
  files: { xml: string[]; dds: string[]; texts: Record<string, number>; icons?: string[]; extras?: string[] }
  game: { ui_list_crc: string | null; texts_list_crc: string | null; built_at?: string | null }
  based_on: { id: string; name: string } | null
  allows_derivatives: boolean
  download: { version: string; sha256: string; size: number }
  liked_by_me?: boolean
  /** Kit de textos: até 5 exemplos do que muda (manifesto `samples`). */
  text_samples?: TextSample[]
  /** Todas as variantes ativas da família, inclusive esta. */
  variants?: Variant[]
  /** Qual disposição este pacote é, e as duas para escolher (vazio quando só há uma). */
  layout?: LayoutId
  layouts?: LayoutOption[]
}

/** Onde ficam HP e MP: em cima, junto da foto, ou embaixo, no meio da tela. */
export type LayoutId = 'top' | 'bottom'

export interface LayoutOption {
  layout: LayoutId
  id: string
  version: string
  cover_url: string | null
}

export interface CatalogUser {
  id: string
  name: string
  avatar_url: string | null
  role: 'user' | 'moderator'
}

export interface CatalogState {
  base: string
  files_base: string
  logged_in: boolean
  user: CatalogUser | null
  game_language: string | null
  has_game: boolean
  enabled?: boolean
}

/** Se o catálogo aparece: manifesto remoto (`enabled_features`/`disabled_features`) e prévia local. */
export interface CatalogVisibility {
  visible: boolean
  remote: boolean
  blocked: boolean
  preview: boolean
}

/** Pacote meu do mesmo tipo, para mandar uma variante de idioma. */
export interface VariantParent {
  id: string
  name: string
  language: string | null
  languages: string[]
}

export interface CatalogError {
  error: string
  message?: string
  detail?: string
  details?: Record<string, unknown>
  status?: number
}

export type Result<T> = T | CatalogError

export function isError(value: unknown): value is CatalogError {
  return typeof value === 'object' && value !== null && 'error' in value && typeof (value as CatalogError).error === 'string'
}

export interface InstallResult {
  ok: true
  root: string
  name: string
  published: boolean
  copied: number
  texts_changed: number
  missing_official: string[]
  missing_count: number
  text_warnings: string[]
  select_in_launcher: boolean
  custom_name: string
  state: import('../api').ShellState
}

/** Kit de textos instalado (direto em data/Translate; não cria projeto nem mexe na UI). */
export interface TextsInstallResult {
  ok: true
  texts: true
  name: string
  version: string
  count: number
  changed: number
  updated: boolean
  text_warnings: string[]
}

/** Pacote de ícones instalado (por cima da pasta UI do jogo; não cria projeto). */
export interface IconsInstallResult {
  ok: true
  icons: true
  name: string
  version: string
  copied: number
  count: number
  updated: boolean
}

/** Um ícone de skill lado a lado: oficial (antes) e novo (depois), PNG 32×32 em data URL. */
export interface IconPair {
  name: string
  skill: string | null
  before: string | null
  after: string | null
}

export interface SubmitProjectOption {
  root: string
  name: string
  current: boolean
}

export interface SubmitInfo {
  name: string
  xml: string[]
  dds: string[]
  skipped: string[]
  /** Imagens fora da pasta UI (números de dano, balões dos sprites): `extras/…`. */
  extras?: string[]
  texts: number
  text_sample: { file: string; id: string; fields: string[] } | null
  /** Registros por arquivo do kit (T_*.ini → quantidade). */
  text_files: Record<string, number>
  /** Candidatos a exemplo "antes → depois" (um por registro, alternando os arquivos). */
  text_samples: TextSample[]
  /** XMLs que dá para marcar na capa: sugestões fixas no topo, depois as alteradas. */
  cover_files: string[]
  cover_suggestions: string[]
  /** Marcadas de início (as alteradas boas de mostrar, até 4). */
  cover_default: string[]
  game_language: string | null
  origin: { package_id: string | null; version: string | null; name: string | null } | null
  /** Pacote já publicado a partir deste projeto (para sugerir "nova versão"). */
  published?: { package_id: string; name: string; version: string; type?: PackageType } | null
  cover_size: [number, number]
  /** Peças que o projeto tem para mandar sozinhas. */
  components?: ComponentKind[]
  /** Ícones de skill do projeto (ui/skillicon) que diferem do oficial. */
  icons?: string[]
  /** Nome da skill de cada ícone, quando o jogo diz (C_Spell + T_Spell). */
  icon_skills?: Record<string, string>
  /** Versão com HP e MP embaixo: se dá para gerar e o modelo do último envio. */
  bottom?: {
    available: boolean
    model: string | null
    /** Onde HP e MP estão agora neste projeto. */
    layout?: LayoutId
    /** O projeto já tem as duas versões: vão juntas, com as placas dele. */
    paired?: boolean
  }
}

export interface CoverScene {
  name: string
  base: string
  scene: CanvasDocument
}

export interface CoverStudioElement {
  id: string
  label: string
  image: string
  x: number
  y: number
  w: number
  h: number
  visible: boolean
}

export interface CoverStudioScene {
  size: [number, number]
  background: string
  elements: CoverStudioElement[]
}

export interface CustomCover {
  token: string
  preview: string
  size: number
  name: string
}

export interface Screenshot {
  token: string
  thumb: string
  size: number
  name: string
}

export interface SubmitForm {
  name: string
  type: PackageType
  version: string
  summary: string
  description: string
  language: string | null
  based_on: string | null
  allows_derivatives: boolean
  terms: boolean
  package_id: string | null
  /** Variante de idioma de outro pacote meu (só ao criar). */
  variant_of?: string | null
  /** Ajuste parcial: só estes arquivos alterados vão no pacote. */
  files?: string[]
  /** Exemplos "antes → depois" que vão no manifesto (até 5). */
  samples?: TextSample[]
  /** Tipo "component": a peça que vai. */
  component?: ComponentKind | null
  /** Modelo da versão com HP e MP embaixo que vai junto; nulo = não vai. */
  bottom_model?: string | null
  /** Mandar as duas placas do projeto (HP e MP em cima e embaixo). */
  pair?: boolean
}

export interface SubmitResult {
  ok: true
  submission_id: string
  status: string
  /** A UI foi, mas a versão com HP e MP embaixo não. */
  bottom_error?: CatalogError | null
}

export interface MySubmission {
  submission_id?: string
  id?: string
  name: string
  version: string
  status: 'uploading' | 'queued' | 'approved' | 'rejected' | 'removed'
  package_status?: string
  type?: PackageType | null
  language?: string | null
  family?: string
  layout?: string | null
  reason?: string | null
}

/** Uma UI minha no catálogo, com os projetos deste PC ligados a ela. */
export interface PublishedItem {
  id: string
  name: string
  /** Versão no ar; null = o primeiro envio ainda não foi aprovado. */
  version: string | null
  type: PackageType | null
  language?: string | null
  cover_url: string | null
  /** Capa reduzida, guardada no PC (data URL). */
  thumb: string | null
  downloads: number
  likes: number
  submission: { version: string | null; status: MySubmission['status']; reason: string | null }
  projects: { root: string; title: string; version: string | null }[]
}

export interface ModQueueItem {
  id: string
  package_id: string
  version: string
  name: string
  summary: string
  flags: string[]
  created_at: string
  type: PackageType
  language: string | null
  layout?: string | null
  package_status: string
  author_id: string
  author_name: string
}

export interface ModReportItem {
  id: string
  package_id: string
  category: 'inappropriate' | 'mine' | 'scam' | 'other' | string
  text: string
  created_at: string
  reporter: string
  package_status: string
  package_name: string | null
}

export interface ModPrepareStatus {
  version_id: string
  status: 'queued' | 'preparing' | 'ready' | 'error'
  done: number
  total: number
  error: string | null
}

export interface ModDdsSummary {
  name: string
  is_new: boolean
  width: number
  height: number
  official_width: number | null
  official_height: number | null
  changed_pixels: number
  unused_changed_pixels: number
  uv_known: boolean
  has_unused_changes: boolean
}

export interface ModDdsImages extends ModDdsSummary {
  new: string | null
  official: string | null
  diff: string | null
}

export interface ModReviewTextRow {
  file: string
  id: string
  before: string
  after: string
}

export interface ModReviewOpen {
  id: string
  package_id: string
  version: string
  status: string
  name: string
  summary: string
  description: string
  type: PackageType
  language: string | null
  package_status: string
  current_version_id: string | null
  author: { id?: string; name?: string; discord_id?: string }
  flags: string[]
  sha256: string
  size: number
  links: { cover: string | null; screenshots: string[] }
  review: {
    dds: ModDdsSummary[]
    xml: string[]
    icons: string[]
    icon_skills: Record<string, string>
    texts: ModReviewTextRow[]
    counts: { dds_total: number; dds_new: number; dds_unused: number; xml: number; icons: number; texts: number }
  }
}

/** Chamada que muda o que o Explorar mostra (instalado, curtidas, raridade, publicação). */
const change = <T>(...args: Parameters<typeof call>): Promise<T> => call<T>(...args).finally(expireExplore)

export const catalogApi = {
  state: () => call<CatalogState>('catalog_state'),
  visibility: () => call<CatalogVisibility>('catalog_visibility'),
  hideUpdates: (keys: string[]) => call<null>('catalog_hide_updates', keys),
  variantParents: (type: PackageType) => call<Result<{ items: VariantParent[] }>>('catalog_variant_parents', type),
  list: (query: { type?: string; q?: string; lang?: string; sort?: Sort; cursor?: string | null; component?: string }) =>
    call<Result<{ items: PackageSummary[]; next: string | null }>>('catalog_list', query),
  detail: (id: string) => call<Result<PackageDetail & { installed: InstalledRow[] }>>('catalog_detail', id),
  install: (id: string, mode: 'install' | 'edit') => change<Result<InstallResult | IconsInstallResult | TextsInstallResult>>('catalog_install', id, mode),
  removeIcons: (id: string) => change<Result<{ ok: true; restored: number }>>('catalog_remove_icons', id),
  removeTexts: (id: string) => change<Result<{ ok: true; restored: number }>>('catalog_remove_texts', id),
  reapplyTexts: () => call<Result<{ ok: true; count: number }>>('catalog_reapply_texts'),
  /** `source`: 'project' (envio), 'game' (só o oficial) ou 'package:<id>' (baixado para ver). */
  iconImages: (names: string[], source: string, projectRoot?: string | null) =>
    projectRoot ? call<IconPair[]>('catalog_icon_images', names, source, projectRoot) : call<IconPair[]>('catalog_icon_images', names, source),
  iconPreview: (id: string) => call<Result<{ ok: true; icons: string[] }>>('catalog_icon_preview', id),
  /** Captura escolhida no envio, inteira (para ver maior). */
  screenshotImage: (token: string) => call<string | null>('catalog_screenshot_image', token),
  installed: () => call<{ items: InstalledRow[]; offline: boolean }>('catalog_installed'),
  update: (root: string, force = false) =>
    change<Result<{ ok: true; version: string; published: boolean; backup: string | null; text_warnings: string[]; state: import('../api').ShellState }>>(
      'catalog_update', root, force,
    ),
  switchLayout: (root: string, layout: LayoutId, packageId?: string) =>
    change<Result<{ ok: true; name: string; backup: string | null; state: import('../api').ShellState }>>('catalog_switch_layout', root, layout, packageId ?? null),
  openLink: (url: string) => call<void>('catalog_open_link', url),
  login: () => call<{ status: string }>('catalog_login'),
  loginCancel: () => call<void>('catalog_login_cancel'),
  me: () => call<Result<{ user: CatalogUser }>>('catalog_me'),
  logout: () => call<void>('catalog_logout'),
  like: (id: string, liked: boolean) => change<Result<{ likes: number; liked_by_me: boolean }>>('catalog_like', id, liked),
  report: (id: string, category: string, text: string) => call<Result<{ ok: true }>>('catalog_report', id, category, text),
  myPackages: () => call<Result<{ items: MySubmission[] }>>('catalog_my_packages'),
  published: (refresh = false) => call<Result<{ logged_in: boolean; items: PublishedItem[]; stale?: boolean }>>('catalog_published', refresh),
  submitProjects: () => call<SubmitProjectOption[]>('catalog_submit_projects'),
  submitInfo: (projectRoot?: string | null) =>
    projectRoot ? call<Result<SubmitInfo>>('catalog_submit_info', projectRoot) : call<Result<SubmitInfo>>('catalog_submit_info'),
  coverScenes: (files: string[], projectRoot?: string | null) =>
    projectRoot ? call<CoverScene[]>('catalog_cover_scenes', files, projectRoot) : call<CoverScene[]>('catalog_cover_scenes', files),
  coverStudio: (projectRoot?: string | null) =>
    projectRoot
      ? call<Result<CoverStudioScene>>('catalog_cover_studio', projectRoot)
      : call<Result<CoverStudioScene>>('catalog_cover_studio'),
  componentCover: (kind: ComponentKind, projectRoot: string | null) => call<Result<{ image: string }>>('catalog_component_cover', kind, projectRoot),
  pickCover: () => call<Result<CustomCover> | null>('catalog_pick_cover'),
  removeCover: (token: string) => call<void>('catalog_remove_cover', token),
  pickScreenshot: () => call<Result<Screenshot> | null>('catalog_pick_screenshot'),
  removeScreenshot: (token: string) => call<void>('catalog_remove_screenshot', token),
  bottomModels: (projectRoot: string | null) => call<Result<{ models: HudModelItem[] }>>('catalog_bottom_models', projectRoot),
  bottomPhoto: (model: string, projectRoot: string | null) => call<Result<{ image: string }>>('catalog_bottom_photo', model, projectRoot),
  submit: (form: SubmitForm, cover: string, screenshots: string[], projectRoot?: string | null) =>
    projectRoot
      ? call<Result<SubmitResult>>('catalog_submit', form, cover, screenshots, projectRoot)
      : call<Result<SubmitResult>>('catalog_submit', form, cover, screenshots),
  modQueue: () => call<Result<{ items: ModQueueItem[] }>>('catalog_mod_queue'),
  modReports: () => call<Result<{ items: ModReportItem[] }>>('catalog_mod_reports'),
  modPrepareQueue: (versionIds: string[]) =>
    call<Result<{ ok: true; statuses: Record<string, ModPrepareStatus> }>>('catalog_mod_prepare_queue', versionIds),
  modPrepareStatus: () => call<{ statuses: Record<string, ModPrepareStatus> }>('catalog_mod_prepare_status'),
  modOpen: (versionId: string) => call<Result<ModReviewOpen>>('catalog_mod_open', versionId),
  modClose: (versionId?: string) =>
    versionId ? call<{ ok: true }>('catalog_mod_close', versionId) : call<{ ok: true }>('catalog_mod_close'),
  modDds: (name: string, versionId?: string) =>
    versionId ? call<Result<ModDdsImages>>('catalog_mod_dds', name, versionId) : call<Result<ModDdsImages>>('catalog_mod_dds', name),
  modIconImages: (names: string[], versionId?: string) =>
    versionId ? call<IconPair[]>('catalog_mod_icon_images', names, versionId) : call<IconPair[]>('catalog_mod_icon_images', names),
  modApprove: (versionId: string, badges: Badge[]) => change<Result<{ ok: true }>>('catalog_mod_approve', versionId, badges),
  modReject: (versionId: string, reason: string) => call<Result<{ ok: true }>>('catalog_mod_reject', versionId, reason),
  modPackageStatus: (packageId: string, action: 'hide' | 'unhide' | 'remove') =>
    change<Result<{ ok: true }>>('catalog_mod_package_status', packageId, action),
  modRarity: (packageId: string, rarity: Rarity | null) => change<Result<{ ok: true }>>('catalog_mod_rarity', packageId, rarity),
  modBan: (userId: string) => change<Result<{ ok: true }>>('catalog_mod_ban', userId),
}

/** Imagem do catálogo só se vier da base dele (/v1/files/); qualquer outra vira null. */
export function catalogImage(url: string | null | undefined, filesBase: string | undefined): string | null {
  if (!url || !filesBase) return null
  if (!url.startsWith(filesBase) || url.includes('..') || /[\s"'<>\\]/.test(url)) return null
  return url
}
