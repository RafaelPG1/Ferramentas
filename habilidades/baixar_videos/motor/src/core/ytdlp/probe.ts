import {planWorkflow} from 'yt-dlp-bridge'
import {CommandExecutionError, runCommand, type RunCommandOptions} from 'yt-dlp-bridge/runner'
import {infoDictSchema, isPlaylistLike} from 'yt-dlp-bridge/info'
import {AppError} from '@shared/errors'
import {parseVideoUrl} from '@shared/schemas'
import type {VideoView} from '@shared/types'
import {buildChildEnv, PLAN_OPTIONS, impersonateArgs, refererArgs, runtimeArgs, type YtDlpRuntime} from './common'
import {buildQualities} from './formats'
import {errorFromStderr} from './messages'

export type RunFn = (command: string, args: string[], options: RunCommandOptions) => Promise<{stdout: string; stderr: string}>

const PROBE_TIMEOUT_MS = 90_000
const MAX_OUTPUT = 32 * 1024 * 1024

export function lastJsonObject(stdout: string): unknown {
	const lines = stdout.split(/\r?\n/).map(l => l.trim()).filter(l => l.startsWith('{'))
	const line = lines.at(-1)
	if (!line) return null
	try {
		return JSON.parse(line)
	} catch {
		return null
	}
}

export async function probeVideo(rawUrl: string, rt: YtDlpRuntime, run: RunFn = runCommand, parentEnv: NodeJS.ProcessEnv = process.env, opts: {referer?: string | undefined; impersonate?: boolean | undefined} = {}): Promise<VideoView> {
	const url = parseVideoUrl(rawUrl)
	if (!url) throw new AppError('invalid_url', 'Endereço inválido. Cole um link http(s) completo, por exemplo https://...')
	const plan = planWorkflow({kind: 'probe', url, selection: {playlistMode: 'video'}}, PLAN_OPTIONS)
	const args = [...runtimeArgs(rt), ...refererArgs(opts.referer), ...impersonateArgs(opts.impersonate), ...plan.args]
	let stdout: string
	try {
		;({stdout} = await run(rt.ytdlpPath, args, {timeoutMs: PROBE_TIMEOUT_MS, maxOutputBytes: MAX_OUTPUT, env: buildChildEnv(parentEnv)}))
	} catch (error) {
		if (error instanceof CommandExecutionError) {
			if (error.result.exitCode === 124) throw new AppError('probe_timeout', 'O site demorou demais para responder.')
			if (error.result.exitCode === 127) throw new AppError('binaries_missing', 'Não consegui executar o yt-dlp. Reinstale os componentes.')
			throw errorFromStderr(error.result.stderr, 'probe_failed')
		}
		throw error
	}
	const json = lastJsonObject(stdout)
	const parsed = infoDictSchema.safeParse(json)
	if (!parsed.success) throw new AppError('probe_parse', 'Não consegui interpretar as informações do vídeo. O yt-dlp pode estar desatualizado para este site.')
	const info = parsed.data
	if (isPlaylistLike(info)) throw new AppError('playlist_unsupported', 'Este link é uma playlist. Esta versão baixa um vídeo por vez: cole o link de um vídeo específico.')
	if ('is_live' in info && info.is_live === true) throw new AppError('live_unsupported', 'Transmissões ao vivo não são suportadas nesta versão.')
	if ('has_drm' in info && info.has_drm === true) throw new AppError('ytdlp_drmProtected', 'Este vídeo tem proteção DRM e não pode ser baixado.')
	const formats = ('formats' in info ? info.formats : undefined) ?? []
	const title = info.title ?? 'Sem título'
	const view: VideoView = {url, title, qualities: buildQualities(formats)}
	if ('uploader' in info && (info.uploader ?? info.channel)) view.uploader = (info.uploader ?? info.channel) as string
	if ('duration' in info && typeof info.duration === 'number') view.durationSeconds = info.duration
	if (info.thumbnail && /^https:\/\//.test(info.thumbnail)) view.thumbnail = info.thumbnail
	return view
}
