import {createHash} from 'node:crypto'
import {createWriteStream} from 'node:fs'
import {rename, rm} from 'node:fs/promises'
import {AppError} from '@shared/errors'

export type FetchLike = (input: string, init?: {redirect?: 'manual' | 'follow'; signal?: AbortSignal}) => Promise<Response>

export interface DownloadOptions {
	allowedHostSuffixes: readonly string[]
	maxBytes: number
	signal?: AbortSignal
	fetchImpl?: FetchLike
	onProgress?: (received: number, total: number | null) => void
	maxRedirects?: number
}

export function hostAllowed(url: URL, suffixes: readonly string[]): boolean {
	if (url.protocol !== 'https:') return false
	const host = url.hostname.toLowerCase()
	return suffixes.some(suffix => host === suffix || host.endsWith(`.${suffix}`))
}

/** GET com redirecionamento manual: cada salto precisa ser https e estar na lista de hosts permitidos. */
async function fetchAllowed(url: string, options: DownloadOptions): Promise<Response> {
	const fetchImpl: FetchLike = options.fetchImpl ?? ((input, init) => fetch(input, init))
	let current = new URL(url)
	const limit = options.maxRedirects ?? 5
	for (let hop = 0; hop <= limit; hop++) {
		if (!hostAllowed(current, options.allowedHostSuffixes)) throw new AppError('download_host_blocked', `Origem não permitida: ${current.hostname}`)
		let response: Response
		try {
			response = await fetchImpl(current.toString(), {redirect: 'manual', ...(options.signal ? {signal: options.signal} : {})})
		} catch {
			if (options.signal?.aborted) throw new AppError('cancelled', 'Instalação cancelada.')
			throw new AppError('download_failed', 'Não consegui conectar para baixar o componente. Verifique a internet e tente novamente.')
		}
		if (response.status >= 300 && response.status < 400) {
			const location = response.headers.get('location')
			if (!location) throw new AppError('download_failed', 'Redirecionamento inválido ao baixar componente.')
			current = new URL(location, current)
			continue
		}
		if (!response.ok) throw new AppError('download_failed', `Falha ao baixar componente (HTTP ${response.status}).`)
		return response
	}
	throw new AppError('download_failed', 'Redirecionamentos demais ao baixar componente.')
}

/** Baixa para `dest` (via `dest.part`), respeitando limite de tamanho, e devolve o SHA-256 do que foi gravado. */
export async function downloadToFile(url: string, dest: string, options: DownloadOptions): Promise<{sha256: string; bytes: number}> {
	const response = await fetchAllowed(url, options)
	if (!response.body) throw new AppError('download_failed', 'Resposta vazia ao baixar componente.')
	const declared = Number(response.headers.get('content-length') ?? '')
	const total = Number.isFinite(declared) && declared > 0 ? declared : null
	if (total !== null && total > options.maxBytes) throw new AppError('download_too_large', 'O arquivo é maior do que o esperado; download abortado.')

	const part = `${dest}.part`
	const hash = createHash('sha256')
	let received = 0
	const out = createWriteStream(part)
	try {
		const reader = response.body.getReader()
		for (;;) {
			const {done, value} = await reader.read()
			if (done) break
			received += value.byteLength
			if (received > options.maxBytes) throw new AppError('download_too_large', 'O arquivo é maior do que o esperado; download abortado.')
			hash.update(value)
			if (!out.write(value)) await new Promise<void>(resolve => out.once('drain', resolve))
			options.onProgress?.(received, total)
		}
		await new Promise<void>((resolve, reject) => {
			out.once('error', reject)
			out.end(resolve)
		})
	} catch (error) {
		out.destroy()
		await rm(part, {force: true})
		if (error instanceof AppError) throw error
		if (options.signal?.aborted) throw new AppError('cancelled', 'Instalação cancelada.')
		throw new AppError('download_failed', 'A conexão falhou ao baixar o componente. Verifique a internet e tente novamente.')
	}
	await rename(part, dest)
	return {sha256: hash.digest('hex'), bytes: received}
}

export async function downloadText(url: string, options: DownloadOptions): Promise<string> {
	const response = await fetchAllowed(url, options)
	const text = await response.text()
	if (text.length > options.maxBytes) throw new AppError('download_too_large', 'Resposta maior do que o esperado.')
	return text
}
