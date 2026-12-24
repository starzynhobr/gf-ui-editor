// Lista do Explorar guardada enquanto o editor está aberto: fechar o catálogo, trocar de aba ou
// voltar de uma UI mostra na hora o que já veio. Só pergunta de novo ao servidor depois de
// FRESH_MS ou quando algo feito aqui muda a lista (instalar, curtir, moderar).
import type { PackageSummary } from './catalogApi'

const FRESH_MS = 5 * 60_000

export interface ExplorePage {
  items: PackageSummary[]
  next: string | null
}

const pages = new Map<string, ExplorePage & { at: number }>()
let generation = 0

export function cachedExplore(lang: string | undefined): (ExplorePage & { fresh: boolean }) | null {
  const page = pages.get(lang ?? '')
  return page ? { items: page.items, next: page.next, fresh: Date.now() - page.at < FRESH_MS } : null
}

/** Marca o começo de um pedido: se algo mudar no meio, a resposta já entra como velha. */
export function exploreGeneration(): number {
  return generation
}

export function keepExplore(lang: string | undefined, page: ExplorePage, startedAt: number): void {
  pages.set(lang ?? '', { items: page.items, next: page.next, at: startedAt === generation ? Date.now() : 0 })
}

/** A próxima abertura mostra a lista guardada e atualiza por trás. */
export function expireExplore(): void {
  generation += 1
  for (const page of pages.values()) page.at = 0
}

export function clearExplore(): void {
  pages.clear()
}
