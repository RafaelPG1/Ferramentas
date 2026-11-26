import {AppError} from '@shared/errors'
import {parseVideoUrl} from '@shared/schemas'
import type {VideoView} from '@shared/types'

const MAX_CANDIDATES = 5

// Iframes que nunca são o vídeo (anúncios, métricas, widgets sociais).
const IGNORED_HOST_PARTS = ['doubleclick.', 'googletagmanager.', 'googlesyndication.', 'google-analytics.', 'facebook.com', 'twitter.com', 'disqus.', 'recaptcha', 'adsterra', 'popads', 'histats.']

export function isPrivateHost(hostname: string): boolean {
	const h = hostname.toLowerCase().replace(/^\[|\]$/g, '')
	if (h === 'localhost' || h.endsWith('.localhost') || h.endsWith('.local') || h.endsWith('.internal')) return true
	if (h === '::1' || h.startsWith('fe80:') || h.startsWith('fc') || h.startsWith('fd')) return h.includes(':')
	const m = /^(\d+)\.(\d+)\.(\d+)\.(\d+)$/.exec(h)
	if (!m) return false
	const a = Number(m[1])
	const b = Number(m[2])
	return a === 10 || a === 127 || a === 0 || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168)
}

const decode = (s: string): string => s.replace(/&amp;/gi, '&').replace(/&quot;/gi, '"').replace(/&#0*39;|&apos;/gi, "'").replace(/&lt;/gi, '<').replace(/&gt;/gi, '>')

/** URLs de `<iframe src|data-src>` do HTML original, absolutas, http(s), sem hosts privados/anúncios, sem repetidos. */
export function findEmbedCandidates(html: string, pageUrl: string): string[] {
	const out: string[] = []
	for (const tag of html.match(/<iframe\b[^>]*>/gi) ?? []) {
		const attr = /\b(?:data-src|src)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/i.exec(tag)
		const raw = decode((attr?.[1] ?? attr?.[2] ?? attr?.[3] ?? '').trim())
		if (!raw || /^(about:|javascript:|data:|blob:)/i.test(raw)) continue
		let abs: string
		try {
			abs = new URL(raw, pageUrl).toString()
		} catch {
			continue
		}
		const clean = parseVideoUrl(abs)
		if (!clean) continue
		const host = new URL(clean).hostname
		if (isPrivateHost(host) || IGNORED_HOST_PARTS.some(part => host.includes(part))) continue
		if (!out.includes(clean)) out.push(clean)
		if (out.length >= MAX_CANDIDATES) break
	}
	return out
}

export function extractPageTitle(html: string): string | undefined {
	const og = /<meta\b[^>]*property\s*=\s*["']og:title["'][^>]*content\s*=\s*["']([^"']*)["']/i.exec(html) ?? /<meta\b[^>]*content\s*=\s*["']([^"']*)["'][^>]*property\s*=\s*["']og:title["']/i.exec(html)
	const title = og?.[1] ?? /<title[^>]*>([^<]*)<\/title>/i.exec(html)?.[1]
	const text = title ? decode(title).replace(/\s+/g, ' ').trim() : ''
	return text ? text.slice(0, 200) : undefined
}

export type FetchPage = (url: string) => Promise<string>

const MAX_PAGE_BYTES = 2 * 1024 * 1024

const PAGE_HEADERS = {'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36', accept: 'text/html,application/xhtml+xml'}
const MAX_PAGE_REDIRECTS = 5

/**
 * Baixa o HTML de UMA página (a que o usuário colou). Só http(s), sem cookies, com limite de tamanho e tempo.
 * Redirecionamentos são seguidos UM A UM e cada destino é conferido ANTES de ser requisitado: um redirecionamento
 * para endereço interno (localhost, 10.x, 192.168.x...) nunca chega a ser acessado. Limite: não resolve DNS, então um
 * nome público que aponte para um IP interno não é detectado.
 */
export function makeFetchPageText(fetchImpl: typeof fetch = fetch): FetchPage {
	return async url => {
		const first = parseVideoUrl(url)
		if (!first) throw new AppError('invalid_url', 'Endereço inválido.')
		let current: string = first
		for (let hop = 0; hop <= MAX_PAGE_REDIRECTS; hop++) {
			if (isPrivateHost(new URL(current).hostname)) throw new AppError('invalid_url', 'Endereço interno bloqueado.')
			const response = await fetchImpl(current, {redirect: 'manual', signal: AbortSignal.timeout(20_000), headers: PAGE_HEADERS})
			if (response.status >= 300 && response.status < 400) {
				const location = response.headers.get('location')
				const next: string | null = location ? parseVideoUrl(new URL(location, current).toString()) : null
				if (!next) throw new AppError('invalid_url', 'Redirecionamento inválido ou bloqueado.')
				current = next
				continue
			}
			if (!response.ok) throw new AppError('page_failed', `A página respondeu HTTP ${response.status}.`)
			const reader = response.body?.getReader()
			if (!reader) return ''
			const chunks: Uint8Array[] = []
			let size = 0
			for (;;) {
				const {done, value} = await reader.read()
				if (done) break
				size += value.byteLength
				if (size > MAX_PAGE_BYTES) {
					await reader.cancel()
					break
				}
				chunks.push(value)
			}
			return new TextDecoder('utf-8').decode(Buffer.concat(chunks))
		}
		throw new AppError('page_failed', 'Redirecionamentos demais.')
	}
}

export const fetchPageText: FetchPage = makeFetchPageText()

export interface ProbeOpts {
	referer?: string | undefined
	impersonate?: boolean | undefined
}

export type ProbeFn = (url: string, opts: ProbeOpts) => Promise<VideoView>

/**
 * Tenta o link como veio. Só se o yt-dlp disser "endereço não suportado" (nenhum vídeo detectável),
 * baixa a página, procura players (iframes) e tenta cada um com a própria página como Referer.
 */
export async function probeWithEmbedFallback(url: string, opts: ProbeOpts, probe: ProbeFn, fetchPage: FetchPage = fetchPageText): Promise<VideoView> {
	try {
		return await probe(url, opts)
	} catch (error) {
		if (!(error instanceof AppError) || error.code !== 'ytdlp_unsupportedUrl') throw error
		let html: string
		try {
			html = await fetchPage(url)
		} catch {
			throw error
		}
		const pageUrl = parseVideoUrl(url) ?? url
		const candidates = findEmbedCandidates(html, pageUrl)
		const pageTitle = extractPageTitle(html)
		for (const candidate of candidates) {
			try {
				const view = await probe(candidate, {referer: pageUrl, impersonate: opts.impersonate})
				return {...view, referer: pageUrl, viaEmbed: true, ...(pageTitle ? {title: pageTitle} : {})}
			} catch {
				// tenta o próximo
			}
		}
		const tried = candidates.length === 0 ? 'Não achei nenhum player (iframe) no código da página.' : `Testei ${candidates.length} player(es) dentro da página e nenhum funcionou.`
		throw new AppError('ytdlp_unsupportedUrl', `Este endereço não é suportado pelo yt-dlp. ${tried}`)
	}
}
