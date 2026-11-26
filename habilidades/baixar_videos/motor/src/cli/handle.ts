import {readdir, stat, mkdir} from 'node:fs/promises'
import path from 'node:path'
import {AppError, toErrorView} from '@shared/errors'
import type {BinaryStatus, InstallProgress} from '@shared/types'
import type {BinaryPaths} from '@core/binaries/manager'
import {probeWithEmbedFallback, type FetchPage} from '@core/resolve/embeds'
import {refererArgs, type YtDlpRuntime} from '@core/ytdlp/common'
import {downloadVideo} from '@core/ytdlp/download'
import {probeVideo, type RunFn} from '@core/ytdlp/probe'
import {EXIT, scrub, type MotorEvent, type Request} from './protocol'

/** O que o motor precisa de fora. Em produção: BinaryManager real + runCommand; nos testes: falsos. */
export interface Deps {
	binaries: {
		status(): Promise<BinaryStatus>
		install(onProgress: (p: InstallProgress) => void, signal?: AbortSignal): Promise<void>
		resolveVerified(): Promise<BinaryPaths>
	}
	run: RunFn
	fetchPage?: FetchPage
	env: NodeJS.ProcessEnv
	/** node.exe que está rodando o motor (portátil): vira `--js-runtimes node:<caminho>`. */
	nodeExecPath: string
	nodeVersion: string
	cacheDir: string
	emit: (event: MotorEvent) => void
	signal: AbortSignal
}

export function errorEvent(error: unknown): Extract<MotorEvent, {event: 'error'}> {
	const view = toErrorView(error)
	return {event: 'error', code: view.code, message: scrub(view.message)}
}

/** Arquivos que o yt-dlp deixa no meio do caminho: nunca são o resultado. */
const PARTIAL = /\.(part|ytdl|temp|tmp)$|\.f\d+\.[a-z0-9]+$/i

async function newestFinished(dir: string): Promise<string | undefined> {
	let best: {file: string; mtime: number} | undefined
	for (const name of await readdir(dir).catch(() => [] as string[])) {
		if (PARTIAL.test(name)) continue
		const file = path.join(dir, name)
		const info = await stat(file).catch(() => null)
		if (info?.isFile() && info.size > 0 && (!best || info.mtimeMs > best.mtime)) best = {file, mtime: info.mtimeMs}
	}
	return best?.file
}

/** Executa um pedido. Devolve o código de saída; emite eventos por `deps.emit`. Nunca lança. */
export async function handle(request: Request, deps: Deps): Promise<number> {
	try {
		if (request.cmd === 'status') {
			const s = await deps.binaries.status()
			deps.emit({event: 'status', ytdlp: s.ytdlp, ffmpeg: s.ffmpeg, ytdlpVersion: s.ytdlpVersion, node: deps.nodeVersion})
			return EXIT.ok
		}
		if (request.cmd === 'install') {
			let last = ''
			await deps.binaries.install(p => {
				const key = `${p.step}:${p.percent ?? '-'}`
				if (key === last) return
				last = key
				deps.emit({event: 'install', step: p.step, label: p.label, percent: p.percent})
			}, deps.signal)
			deps.emit({event: 'done'})
			return EXIT.ok
		}

		const paths = await deps.binaries.resolveVerified()
		const rt: YtDlpRuntime = {ytdlpPath: paths.ytdlp, ffmpegDir: paths.ffmpegDir, nodeExecPath: deps.nodeExecPath, cacheDir: deps.cacheDir}
		// Toda chamada ao yt-dlp passa pelo sinal de cancelamento.
		const run: RunFn = (command, args, options) => deps.run(command, args, {...options, signal: deps.signal})
		refererArgs(request.referer)
		const view = await probeWithEmbedFallback(request.url, {referer: request.referer, impersonate: request.impersonate}, (u, o) => probeVideo(u, rt, run, deps.env, o), deps.fetchPage)

		if (request.cmd === 'probe') {
			deps.emit({event: 'info', title: view.title, ...(view.durationSeconds !== undefined ? {durationSeconds: view.durationSeconds} : {}), viaEmbed: view.viaEmbed === true, qualities: view.qualities.map(q => q.id)})
			deps.emit({event: 'done'})
			return EXIT.ok
		}

		deps.emit({event: 'info', title: view.title, ...(view.durationSeconds !== undefined ? {durationSeconds: view.durationSeconds} : {}), viaEmbed: view.viaEmbed === true})
		await mkdir(request.stageDir, {recursive: true})
		const audio = ['mp3', 'm4a', 'opus'].includes(request.format)
		let lastPercent = -1
		const out = await downloadVideo(
			{
				url: view.url,
				referer: view.referer ?? request.referer,
				impersonate: request.impersonate,
				format: request.format,
				qualityId: audio ? 'best' : request.quality,
				outputDir: request.stageDir,
				signal: deps.signal,
				onProgress: p => {
					const pct = p.percent === undefined ? undefined : Math.floor(p.percent)
					if (pct !== undefined && pct === lastPercent) return
					if (pct !== undefined) lastPercent = pct
					deps.emit({event: 'progress', ...(pct !== undefined ? {percent: pct} : {}), ...(p.speedBps !== undefined ? {speedBps: Math.round(p.speedBps)} : {}), ...(p.etaSeconds !== undefined ? {etaSeconds: Math.round(p.etaSeconds)} : {})})
				}
			},
			rt,
			run,
			deps.env
		)
		let filePath = out.filePath
		const inside = (f: string): boolean => path.resolve(f).startsWith(path.resolve(request.stageDir) + path.sep)
		if (filePath && !inside(filePath)) filePath = undefined
		filePath ??= await newestFinished(request.stageDir)
		if (!filePath) throw new AppError('no_output', 'O yt-dlp terminou, mas nenhum arquivo final apareceu na pasta de trabalho.')
		deps.emit({event: 'result', filePath, fileName: path.basename(filePath), title: view.title, ...(view.durationSeconds !== undefined ? {durationSeconds: view.durationSeconds} : {})})
		deps.emit({event: 'done'})
		return EXIT.ok
	} catch (error) {
		// Se o cancelamento foi pedido, qualquer falha vinda dele é "cancelado" (o yt-dlp morto não deve virar "erro do site").
		const event = deps.signal.aborted ? ({event: 'error', code: 'cancelled', message: 'Operação cancelada.'} as const) : errorEvent(error)
		deps.emit(event)
		return event.code === 'cancelled' ? EXIT.cancelled : EXIT.error
	}
}
