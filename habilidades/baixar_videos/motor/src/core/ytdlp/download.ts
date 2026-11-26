import {planWorkflow, type WorkflowInput} from 'yt-dlp-bridge'
import {CommandExecutionError, runCommand} from 'yt-dlp-bridge/runner'
import {parseYtDlpOutputLine, YtDlpDownloadProgressTracker} from 'yt-dlp-bridge/parsers'
import path from 'node:path'
import {AppError} from '@shared/errors'
import {isAudioOutput, type OutputFormatId} from '@shared/formats'
import {parseVideoUrl} from '@shared/schemas'
import {buildChildEnv, PLAN_OPTIONS, impersonateArgs, refererArgs, runtimeArgs, type YtDlpRuntime} from './common'
import {formatSelectorFor} from './formats'
import {errorFromStderr} from './messages'
import type {RunFn} from './probe'

export interface DownloadRequest {
	url: string
	referer?: string | undefined
	impersonate?: boolean | undefined
	format: OutputFormatId
	qualityId: string
	outputDir: string
	signal: AbortSignal
	onProgress: (p: {percent?: number; speedBps?: number; etaSeconds?: number}) => void
}

const DOWNLOAD_TIMEOUT_MS = 6 * 60 * 60 * 1000
const MAX_OUTPUT = 4 * 1024 * 1024
// Nome do arquivo vem do título, limitado a 200 bytes, mais o id: evita colisão e caminhos longos no Windows.
export const OUTPUT_TEMPLATE = '%(title).150B [%(id)s].%(ext)s'

/** Só áudio: o yt-dlp escolhe o melhor áudio e o FFmpeg converte (mp3 recodifica; m4a/opus copiam quando a origem já é do mesmo codec). */
function audioInput(url: string, req: DownloadRequest): WorkflowInput {
	const target = req.format
	return {
		kind: 'media',
		url,
		output: {directory: req.outputDir, template: OUTPUT_TEMPLATE},
		audio: {convert: {target, lossy: true, ...(target === 'mp3' ? {bitrateKbps: 192} : {})}},
		embed: {metadata: true}
	}
}

export async function downloadVideo(req: DownloadRequest, rt: YtDlpRuntime, run: RunFn = runCommand, parentEnv: NodeJS.ProcessEnv = process.env): Promise<{fileName?: string; filePath?: string}> {
	const url = parseVideoUrl(req.url)
	if (!url) throw new AppError('invalid_url', 'Endereço inválido.')
	if (!path.isAbsolute(req.outputDir)) throw new AppError('invalid_folder', 'Pasta de destino inválida.')
	const plan = planWorkflow(
		req.format && isAudioOutput(req.format) ? audioInput(url, req) : {kind: 'media', url, output: {directory: req.outputDir, template: OUTPUT_TEMPLATE}, selection: {formatSelector: formatSelectorFor(req.qualityId), mergeOutputFormat: req.format === 'mkv' ? 'mkv' : 'mp4'}},
		PLAN_OPTIONS
	)
	const args = [...runtimeArgs(rt), ...refererArgs(req.referer), ...impersonateArgs(req.impersonate), ...plan.args]
	const tracker = new YtDlpDownloadProgressTracker()
	let finalPath: string | undefined
	try {
		await run(rt.ytdlpPath, args, {
			timeoutMs: DOWNLOAD_TIMEOUT_MS,
			maxOutputBytes: MAX_OUTPUT,
			cwd: plan.cwd ?? req.outputDir,
			env: buildChildEnv(parentEnv),
			signal: req.signal,
			onStdoutLine: line => {
				const event = parseYtDlpOutputLine(line)
				if (!event) return
				switch (event.kind) {
					case 'requested-formats':
						tracker.setRequestedFormats(event.formats)
						break
					case 'download-progress':
						req.onProgress(tracker.update(event.progress))
						break
					case 'destination':
					case 'already-downloaded':
					case 'artifact':
						finalPath ??= event.path
						break
					case 'merge':
						if (event.path) finalPath = event.path
						break
					case 'move':
						finalPath = event.to
						break
					default:
						break
				}
			}
		})
	} catch (error) {
		if (error instanceof CommandExecutionError) {
			const code = error.result.exitCode
			if (code === 130) throw new AppError('cancelled', 'Download cancelado.')
			if (code === 124) throw new AppError('download_timeout', 'O download passou do tempo máximo e foi interrompido.')
			if (code === 127) throw new AppError('binaries_missing', 'Não consegui executar o yt-dlp. Reinstale os componentes.')
			throw errorFromStderr(error.result.stderr)
		}
		throw error
	}
	req.onProgress({percent: 100})
	if (!finalPath) return {}
	const filePath = path.resolve(req.outputDir, finalPath)
	return {fileName: path.basename(filePath), filePath}
}
