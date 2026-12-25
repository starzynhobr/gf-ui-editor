// Chamadas das ferramentas do projeto ao Python (web_api/maintenance.py).
import { call } from '../bridge'
import type { CatalogError } from '../catalog/catalogApi'

export interface VersionInfo {
  path: string
  title: string
  label: string
  created: string
  files: number
  size: string
  /** Itens de resolução guardados na versão (resolutions.json + variantes); 0 ou ausente = nenhum. */
  resolutions?: number
}

/** Arquivo solto na janela e o que ele faria no projeto. */
export interface DropItem {
  path: string
  name: string
  state: 'new' | 'replace' | 'same' | 'unreadable'
  /** Tamanho da imagem ("1015x1014"); null em .xml. */
  size: string | null
  current_size: string | null
}

export interface PullCandidate {
  relative: string
  source: string
  new: boolean
  origin: 'edited' | 'official' | 'ui' | 'sent' | 'unknown'
  origin_ui: string
}

interface Part {
  count: number
  size: number
}

export interface CleanupScan {
  name: string
  days: number
  total: string
  /** Total em bytes (para "Depois de limpar"); ausente em pontes antigas. */
  total_bytes?: number
  ui: string
  history: string
  versions: string
  history_old: Part
  history_all: Part
  icons: Part & { left: number }
  maps: Part & { left: number }
  custom: Part & { folder: string }
}

export interface OfficialStatus {
  game_dir: string | null
  has_list: boolean
  ready: boolean
  cached: number
  total: number
  launcher_ui: string
  /** Baixando as UIs de referência do site do jogo. */
  downloading?: boolean
}

export interface FileDiff {
  relative: string
  new_ids: string[]
  other_ids: string[]
}

export interface OfficialControls {
  file: string
  unavailable?: true
  complete?: true
  new_ids?: string[]
  other_ids?: string[]
  infos?: Record<string, { kind: string; texture: string; position: [number, number] }>
}

export interface OfficialFixAllResult {
  fixed_files: number
  inserted_controls: number
  files: string[]
  skipped: string[]
  backup: string | null
  open_affected: boolean
}

/** Textura do jogo fora da pasta UI (números de dano) que o projeto pode trocar. */
export interface GameExtra {
  key: string
  edited: boolean
  in_game: boolean
  preview: string
  width: number
  height: number
}

export type UiIssueKind =
  | 'broken_xml' | 'old_layout' | 'old_background' | 'no_room' | 'wrong_type' | 'no_mouse' | 'narrow_gold' | 'missing_texture' | 'outside_texture' | 'outside_window' | 'shifted' | 'guide_lines' | 'missing_window'

export interface UiIssue {
  kind: UiIssueKind
  file: string
  ids: string[]
  texture: string
  /** A UI Violet tem o mesmo defeito, no mesmo lugar. */
  inherited: boolean
  fixable: boolean
  path: string
}

/** Falta a UI de referência (o download falhou): sem ela o conserto sairia pela metade. */
export interface NoReference {
  no_reference: true
  detail: string
}

export type ComponentKind = 'plate' | 'target' | 'character'
export interface ComponentSpec {
  kind: ComponentKind
  place?: string
  model?: string
  /** Pasta de outro projeto. */
  source?: string
  /** Uma UI em .zip. */
  zip?: string
  /** A outra placa do próprio projeto, guardada quando HP e MP trocaram de lugar. */
  saved?: 'top' | 'bottom'
  /** Um pacote do catálogo: componente, ou UI que empresta peças. */
  package?: string
  recolor?: boolean
}
/** Um pacote do catálogo que tem a peça. */
export interface CatalogPiece {
  id: string
  name: string
  type: string
  author: string
  cover_url: string | null
}
export interface ComponentList {
  models: { place: string; items: { id: string; name: string; image: string }[] }[]
  sources: { root: string; name: string }[]
  saved?: 'top' | 'bottom' | null
}
export interface ComponentPreview {
  screen?: string
  detail?: string
}

/** O que o jogo tem e a UI ainda não. */
export interface UiNews {
  controls: { file: string; ids: string[] }[]
  windows: { file: string; paintable: boolean }[]
}

export interface UiCheck {
  family: 'violet' | 'official' | 'unknown'
  match: number
  base_available: boolean
  /** Controles que o jogo exige e a UI não tem, por arquivo. */
  missing: { file: string; ids: string[] }[]
  issues: UiIssue[]
}

export interface PendingFile {
  file: string
  /** Controles importados que continuam como vieram. */
  controls: string[]
  issues: { kind: UiIssueKind; ids: string[] }[]
}

export interface PendingFiles {
  files: PendingFile[]
  /** Janelas que a UI não tem, na última verificação. */
  missing: number
}

export interface GameErrorLocation {
  error?: 'invalid'
  cpp: string
  id: string
  candidates: string[]
  folder: string | null
  paths: Record<string, string>
  exists: Record<string, boolean>
}

