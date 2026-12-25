// Enviar UI: login do Discord (navegador do sistema), formulário, capa gerada pelo editor (janelas
// marcadas, onde o jogo as põe; ou o cartão do kit de textos), capturas opcionais (até 4,
// regravadas no Python), aceite dos termos, progresso e "Meus envios". O formulário vive no
// rascunho (index.ts): trocar de aba ou fechar o catálogo não o perde.
import { useEffect, useState } from 'react'
import { useT } from '../i18n'
import { on } from '../bridge'
import { useShell } from '../store'
import { withProgress } from '../actions'
import { Icon } from '../ui/Icon'
import { Select } from '../ui/Select'
import { confirm, message } from '../ui/dialogs'
import {
  catalogApi,
  isError,
  type CatalogUser,
  type CoverStudioElement,
  type MySubmission,
  type PackageType,
  type SubmitForm,
  type SubmitInfo,
  type SubmitProjectOption,
  type TextSample,
} from './catalogApi'
import { discardDraft, editDraft, useCatalog, useSubmitDraft } from './index'
import type { ComponentKind } from '../project/toolsApi'
import { errorMessage, LANGUAGE_NAMES, pieceLabel, statusLabel, typeHelp, typeLabel } from './labels'
import { languageName } from './actions'
import { ICONS_ON_COVER, renderCover, renderStudioCover } from './cover'
import CoverStudio from './CoverStudio'
import { IconPairCell, useIconPairs } from './IconGrid'
import { ImageZoom, ZoomButton, type ZoomState } from './ImageZoom'
import { BottomVersionField, layoutLabel } from './BottomVersion'

const SEMVER = /^\d{1,4}\.\d{1,4}\.\d{1,4}(-[0-9A-Za-z.-]{1,20})?$/
const BASED_ON_ID = /^pkg_[a-z0-9]{6,20}$/
const BAD_NAME = /[/\\:*?"<>|]/
const COVER_MAX = 6 // janelas marcadas na capa
const SAMPLES_MAX = 5 // exemplos no manifesto (a capa mostra os 3 primeiros)
const SAMPLES_ON_COVER = 3
const ICON_PAGE = 60 // ícones listados de cada vez na escolha da capa

const sampleKey = (sample: TextSample) => `${sample.file}#${sample.id}`

function Login() {
  const t = useT()
  const [status, setStatus] = useState<'idle' | 'waiting' | 'denied' | 'error'>('idle')
  const [reason, setReason] = useState('')

  useEffect(
    () =>
      on('catalog_login', (payload) => {
        const data = payload as { status: string; user?: CatalogUser; reason?: string; error?: string }
        if (data.status === 'opened') return
        if (data.status === 'ok' && data.user) {
          const current = useCatalog.getState().state
          if (current) useCatalog.setState({ state: { ...current, logged_in: true, user: data.user } })
          setStatus('idle')
        } else if (data.status === 'denied') {
          setStatus('denied')
          setReason(data.reason ?? '')
        } else if (data.status === 'cancelled') {
          setStatus('idle')
        } else {
          setStatus('error')
          setReason(data.error ?? data.status)
        }
      }),
    [],
  )

  const denied =
    reason === 'not_in_guild'
      ? t('Sua conta precisa estar no servidor do Discord da Violet.')
      : reason === 'account_too_new'
        ? t('Sua conta do Discord é nova demais para enviar. Tente de novo em alguns dias.')
        : reason === 'banned'
          ? t('Esta conta não pode enviar ao catálogo.')
          : t('O login não foi aceito.')

  return (
    <div className="gf-catalog-login" data-testid="catalog-login">
      <Icon name="send" size={28} className="text-accent-text" />
      <h2>{t('Entre com o Discord para enviar')}</h2>
      <p>{t('Baixar e instalar não precisam de login. Para enviar, curtir e denunciar, entre com sua conta do Discord. O login abre no seu navegador; o editor não vê sua senha.')}</p>
      {status === 'waiting' ? (
        <div className="flex items-center gap-2">
          <span className="text-muted">{t('Esperando o login no navegador…')}</span>
          <button className="btn btn-ghost" onClick={() => void catalogApi.loginCancel().then(() => setStatus('idle'))}>{t('Cancelar')}</button>
        </div>
      ) : (
        <button
          className="btn btn-primary"
          data-testid="catalog-login-button"
          onClick={() => {
            setStatus('waiting')
            void catalogApi.login()
          }}
        >
          {t('Entrar com o Discord')}
        </button>
      )}
      {status === 'denied' && <div className="hint-warning">{denied}</div>}
      {status === 'error' && <div className="hint-warning">{errorMessage({ error: reason })}</div>}
    </div>
  )
}

/** Conta conectada: inicial do nome (as imagens do editor só vêm da base do catálogo) e "Sair da conta". */
function Account({ user }: { user: CatalogUser | null }) {
  const t = useT()
  const logout = async () => {
    const yes = await confirm(
      t('Sair da conta'),
      t('Sair da conta do Discord neste editor? Você continua podendo instalar pacotes; para enviar, curtir ou denunciar, entre de novo.'),
      { no: t('Cancelar'), yes: t('Sair da conta') },
    )
    if (!yes) return
    await catalogApi.logout()
    const current = useCatalog.getState().state
    if (current) useCatalog.setState({ state: { ...current, logged_in: false, user: null } })
  }
  const name = user?.name ?? ''
  return (
    <div className="gf-catalog-user">
      <span className="gf-catalog-account" data-testid="catalog-account">
        <span className="gf-catalog-avatar" aria-hidden="true">{(name.trim()[0] ?? '?').toUpperCase()}</span>
        <span>{name ? t('Conectado como {name}', { name }) : t('Conectado')}</span>
      </span>
      <button className="btn btn-ghost" onClick={() => void logout()} data-testid="catalog-logout">
        {t('Sair da conta')}
      </button>
    </div>
  )
}

function bumpPatch(version: string): string {
  const match = /^(\d+)\.(\d+)\.(\d+)/.exec((version || '').trim())
  if (!match) return '1.0.1'
  return `${match[1]}.${match[2]}.${Number(match[3]) + 1}`
}

function MySubmissions({ items }: { items: MySubmission[] | null }) {
  const t = useT()
  if (!items?.length) return null
  return (
    <section className="gf-catalog-mine">
      <h3 className="section-label">{t('Meus envios')}</h3>
      {items.map((item, index) => (
        <div key={item.submission_id ?? item.id ?? index} className="gf-catalog-row">
          <div className="min-w-0 flex-1">
            <div className="gf-catalog-name">{item.name} <span className="text-muted">{item.version}</span></div>
            {item.layout === 'bottom' && <div className="gf-catalog-meta">{layoutLabel('bottom', t)}</div>}
            {item.status === 'rejected' && item.reason && <div className="gf-catalog-meta">{t('Motivo: {reason}', { reason: item.reason })}</div>}
          </div>
          <span className={`chip ${item.status === 'rejected' ? 'chip-warning' : ''}`}>{statusLabel(item.status)}</span>
        </div>
      ))}
    </section>
  )
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="gf-catalog-field">
      <span className="gf-catalog-field-label">{label}</span>
      {children}
      {hint && <span className="gf-catalog-field-hint">{hint}</span>}
    </label>
  )
}

