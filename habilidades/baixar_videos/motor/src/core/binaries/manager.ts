import {mkdir, readFile, rename, rm, stat, writeFile} from 'node:fs/promises'
import path from 'node:path'
import {z} from 'zod'
import {AppError} from '@shared/errors'
import type {BinaryState, BinaryStatus, InstallProgress} from '@shared/types'
import {downloadText, downloadToFile, type FetchLike} from './download'
import {extractWithWindowsTar, type ExtractZip} from './extract'
import {parseChecksums, sameHash, sha256File} from './hash'
import * as sources from './sources'

const manifestSchema = z.object({
	version: z.literal(1),
	ytdlp: z.object({version: z.string(), sha256: z.string(), installedAt: z.string()}).optional(),
	ffmpeg: z.object({sha256: z.string(), ffprobeSha256: z.string(), zipSha256: z.string(), source: z.string(), installedAt: z.string()}).optional()
})
type Manifest = z.infer<typeof manifestSchema>

export interface BinaryPaths {
	ytdlp: string
	ffmpeg: string
	ffprobe: string
	/** Pasta que contém ffmpeg.exe e ffprobe.exe (valor de `--ffmpeg-location`). */
	ffmpegDir: string
}

export interface ManagerOptions {
	dir: string
	fetchImpl?: FetchLike
	extractZip?: ExtractZip
	now?: () => Date
	/** Substituíveis só em testes. */
	pinned?: {version: string; url: string; sha256: string; maxBytes: number}
}

async function exists(file: string): Promise<boolean> {
	try {
		return (await stat(file)).isFile()
	} catch {
		return false
	}
}

export class BinaryManager {
	private installing: Promise<void> | null = null
	private readonly pinned
	private readonly extractZip: ExtractZip

	constructor(private readonly options: ManagerOptions) {
		this.pinned = options.pinned ?? {version: sources.YTDLP_VERSION, url: sources.YTDLP_URL, sha256: sources.YTDLP_SHA256, maxBytes: sources.YTDLP_MAX_BYTES}
		this.extractZip = options.extractZip ?? extractWithWindowsTar
	}

	get paths(): BinaryPaths {
		const ffmpegDir = path.join(this.options.dir, 'ffmpeg')
		return {ytdlp: path.join(this.options.dir, 'yt-dlp.exe'), ffmpeg: path.join(ffmpegDir, 'ffmpeg.exe'), ffprobe: path.join(ffmpegDir, 'ffprobe.exe'), ffmpegDir}
	}

	private get manifestPath(): string {
		return path.join(this.options.dir, 'manifest.json')
	}

	private async readManifest(): Promise<Manifest | null> {
		try {
			const parsed = manifestSchema.safeParse(JSON.parse(await readFile(this.manifestPath, 'utf8')))
			return parsed.success ? parsed.data : null
		} catch {
			return null
		}
	}

	private async writeManifest(manifest: Manifest): Promise<void> {
		const tmp = `${this.manifestPath}.tmp`
		await writeFile(tmp, JSON.stringify(manifest, null, 2), 'utf8')
		await rename(tmp, this.manifestPath)
	}

	private async checkFile(file: string, expected: string | undefined): Promise<BinaryState> {
		if (!(await exists(file))) return 'missing'
		if (!expected) return 'corrupt'
		return sameHash(await sha256File(file), expected) ? 'ok' : 'corrupt'
	}

	/** Recalcula os SHA-256 dos arquivos instalados e compara com o esperado. */
	async status(): Promise<BinaryStatus> {
		const manifest = await this.readManifest()
		const p = this.paths
		const ytdlp = await this.checkFile(p.ytdlp, this.pinned.sha256)
		const ffmpegMain = await this.checkFile(p.ffmpeg, manifest?.ffmpeg?.sha256)
		const ffprobe = await this.checkFile(p.ffprobe, manifest?.ffmpeg?.ffprobeSha256)
		const ffmpeg: BinaryState = ffmpegMain === 'ok' && ffprobe === 'ok' ? 'ok' : ffmpegMain === 'missing' && ffprobe === 'missing' ? 'missing' : 'corrupt'
		return {ytdlp, ffmpeg, ytdlpVersion: this.pinned.version}
	}

	/** Devolve os caminhos só se os hashes conferirem AGORA (verificação a cada uso). */
	async resolveVerified(): Promise<BinaryPaths> {
		const status = await this.status()
		if (status.ytdlp === 'missing' || status.ffmpeg === 'missing') throw new AppError('binaries_missing', 'Os componentes (yt-dlp e FFmpeg) ainda não foram instalados. Use "Instalar componentes".')
		if (status.ytdlp === 'corrupt' || status.ffmpeg === 'corrupt') throw new AppError('binaries_corrupt', 'Um componente não passou na verificação de integridade (arquivo alterado ou corrompido). Reinstale os componentes.')
		return this.paths
	}

	async install(onProgress: (progress: InstallProgress) => void, signal?: AbortSignal): Promise<void> {
		if (this.installing) return this.installing
		this.installing = this.doInstall(onProgress, signal).finally(() => {
			this.installing = null
		})
		return this.installing
	}