export const toolsApi = {
  versions: (root: string) => call<VersionInfo[]>('versions_list', root),
  saveVersion: (root: string, label: string) => call<{ path: string; size: string }>('version_save', root, label),
  restoreVersion: (root: string, version: string) =>
    call<{ written: number; reverted: number; removed: number; unresolved: string[] }>('version_restore', root, version),
  branchVersion: (root: string, version: string, name: string) =>
    call<{ name: string; error?: 'taken' }>('version_branch', root, version, name),
  deleteVersion: (version: string) => call<void>('version_delete', version),
  versionsFolder: (root: string) => call<string>('versions_folder', root),
  pullSources: (root: string) => call<{ label: string; path: string }[]>('pull_sources', root),
  pullCompare: (root: string, source: string) => call<PullCandidate[]>('pull_compare', root, source),
  pullApply: (root: string, items: [string, string][]) => call<{ count: number; open_affected: boolean }>('pull_apply', root, items),
  gameBackups: () => call<PullCandidate[]>('game_backups'),
  cleanupScan: (root: string) => call<CleanupScan>('cleanup_scan', root),
  cleanupApply: (root: string, history: 'old' | 'all' | null, icons: boolean, maps: boolean, custom: boolean) =>
    call<{ removed: number; freed: string }>('cleanup_apply', root, history, icons, maps, custom),
  humanSize: (size: number) => call<string>('human_size', size),
  officialStatus: () => call<OfficialStatus>('official_status'),
  officialDownload: () => call<OfficialStatus & { failed: boolean }>('official_download'),
  officialSnapshot: () => call<OfficialStatus>('official_snapshot'),
  officialScan: () => call<void>('official_scan'),
  officialControls: (path: string) => call<OfficialControls>('official_controls', path),
  officialFixAll: (files?: string[]) => call<OfficialFixAllResult>('official_fix_all', files ?? null),
  uiCheck: () => call<UiCheck | NoReference>('ui_check'),
  componentsList: (kind: ComponentKind) => call<ComponentList>('components_list', kind),
  componentsCatalog: (kind: ComponentKind) => call<{ items: CatalogPiece[] } | CatalogError>('components_catalog', kind),
  componentsPreview: (spec: ComponentSpec) => call<ComponentPreview | CatalogError>('components_preview', spec),
  componentsImport: (spec: ComponentSpec) =>
    call<{ files: string[]; backup: string; path: string; everywhere: boolean; open_affected: boolean } | CatalogError>('components_import', spec),
  /** O que dá para fazer com uma janela só: pintar nas cores da UI ou trazer com a arte da Violet. */
  windowRebuildOptions: (path: string) => call<{ paint: boolean; copy: boolean } | NoReference>('window_rebuild_options', path),
  windowRebuild: (path: string, mode: 'paint' | 'copy') =>
    call<{ files: string[]; backup: string; open_affected: boolean }>('window_rebuild', path, mode),
  uiNews: () => call<UiNews | NoReference>('ui_news'),
  uiUpdate: (controls: string[], windows: string[]) =>
    call<{ files: string[]; controls: number; backup: string | null; open_affected: boolean }>('ui_update', controls, windows),
  pendingFiles: () => call<PendingFiles>('pending_files'),
  pendingReviewed: (file: string) => call<PendingFiles>('pending_reviewed', file),
  uiCheckRecord: () => call<void>('ui_check_record'),
  uiCheckFix: (indexes: number[]) =>
    call<{ files: string[]; backup: string | null; open_affected: boolean }>('ui_check_fix', indexes),
  dropPlan: (root: string, paths: string[]) => call<DropItem[]>('drop_plan', root, paths),
  dropApply: (root: string, paths: string[]) => call<{ files: string[]; open_affected: boolean }>('drop_apply', root, paths),
  extrasList: () => call<GameExtra[]>('extras_list'),
  extrasChoose: (key: string) => call<{ cancelled?: true; size?: string; items?: GameExtra[] }>('extras_choose', key),
  extrasSaveCopy: (key: string) => call<string | null>('extras_save_copy', key),
  extrasRemove: (key: string) => call<GameExtra[]>('extras_remove', key),
  locateGameError: (text: string) => call<GameErrorLocation>('locate_game_error', text),
  gameTextId: (path: string, windowId: string) => call<number | null>('game_text_id', path, windowId),
  textsExportInfo: () => call<{ available: boolean; has_edits: boolean; disabled: boolean }>('texts_export_info'),
  textsPickExport: () => call<string | null>('texts_pick_export'),
  textsExport: (target: string) => call<{ path: string; names: string[]; warnings: string[] }>('texts_export', target),
}

/** Tamanho legível, igual ao home.human_size do Python (para somas feitas no front). */
export function humanSize(size: number): string {
  if (size >= 1024 ** 3) return `${(size / 1024 ** 3).toFixed(1)} GB`
  if (size >= 1024 ** 2) return `${Math.round(size / 1024 ** 2)} MB`
  if (size <= 0) return '0 KB'
  return `${Math.max(1, Math.floor(size / 1024))} KB`
}