/** Nome sugerido de uma peça, nos 60 caracteres do catálogo. */
function pieceName(base: string, kind: ComponentKind): string {
  const suffix = ` - ${pieceLabel(kind)}`
  return base.slice(0, 60 - suffix.length).trim() + suffix
}

/** Formulário inicial a partir do projeto. */
function initialDraft(info: SubmitInfo) {
  const icons = info.icons ?? []
  const kind: PackageType =
    info.xml.length || info.dds.length ? (info.texts ? 'partial' : 'ui') : info.texts || !icons.length ? 'texts' : 'icons'
  const pub = info.published && info.published.package_id && (!info.published.type || info.published.type === kind)
    ? info.published
    : null
  const form: SubmitForm = {
    name: pub?.name ?? info.origin?.name ?? info.name,
    type: kind,
    version: pub ? bumpPatch(pub.version) : '1.0.0',
    summary: '',
    description: '',
    language: info.texts ? info.game_language : null,
    based_on: null,
    allows_derivatives: true,
    terms: false,
    package_id: pub?.package_id ?? null,
    bottom_model: info.bottom?.available && !info.bottom.paired ? info.bottom.model : null,
    ...(info.bottom?.paired ? { pair: true } : {}),
  }
  return {
    info,
    form,
    coverFiles: info.cover_default ?? [],
    partialFiles: [...info.xml, ...info.dds, ...(info.extras ?? [])],
    sampleKeys: (info.text_samples ?? []).slice(0, SAMPLES_ON_COVER).map(sampleKey),
    iconKeys: icons.slice(0, ICONS_ON_COVER),
    cover: null,
    coverMode: 'studio' as const,
    studioScene: null,
    studioElements: null,
    studioFailed: false,
  }
}

function toggle(list: string[], name: string, on: boolean): string[] {
  return on ? (list.includes(name) ? list : [...list, name]) : list.filter((item) => item !== name)
}