	private async doInstall(onProgress: (progress: InstallProgress) => void, signal?: AbortSignal): Promise<void> {
		const {dir} = this.options
		await mkdir(dir, {recursive: true})
		const base = {allowedHostSuffixes: sources.ALLOWED_HOST_SUFFIXES, ...(this.options.fetchImpl ? {fetchImpl: this.options.fetchImpl} : {}), ...(signal ? {signal} : {})}
		const percent = (received: number, total: number | null): number | null => (total ? Math.min(100, Math.round((received / total) * 100)) : null)
		const stamp = (this.options.now ?? (() => new Date()))().toISOString()
		const manifest: Manifest = (await this.readManifest()) ?? {version: 1}
		const work = path.join(dir, `tmp-${Date.now()}`)
		await mkdir(work, {recursive: true})
		try {
			// 1) yt-dlp: hash fixado no código, comparado ao do arquivo baixado.
			const ytTmp = path.join(work, 'yt-dlp.exe')
			onProgress({step: 'ytdlp', label: `Baixando yt-dlp ${this.pinned.version}`, percent: 0})
			const yt = await downloadToFile(this.pinned.url, ytTmp, {...base, maxBytes: this.pinned.maxBytes, onProgress: (r, t) => onProgress({step: 'ytdlp', label: `Baixando yt-dlp ${this.pinned.version}`, percent: percent(r, t)})})
			if (!sameHash(yt.sha256, this.pinned.sha256)) throw new AppError('hash_mismatch', 'O yt-dlp baixado NÃO confere com o hash esperado. Instalação abortada por segurança.')

			// 2) FFmpeg: hash vem do checksums.sha256 da mesma release da BtbN.
			onProgress({step: 'ffmpeg-checksums', label: 'Obtendo checksums do FFmpeg', percent: null})
			const sums = parseChecksums(await downloadText(sources.FFMPEG_CHECKSUMS_URL, {...base, maxBytes: sources.FFMPEG_CHECKSUMS_MAX_BYTES}))
			const expectedZip = sums.get(sources.FFMPEG_ASSET)
			if (!expectedZip) throw new AppError('checksum_missing', `O arquivo de checksums não lista ${sources.FFMPEG_ASSET}. Instalação abortada.`)
			const zipTmp = path.join(work, sources.FFMPEG_ASSET)
			onProgress({step: 'ffmpeg', label: 'Baixando FFmpeg (GPL, BtbN)', percent: 0})
			const zip = await downloadToFile(sources.FFMPEG_ZIP_URL, zipTmp, {...base, maxBytes: sources.FFMPEG_ZIP_MAX_BYTES, onProgress: (r, t) => onProgress({step: 'ffmpeg', label: 'Baixando FFmpeg (GPL, BtbN)', percent: percent(r, t)})})
			if (!sameHash(zip.sha256, expectedZip)) throw new AppError('hash_mismatch', 'O FFmpeg baixado NÃO confere com o checksum publicado (a release pode ter sido atualizada durante o download). Tente de novo.')

			onProgress({step: 'extract', label: 'Extraindo FFmpeg', percent: null})
			const extractDir = path.join(work, 'x')
			await mkdir(extractDir, {recursive: true})
			await this.extractZip(zipTmp, extractDir, sources.FFMPEG_ZIP_MEMBERS)
			const binDir = path.join(extractDir, sources.FFMPEG_ZIP_ROOT, 'bin')
			const ffmpegTmp = path.join(binDir, 'ffmpeg.exe')
			const ffprobeTmp = path.join(binDir, 'ffprobe.exe')
			const licenseTmp = path.join(extractDir, sources.FFMPEG_ZIP_ROOT, 'LICENSE.txt')
			if (!(await exists(ffmpegTmp)) || !(await exists(ffprobeTmp))) throw new AppError('extract_failed', 'O pacote do FFmpeg não trouxe ffmpeg.exe/ffprobe.exe.')

			onProgress({step: 'verify', label: 'Registrando hashes locais', percent: null})
			const ffmpegHash = await sha256File(ffmpegTmp)
			const ffprobeHash = await sha256File(ffprobeTmp)

			// 3) Move para o lugar definitivo e grava o manifesto.
			const p = this.paths
			await mkdir(p.ffmpegDir, {recursive: true})
			await rm(p.ytdlp, {force: true})
			await rename(ytTmp, p.ytdlp)
			await rm(p.ffmpeg, {force: true})
			await rm(p.ffprobe, {force: true})
			await rename(ffmpegTmp, p.ffmpeg)
			await rename(ffprobeTmp, p.ffprobe)
			if (await exists(licenseTmp)) await rename(licenseTmp, path.join(p.ffmpegDir, 'FFMPEG-LICENSE.txt'))
			await this.writeManifest({
				...manifest,
				version: 1,
				ytdlp: {version: this.pinned.version, sha256: this.pinned.sha256, installedAt: stamp},
				ffmpeg: {sha256: ffmpegHash, ffprobeSha256: ffprobeHash, zipSha256: zip.sha256, source: sources.FFMPEG_ZIP_URL, installedAt: stamp}
			})
		} finally {
			await rm(work, {recursive: true, force: true})
		}
	}
}