/** XMLs da capa: sugestões fixas no topo, depois as alteradas; marcar atualiza a miniatura. */
function CoverPicker({ info, chosen }: { info: SubmitInfo; chosen: string[] }) {
  const t = useT()
  const suggested = new Set((info.cover_suggestions ?? []).map((name) => name.toLowerCase()))
  const changed = new Set(info.xml.map((name) => name.toLowerCase()))
  const files = info.cover_files ?? []
  if (!files.length) return null
  return (
    <div className="gf-catalog-pick" data-testid="catalog-cover-files">
      <div className="section-label">{t('Janelas na capa')}</div>
      <p className="gf-catalog-field-hint">{t('Cada janela aparece onde o jogo a põe, em 1280×768. Marque até {count}.', { count: COVER_MAX })}</p>
      <ul className="gf-catalog-pick-list">
        {files.map((name) => {
          const checked = chosen.includes(name)
          return (
            <li key={name}>
              <label className="gf-catalog-check">
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={!checked && chosen.length >= COVER_MAX}
                  onChange={(event) => editDraft({ coverFiles: toggle(chosen, name, event.currentTarget.checked) })}
                />
                <span className="gf-catalog-pick-name">{name}</span>
                {changed.has(name.toLowerCase()) && <span className="chip">{t('alterada')}</span>}
                {suggested.has(name.toLowerCase()) && !changed.has(name.toLowerCase()) && <span className="chip">{t('sugestão')}</span>}
              </label>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/** Exemplos do kit de textos: marcar escolhe o que vai na capa (3 primeiros) e no catálogo (até 5). */
function SamplePicker({ info, chosen }: { info: SubmitInfo; chosen: string[] }) {
  const t = useT()
  const pool = info.text_samples ?? []
  if (!pool.length) return null
  return (
    <div className="gf-catalog-pick" data-testid="catalog-sample-picker">
      <div className="section-label">{t('Exemplos antes → depois')}</div>
      <p className="gf-catalog-field-hint">
        {t('A capa mostra os {cover} primeiros marcados; o catálogo mostra até {count} no detalhe.', { cover: SAMPLES_ON_COVER, count: SAMPLES_MAX })}
      </p>
      <ul className="gf-catalog-pick-list">
        {pool.map((sample) => {
          const key = sampleKey(sample)
          const checked = chosen.includes(key)
          return (
            <li key={key}>
              <label className="gf-catalog-check gf-catalog-sample-pick" title={sample.before ? `${sample.before}\n→ ${sample.after}` : sample.after}>
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={!checked && chosen.length >= SAMPLES_MAX}
                  onChange={(event) => editDraft({ sampleKeys: toggle(chosen, key, event.currentTarget.checked) })}
                />
                <span className="gf-catalog-pick-name">
                  <span className="text-muted">{sample.file} #{sample.id} · </span>
                  {sample.after}
                </span>
              </label>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/** Pacote de ícones: quais aparecem na capa (até 12), cada um antes → depois. */
function IconPicker({ info, chosen, projectRoot }: { info: SubmitInfo; chosen: string[]; projectRoot?: string | null }) {
  const t = useT()
  const all = info.icons ?? []
  const [limit, setLimit] = useState(ICON_PAGE)
  const shown = all.slice(0, limit)
  const pairs = useIconPairs(shown, 'project', projectRoot)
  if (!all.length) return null
  return (
    <div className="gf-catalog-pick" data-testid="catalog-icon-picker">
      <div className="section-label">{t('Ícones na capa')}</div>
      <p className="gf-catalog-field-hint">
        {t('A capa mostra o ícone oficial ao lado do novo. Marque até {count} ({chosen} marcados).', { count: ICONS_ON_COVER, chosen: chosen.length })}
      </p>
      <ul className="gf-icon-pick-list">
        {shown.map((name) => {
          const checked = chosen.includes(name)
          return (
            <li key={name}>
              <label className={`gf-icon-pick ${checked ? 'is-checked' : ''}`}>
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={!checked && chosen.length >= ICONS_ON_COVER}
                  onChange={(event) => editDraft({ iconKeys: toggle(chosen, name, event.currentTarget.checked) })}
                />
                <IconPairCell name={name} pair={pairs[name]} skill={info.icon_skills?.[name]} />
              </label>
            </li>
          )
        })}
      </ul>
      {all.length > limit && (
        <button className="btn btn-ghost h-7" onClick={() => setLimit(limit + ICON_PAGE)}>
          {t('Mostrar mais ({count})', { count: all.length - limit })}
        </button>
      )}
    </div>
  )
}

/** Kit de textos: mandar como variante de idioma de outro pacote meu (`variant_of`). */
function VariantOfField({ form, onChange }: { form: SubmitForm; onChange: (id: string | null) => void }) {
  const t = useT()
  const parents = useSubmitDraft((draft) => draft.variantParents)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (parents !== null) return
    let active = true
    void catalogApi.variantParents('texts').then((result) => {
      if (!active) return
      if (isError(result)) {
        setError(errorMessage(result))
        useSubmitDraft.setState({ variantParents: [] })
      } else useSubmitDraft.setState({ variantParents: result.items })
    })
    return () => {
      active = false
    }
  }, [parents])
  const chosen = parents?.find((parent) => parent.id === form.variant_of) ?? null
  const taken = !!chosen && !!form.language && chosen.languages.includes(form.language)
  return (
    <Field
      label={t('Variante de outro pacote meu')}
      hint={
        error ??
        (taken
          ? t('Esse pacote já tem a versão em {language}. Escolha outro idioma ou envie como nova versão dele.', { language: languageName(form.language) })
          : t('Para o mesmo kit em outro idioma: aparece junto do original no catálogo, e cada um instala no idioma do launcher.'))
      }
    >
      <Select
        value={form.variant_of ?? ''}
        onChange={(value) => onChange(value || null)}
        testId="catalog-variant-of"
        label={t('Variante de outro pacote meu')}
        options={[
          { value: '', label: parents === null ? t('Carregando…') : t('Não: é um pacote novo') },
          ...(parents ?? []).map((parent) => ({
            value: parent.id,
            label: `${parent.name} (${parent.languages.join(' · ') || '—'})`,
          })),
        ]}
      />
    </Field>
  )
}

/** Ajuste parcial: quais arquivos alterados vão no pacote. */
function PartialFiles({ info, chosen }: { info: SubmitInfo; chosen: string[] }) {
  const t = useT()
  const all = [...info.xml, ...info.dds, ...(info.extras ?? [])]
  return (
    <details className="gf-catalog-files gf-catalog-partial" open data-testid="catalog-partial-files">
      <summary>{t('Arquivos que vão no pacote ({chosen} de {total})', { chosen: chosen.length, total: all.length })}</summary>
      <div className="flex gap-2 py-1">
        <button className="btn btn-ghost h-7" onClick={() => editDraft({ partialFiles: all })}>{t('Marcar todos')}</button>
        <button className="btn btn-ghost h-7" onClick={() => editDraft({ partialFiles: [] })}>{t('Nenhum')}</button>
      </div>
      <ul className="gf-catalog-pick-list">
        {all.map((name) => (
          <li key={name}>
            <label className="gf-catalog-check">
              <input
                type="checkbox"
                checked={chosen.includes(name)}
                onChange={(event) => editDraft({ partialFiles: toggle(chosen, name, event.currentTarget.checked) })}
              />
              <span className="gf-catalog-pick-name">{name}</span>
            </label>
          </li>
        ))}
      </ul>
    </details>
  )
}

export default function SubmitTab() {
  const t = useT()
  const state = useCatalog((store) => store.state)
  const project = useShell((store) => store.shell?.project ?? null)
  const openProjectRoot = project?.root ?? null
  const draft = useSubmitDraft()
  const { info, form, shots, coverFiles, partialFiles, sampleKeys, iconKeys, cover, coverMode, studioScene, studioElements, studioFailed, customCover } = draft
  const coverPreview = customCover?.preview ?? cover
  const coverPayload = customCover ? `custom:${customCover.token}` : cover
  const [projects, setProjects] = useState<SubmitProjectOption[]>([])
  const [selectedRoot, setSelectedRoot] = useState<string | null>(() => draft.root ?? openProjectRoot)
  const [zoom, setZoom] = useState<ZoomState | null>(null)
  const [studioOpen, setStudioOpen] = useState(false)
  const [infoError, setInfoError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [myItems, setMyItems] = useState<MySubmission[] | null>(null)
  const kind = form?.type ?? null
  const useStudio = kind === 'ui' && coverMode === 'studio' && !studioFailed
  const activeRoot = selectedRoot ?? openProjectRoot
  const targetRoot = activeRoot && activeRoot !== openProjectRoot ? activeRoot : undefined

  useEffect(() => {
    if (!state?.logged_in) {
      setMyItems(null)
      return
    }
    let active = true
    void catalogApi.myPackages().then((result) => {
      if (active) setMyItems(isError(result) ? [] : result.items)
    })
    return () => {
      active = false
    }
  }, [state?.logged_in, refresh])

  // Carrega a lista de projetos da pasta de projetos para permitir enviar sem abrir o projeto.
  useEffect(() => {
    if (!state?.logged_in || !catalogApi.submitProjects) return
    let active = true
    void catalogApi.submitProjects().then((list) => {
      if (!active || !Array.isArray(list)) return
      setProjects(list)
      setSelectedRoot((current) => {
        if (current && (list.some((item) => item.root === current) || current === openProjectRoot)) return current
        return openProjectRoot ?? list[0]?.root ?? null
      })
    })
    return () => {
      active = false
    }
  }, [state?.logged_in, openProjectRoot])

  // Se o projeto aberto mudar e nenhum outro estiver selecionado, acompanha.
  useEffect(() => {
    setSelectedRoot((current) => current ?? openProjectRoot)
  }, [openProjectRoot])

  // Rascunho de outro projeto não serve: recomeça. Do mesmo projeto, fica como estava.
  useEffect(() => {
    if (!state?.logged_in || !activeRoot) return
    const current = useSubmitDraft.getState()
    if (current.root === activeRoot && current.info) return
    if (current.root !== activeRoot) discardDraft()
    let active = true
    void (targetRoot ? catalogApi.submitInfo(targetRoot) : catalogApi.submitInfo()).then((result) => {
      if (!active) return
      if (isError(result)) {
        setInfoError(errorMessage(result))
        return
      }
      setInfoError(null)
      useSubmitDraft.setState({ root: activeRoot, shots: [], dirty: false, ...initialDraft(result) })
    })
    return () => {
      active = false
    }
  }, [state?.logged_in, activeRoot, targetRoot, refresh])

  const changeProject = async (nextRoot: string) => {
    if (!nextRoot || nextRoot === activeRoot) return
    if (useSubmitDraft.getState().dirty) {
      const ok = await confirm(
        t('Trocar de projeto?'),
        t('Você já preencheu parte do envio atual. Trocar de projeto descarta esse rascunho.'),
        { no: t('Continuar editando'), yes: t('Trocar') },
      )
      if (!ok) return
    }
    setError(null)
    setInfoError(null)
    setStudioOpen(false)
    discardDraft()
    setSelectedRoot(nextRoot)
  }

  // Carrega a cena da capa automática para UI completa; se falhar, volta sozinho ao modo de janelas.
  useEffect(() => {
    if (!info || !form || form.type !== 'ui' || coverMode !== 'studio' || studioFailed || studioScene) return
    if (typeof catalogApi.coverStudio !== 'function') {
      useSubmitDraft.setState({ studioFailed: true, coverMode: 'scenes' })
      return
    }
    let active = true
    const req = targetRoot ? catalogApi.coverStudio(targetRoot) : catalogApi.coverStudio()
    void Promise.resolve(req)
      .then((result) => {
        if (!active) return
        if (!result || isError(result) || !Array.isArray(result.elements) || !result.elements.length) {
          useSubmitDraft.setState({ studioFailed: true, coverMode: 'scenes' })
          return
        }
        useSubmitDraft.setState({ studioScene: result })
      })
      .catch(() => {
        if (active) useSubmitDraft.setState({ studioFailed: true, coverMode: 'scenes' })
      })
    return () => {
      active = false
    }
  }, [info, form, coverMode, studioFailed, studioScene, targetRoot])

  // A capa gerada pelo editor (capa automática para UI completa, seletor de janelas, cartão de textos ou grade de ícones).
  const samples = (info?.text_samples ?? []).filter((sample) => sampleKeys.includes(sampleKey(sample)))
  samples.sort((a, b) => sampleKeys.indexOf(sampleKey(a)) - sampleKeys.indexOf(sampleKey(b)))
  const studioKey = useStudio && studioScene
    ? (studioElements ?? studioScene.elements).map((item) => `${item.id}:${item.x},${item.y},${item.visible ? 1 : 0}`).join('|')
    : ''
  const coverKey =
    kind === 'texts'
      ? `texts|${form?.name}|${form?.language}|${sampleKeys.join(',')}`
      : kind === 'icons'
        ? `icons|${form?.name}|${iconKeys.join(',')}`
        : kind === 'component'
        ? `component|${form?.component}`
        : useStudio
          ? `studio|${studioScene ? studioKey : 'loading'}`
          : `ui|${coverFiles.join(',')}`
  useEffect(() => {
    if (!info || !form) return
    if (useStudio && !studioScene) return
    let active = true
    const texts = form.type === 'texts'
    const icons = form.type === 'icons'
    const piece = form.type === 'component' ? form.component : null
    const name = form.name.trim() || info.name
    // No kit e nos ícones, o nome aparece na capa: enquanto digita, espera um respiro antes de redesenhar.
    const timer = window.setTimeout(() => {
      const job = texts
        ? renderCover([], { name, language: form.language, files: info.text_files ?? {}, samples: samples.slice(0, SAMPLES_ON_COVER) })
        : icons
          ? (targetRoot ? catalogApi.iconImages(iconKeys, 'project', targetRoot) : catalogApi.iconImages(iconKeys, 'project')).then((pairs) => {
              const byName = new Map(pairs.map((pair) => [pair.name, { ...pair, skill: pair.skill ?? info.icon_skills?.[pair.name] ?? null }]))
              const ordered = iconKeys.flatMap((key) => (byName.has(key) ? [byName.get(key)!] : []))
              return renderCover([], null, { name, count: info.icons?.length ?? 0, pairs: ordered })
            })
          : piece
            ? catalogApi.componentCover(piece, targetRoot ?? null).then((result) => {
                if (isError(result)) throw new Error(result.error)
                return result.image
              })
          : useStudio && studioScene
            ? renderStudioCover(studioScene, studioElements ?? studioScene.elements)
            : (targetRoot ? catalogApi.coverScenes(coverFiles, targetRoot) : catalogApi.coverScenes(coverFiles)).then((scenes) => renderCover(scenes, null))
      void job
        .then((url) => active && useSubmitDraft.setState({ cover: url }))
        .catch(() => {
          if (!active) return
          if (useStudio) useSubmitDraft.setState({ studioFailed: true, coverMode: 'scenes', cover: null })
          else useSubmitDraft.setState({ cover: null })
        })
    }, texts || icons ? 250 : 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [info, coverKey, targetRoot])

  if (!state) return null
  if (!state.logged_in) return <Login />
  const projectPicker = projects.length > 0 ? (
    <Field label={t('Projeto')}>
      <Select
        value={activeRoot ?? ''}
        onChange={(value) => void changeProject(value)}
        testId="catalog-submit-project"
        label={t('Projeto para enviar')}
        options={projects.map((item) => ({
          value: item.root,
          label: item.current ? t('{name} (aberto)', { name: item.name }) : item.name,
        }))}
      />
    </Field>
  ) : null
  const header = (
    <>
      <Account user={state.user} />
      {projectPicker}
    </>
  )

  if (!activeRoot) {
    return (
      <div className="gf-catalog-submit">
        {header}
        <div className="gf-catalog-empty">{t('Abra o projeto da UI que você quer enviar.')}</div>
        <MySubmissions items={myItems} />
      </div>
    )
  }
  if (infoError) return <div className="gf-catalog-submit">{header}<div className="hint-warning">{infoError}</div></div>
  if (!info || !form) return <div className="gf-catalog-submit">{header}<div className="gf-catalog-empty">{t('Carregando…')}</div></div>

  const set = <K extends keyof SubmitForm>(key: K, value: SubmitForm[K]) => editDraft({ form: { ...form, [key]: value } })
  const partial = form.type === 'partial'
  const iconsKind = form.type === 'icons'
  const componentKind = form.type === 'component'
  const noUi = form.type === 'texts' || iconsKind || componentKind
  const shipXml = noUi ? [] : partial ? info.xml.filter((name) => partialFiles.includes(name)) : info.xml
  const shipDds = noUi ? [] : partial ? info.dds.filter((name) => partialFiles.includes(name)) : info.dds
  const extras = info.extras ?? []
  const shipExtras = noUi ? [] : partial ? extras.filter((name) => partialFiles.includes(name)) : extras
  const shipTexts = form.type === 'ui' || iconsKind || componentKind ? 0 : info.texts
  const shipIcons = iconsKind ? (info.icons?.length ?? 0) : 0
  const problems: string[] = []
  if (form.name.trim().length < 2 || form.name.length > 60 || BAD_NAME.test(form.name)) problems.push(t('Nome de 2 a 60 letras, sem / \\ : * ? " < > |'))
  if (!SEMVER.test(form.version)) problems.push(t('Versão no formato 1.0.0'))
  if (form.summary.length > 200) problems.push(t('Resumo com até 200 letras'))
  if (form.description.length > 4000) problems.push(t('Descrição com até 4000 letras'))
  if (form.based_on && !BASED_ON_ID.test(form.based_on)) problems.push(t('ID de "Baseada em" inválido (use pkg_...).'))
  if (form.type === 'texts' && !form.language) problems.push(t('Escolha o idioma do kit de textos.'))
  if (form.type === 'texts' && !info.texts) problems.push(t('O projeto não tem textos editados.'))
  const variantOf = form.type === 'texts' && !form.package_id ? (form.variant_of ?? null) : null
  const variantParent = variantOf ? draft.variantParents?.find((parent) => parent.id === variantOf) : null
  if (variantParent && form.language && variantParent.languages.includes(form.language)) {
    problems.push(t('Esse pacote já tem a versão em {language}.', { language: languageName(form.language) }))
  }
  if (iconsKind && !shipIcons) problems.push(t('Nenhum ícone de skill do projeto difere do oficial (pasta ui/skillicon).'))
  else if (!noUi && !info.xml.length && !info.dds.length && !(partial && extras.length)) problems.push(t('Nada do projeto difere da UI oficial: não há o que enviar.'))
  else if (partial && !shipXml.length && !shipDds.length && !shipExtras.length && !shipTexts) problems.push(t('Marque pelo menos um arquivo para o ajuste parcial.'))
  if (!coverPayload) problems.push(t('Gerando a capa…'))

  const pickCover = async () => {
    const result = await catalogApi.pickCover()
    if (!result) return
    if (isError(result)) {
      setError(errorMessage(result))
      return
    }
    const previous = useSubmitDraft.getState().customCover
    if (previous) void catalogApi.removeCover?.(previous.token)
    editDraft({ customCover: result })
  }

  const resetCover = () => {
    const previous = useSubmitDraft.getState().customCover
    if (previous) void catalogApi.removeCover?.(previous.token)
    editDraft({ customCover: null })
  }

  const pick = async () => {
    const result = await catalogApi.pickScreenshot()
    if (!result) return
    if (isError(result)) setError(errorMessage(result))
    else editDraft({ shots: [...useSubmitDraft.getState().shots, result] })
  }

  const send = async () => {
    if (!coverPayload || problems.length || !form.terms) return
    setError(null)
    const pool = info.text_samples ?? []
    // Exemplos do manifesto: os marcados (kit) ou os primeiros do projeto (ajuste com textos).
    const chosen = form.type === 'texts' ? samples : form.type === 'partial' ? pool : []
    const payload: SubmitForm = {
      ...form,
      ...(iconsKind || componentKind ? { language: null } : {}),
      component: componentKind ? form.component : null,
      ...(partial ? { files: [...shipXml, ...shipDds] } : {}),
      variant_of: variantOf,
      samples: chosen.slice(0, SAMPLES_MAX),
    }
    let result
    try {
      result = await withProgress(t('Enviando ao catálogo…'), () =>
        targetRoot
          ? catalogApi.submit(payload, coverPayload, shots.map((shot) => shot.token), targetRoot)
          : catalogApi.submit(payload, coverPayload, shots.map((shot) => shot.token)),
      )
    } catch (reason) {
      setError(String(reason))
      return
    }
    if (isError(result)) {
      setError(errorMessage(result))
      return
    }
    // Enviado: o rascunho é limpo (as capturas e a capa já saíram da memória do Python).
    useSubmitDraft.setState({ shots: [], customCover: null })
    discardDraft()
    setRefresh(refresh + 1)
    await message(
      'info',
      t('Enviado para revisão'),
      t('"{name}" entrou na fila de revisão. Nada fica público antes de ser aprovado; você vê o resultado em Meus envios.', { name: form.name }),
    )
    if (result.bottom_error) {
      await message(
        'warning',
        t('A versão com HP e MP embaixo não foi enviada'),
        t('A UI principal foi enviada normalmente. Para tentar de novo, envie as duas juntas na próxima versão.\n\n{error}', {
          error: errorMessage(result.bottom_error),
        }),
      )
    }
  }

  const updateCandidates = (() => {
    const seen = new Set<string>()
    const list: Array<{ id: string; name: string; version: string }> = []
    const add = (id: string | null | undefined, name: string | null | undefined, version: string | null | undefined) => {
      if (!id || seen.has(id)) return
      seen.add(id)
      list.push({ id, name: name || id, version: version || '1.0.0' })
    }
    for (const item of myItems ?? []) {
      if (!item.id || item.status !== 'approved' || item.package_status === 'removed' || item.layout) continue
      if (item.type && item.type !== form.type) continue
      add(item.id, item.name, item.version)
    }
    if (info.published?.package_id && (!info.published.type || info.published.type === form.type)) {
      add(info.published.package_id, info.published.name, info.published.version)
    }
    if (info.origin?.package_id && form.type !== 'component' && info.bottom?.layout !== 'bottom') {
      add(info.origin.package_id, info.origin.name, info.origin.version)
    }
    return list
  })()
  const chosenUpdate = updateCandidates.find((item) => item.id === form.package_id) ?? null
  const chooseUpdate = (id: string) => {
    if (!id) {
      editDraft({ form: { ...form, package_id: null } })
      return
    }
    const target = updateCandidates.find((item) => item.id === id)
    const nextVersion = target && form.version === target.version ? bumpPatch(target.version) : form.version
    editDraft({ form: { ...form, package_id: id, variant_of: null, version: nextVersion } })
  }

  /** O nome sugerido acompanha a peça enquanto a pessoa não escreve o dela. */
  const changeType = (type: PackageType, component: ComponentKind | null = info.components?.[0] ?? null) => {
    const base = info.published?.name ?? info.origin?.name ?? info.name
    const suggested = [base, ...(info.components ?? []).map((kind) => pieceName(base, kind))]
    const name = type === 'component' && component ? pieceName(base, component) : base
    const mine = info.published && (!info.published.type || info.published.type === type) ? info.published : null
    editDraft({
      cover: null,
      form: {
        ...form,
        type,
        component: type === 'component' ? component : null,
        name: suggested.includes(form.name) ? name : form.name,
        // O pacote escolhido em "Nova versão" é de outro tipo: o servidor recusaria.
        ...(type === form.type ? {} : { package_id: mine?.package_id ?? null, version: mine ? bumpPatch(mine.version) : '1.0.0' }),
      },
    })
  }

  return (
    <div className="gf-catalog-submit" data-testid="catalog-submit">
      {header}
      <div className="gf-catalog-submit-layout">
        <div className="gf-catalog-form">
          <Field label={t('Nome')}>
            <input className="field" value={form.name} maxLength={60} onChange={(event) => set('name', event.currentTarget.value)} />
          </Field>
          <div className="gf-catalog-form-row">
            <Field label={t('Tipo')}>
              <Select
                value={form.type}
                onChange={(value) => changeType(value as PackageType)}
                testId="catalog-type"
                label={t('Tipo')}
                options={[
                  { value: 'ui', label: typeLabel('ui'), disabled: !info.xml.length && !info.dds.length },
                  { value: 'partial', label: typeLabel('partial'), disabled: !info.xml.length && !info.dds.length && !extras.length },
                  { value: 'component', label: typeLabel('component'), disabled: !info.components?.length },
                  { value: 'texts', label: typeLabel('texts'), disabled: !info.texts },
                  { value: 'icons', label: typeLabel('icons'), disabled: !info.icons?.length },
                ]}
              />
            </Field>
            <Field label={t('Versão')}>
              <input className="field" value={form.version} onChange={(event) => set('version', event.currentTarget.value.trim())} />
            </Field>
            {componentKind && (
              <Field label={t('Peça')}>
                <Select
                  value={form.component ?? ''}
                  onChange={(value) => changeType('component', value as ComponentKind)}
                  testId="catalog-component"
                  label={t('Peça')}
                  options={(info.components ?? []).map((kind) => ({ value: kind, label: pieceLabel(kind) }))}
                />
              </Field>
            )}
            {!iconsKind && !componentKind && (
              <Field label={t('Idioma')} hint={form.type === 'texts' ? t('Obrigatório em kit de textos') : t('Só se tiver texto nos XML ou DDS')}>
                <Select
                  value={form.language ?? ''}
                  onChange={(value) => set('language', value || null)}
                  options={[{ value: '', label: t('Nenhum') }, ...Object.entries(LANGUAGE_NAMES).map(([value, label]) => ({ value, label }))]}
                />
              </Field>
            )}
          </div>
          <p className="gf-catalog-type-help" data-testid="catalog-type-help">
            <strong>{typeLabel(form.type)}:</strong> {typeHelp(form.type)}
          </p>
          <Field label={t('Resumo')} hint={`${form.summary.length}/200`}>
            <input className="field" value={form.summary} maxLength={200} onChange={(event) => set('summary', event.currentTarget.value)} />
          </Field>
          <Field label={t('Descrição')} hint={t('Texto simples: links e formatação aparecem como texto.')}>
            <textarea className="field gf-catalog-textarea" value={form.description} maxLength={4000} onChange={(event) => set('description', event.currentTarget.value)} />
          </Field>
          <div className="gf-catalog-form-row">
            <Field label={t('Baseada em (ID do pacote, opcional)')}>
              <input className="field" value={form.based_on ?? ''} placeholder="pkg_…" onChange={(event) => set('based_on', event.currentTarget.value.trim() || null)} />
            </Field>
            {updateCandidates.length > 0 && (
              <Field
                label={t('Nova versão de um pacote seu')}
                hint={chosenUpdate
                  ? t('A versão atual ({version}) continua no ar até a nova ser aprovada; quem já instalou vê o aviso de atualização.', { version: chosenUpdate.version })
                  : undefined}
              >
                <Select
                  value={form.package_id ?? ''}
                  onChange={chooseUpdate}
                  testId="catalog-update-of"
                  label={t('Nova versão de um pacote seu')}
                  options={[
                    { value: '', label: t('Não: é um pacote novo') },
                    ...updateCandidates.map((item) => ({
                      value: item.id,
                      label: `${item.name} (v${item.version})`,
                    })),
                  ]}
                />
              </Field>
            )}
          </div>
          {form.type === 'texts' && !form.package_id && (
            <VariantOfField form={form} onChange={(id) => set('variant_of', id)} />
          )}
          {form.type === 'ui' && info.bottom?.paired && (
            <div className="gf-catalog-bottom" data-testid="catalog-pair">
              <label className="gf-catalog-check">
                <input type="checkbox" checked={!!form.pair} onChange={(event) => set('pair', event.currentTarget.checked)} data-testid="catalog-pair-toggle" />
                {t('Enviar as duas versões: HP e MP em cima e embaixo')}
              </label>
              <p className="gf-catalog-field-hint">{t('O projeto tem as duas placas. No catálogo é uma UI só, e quem baixa escolhe onde ficam HP e MP.')}</p>
            </div>
          )}
          {form.type === 'ui' && info.bottom?.available && !info.bottom.paired && (
            <BottomVersionField model={form.bottom_model ?? null} projectRoot={targetRoot ?? null} onChange={(model) => set('bottom_model', model)} />
          )}
          <label className="gf-catalog-check">
            <input type="checkbox" checked={form.allows_derivatives} onChange={(event) => set('allows_derivatives', event.currentTarget.checked)} />
            {componentKind
              ? t('Permitir que outras pessoas publiquem UIs com esta peça')
              : t('Permitir que outras pessoas usem peças desta UI e publiquem UIs baseadas nela')}
          </label>
          <div className="gf-catalog-summary-box" data-testid="catalog-summary-box">
            {componentKind
              ? t('Vai no pacote: só esta janela e os pedaços de textura que ela usa. O resto da UI fica de fora.')
              : iconsKind
              ? t('Vai no pacote: {count} ícones de skill (só os que diferem do oficial). XML, texturas e textos ficam de fora.', { count: shipIcons })
              : t('Vai no pacote: {xml} XML, {dds} texturas, {texts} textos (só o que difere do oficial).', {
                  xml: shipXml.length,
                  dds: shipDds.length,
                  texts: shipTexts,
                })}
            {shipExtras.length > 0 && (
              <div>{t('Vão junto {count} imagens fora da UI (números de dano, balões dos sprites).', { count: shipExtras.length })}</div>
            )}
            {info.skipped.length > 0 && !noUi && (
              <div className="text-warning">
                {t('Ficam de fora (o formato não leva subpastas nem outros tipos): {items}', { items: info.skipped.slice(0, 6).join(', ') })}
              </div>
            )}
          </div>
          {partial && <PartialFiles info={info} chosen={partialFiles} />}
        </div>
        <div className="gf-catalog-media-side">
          <div className="section-label">
            {customCover
              ? t('Capa (imagem escolhida)')
              : useStudio
                ? t('Capa automática')
                : t('Capa (gerada pelo editor)')}
          </div>
          {form.type === 'ui' && (
            <div className="gf-catalog-cover-modes" role="group" aria-label={t('Modo da capa')} data-testid="catalog-cover-modes">
              {!studioFailed && (
                <button
                  type="button"
                  className={`gf-catalog-pill ${!customCover && coverMode === 'studio' ? 'is-active' : ''}`}
                  aria-pressed={!customCover && coverMode === 'studio'}
                  onClick={() => {
                    const previous = useSubmitDraft.getState().customCover
                    if (previous) void catalogApi.removeCover?.(previous.token)
                    editDraft({ customCover: null, coverMode: 'studio' })
                  }}
                  data-testid="catalog-cover-mode-studio"
                >
                  {t('Capa automática')}
                </button>
              )}
              <button
                type="button"
                className={`gf-catalog-pill ${!customCover && !useStudio ? 'is-active' : ''}`}
                aria-pressed={!customCover && !useStudio}
                onClick={() => {
                  const previous = useSubmitDraft.getState().customCover
                  if (previous) void catalogApi.removeCover?.(previous.token)
                  editDraft({ customCover: null, coverMode: 'scenes' })
                }}
                data-testid="catalog-cover-mode-scenes"
              >
                {t('Escolher janelas')}
              </button>
              <button
                type="button"
                className={`gf-catalog-pill ${customCover ? 'is-active' : ''}`}
                aria-pressed={!!customCover}
                onClick={() => void pickCover()}
                data-testid="catalog-pick-cover"
              >
                {t('Escolher imagem…')}
              </button>
            </div>
          )}
          <div className="gf-catalog-cover-preview" data-testid="catalog-cover-preview">
            {coverPreview ? (
              <ZoomButton label={t('Capa')} testId="catalog-cover-zoom" onOpen={() => setZoom({ images: [{ src: coverPreview, alt: t('Capa') }], index: 0 })}>
                <img src={coverPreview} alt={t('Capa')} />
              </ZoomButton>
            ) : (
              <span className="text-muted">{t('Gerando a capa…')}</span>
            )}
          </div>
          <div className="gf-catalog-cover-actions">
            {form.type === 'ui' && !customCover && useStudio && (
              <button
                type="button"
                className="btn h-7"
                disabled={!studioScene}
                onClick={() => setStudioOpen(true)}
                data-testid="catalog-edit-cover"
              >
                <Icon name="layout" size={14} />
                {t('Editar capa')}
              </button>
            )}
            {form.type !== 'ui' && (
              <button className="btn btn-ghost h-7" onClick={() => void pickCover()} data-testid="catalog-pick-cover">
                <Icon name="image" size={14} />
                {t('Escolher imagem…')}
              </button>
            )}
            {customCover && (
              <button className="btn btn-ghost h-7" onClick={resetCover} data-testid="catalog-reset-cover">
                {t('Usar capa gerada')}
              </button>
            )}
          </div>
          {customCover && (
            <p className="gf-catalog-field-hint">
              {t('Reduzida e regravada antes de enviar (sem dados escondidos). Passa pela revisão.')}
            </p>
          )}
          {studioOpen && studioScene && (
            <CoverStudio
              scene={studioScene}
              initialElements={studioElements ?? studioScene.elements}
              onClose={() => setStudioOpen(false)}
              onApply={(nextElements: CoverStudioElement[]) => {
                editDraft({ studioElements: nextElements })
                setStudioOpen(false)
              }}
            />
          )}
          {zoom && <ImageZoom zoom={zoom} onClose={() => setZoom(null)} />}
          {form.type === 'texts' ? (
            <SamplePicker info={info} chosen={sampleKeys} />
          ) : iconsKind ? (
            <IconPicker info={info} chosen={iconKeys} projectRoot={targetRoot} />
          ) : !componentKind && (!useStudio || form.type !== 'ui') ? (
            <CoverPicker info={info} chosen={coverFiles} />
          ) : null}
          <div className="section-label">{t('Capturas (opcional, até 4)')}</div>
          <div className="gf-catalog-shots-edit">
            {shots.map((shot, index) => (
              <div key={shot.token} className="gf-catalog-shot-edit">
                <ZoomButton
                  label={shot.name}
                  testId="catalog-shot-zoom"
                  onOpen={() =>
                    setZoom({
                      images: shots.map((item) => ({ src: item.thumb, alt: item.name, load: () => catalogApi.screenshotImage(item.token) })),
                      index,
                    })
                  }
                >
                  <img src={shot.thumb} alt={shot.name} />
                </ZoomButton>
                <button
                  className="icon-button h-6 w-6"
                  title={t('Remover')}
                  aria-label={t('Remover')}
                  onClick={() => {
                    void catalogApi.removeScreenshot(shot.token)
                    editDraft({ shots: shots.filter((item) => item.token !== shot.token) })
                  }}
                >
                  <Icon name="x" size={12} />
                </button>
              </div>
            ))}
            {shots.length < 4 && (
              <button className="gf-catalog-shot-add" onClick={() => void pick()}>
                <Icon name="image" size={18} />
                {t('Adicionar')}
              </button>
            )}
          </div>
          <p className="gf-catalog-field-hint">{t('As capturas são reduzidas e regravadas antes de enviar (sem dados escondidos). Passam pela revisão como a capa.')}</p>
        </div>
      </div>
      <div className="gf-catalog-terms">
        <p>
          {t('Só entra o que poderia aparecer no próprio jogo. Arte de fã de personagens conhecidos pode. É proibido: enviar a UI de outra pessoa sem permissão; nudez ou conteúdo sexual; violência gráfica, ódio ou ofensa; golpes e propaganda; dados pessoais de alguém.')}
        </p>
        <label className="gf-catalog-check">
          <input type="checkbox" checked={form.terms} onChange={(event) => set('terms', event.currentTarget.checked)} data-testid="catalog-terms" />
          {t('Li e aceito os termos de envio. A UI é minha ou tenho permissão para publicá-la.')}
        </label>
      </div>
      {problems.length > 0 && <ul className="gf-catalog-problems">{problems.map((problem) => <li key={problem}>{problem}</li>)}</ul>}
      {error && <div className="hint-warning gf-catalog-error" role="alert">{error}</div>}
      <div className="gf-catalog-submit-actions">
        <button className="btn btn-primary" disabled={problems.length > 0 || !form.terms} onClick={() => void send()} data-testid="catalog-send">
          <Icon name="send" size={14} />
          {t('Enviar para revisão')}
        </button>
      </div>
      <MySubmissions items={myItems} />
    </div>
  )
}
