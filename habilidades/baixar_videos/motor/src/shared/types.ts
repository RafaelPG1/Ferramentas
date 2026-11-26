import type {OutputFormatId} from './formats'

export type Result<T> = {ok: true; value: T} | {ok: false; error: AppErrorView}

export interface AppErrorView {
	code: string
	message: string
}

export type BinaryState = 'missing' | 'ok' | 'corrupt'

export interface BinaryStatus {
	ytdlp: BinaryState
	ffmpeg: BinaryState
	ytdlpVersion: string
}

export interface InstallProgress {
	step: 'ytdlp' | 'ffmpeg-checksums' | 'ffmpeg' | 'extract' | 'verify'
	label: string
	/** 0–100, ou null quando o tamanho é desconhecido. */
	percent: number | null
}

export interface QualityOption {
	/** `best` ou `h<altura>` (ex.: `h1080`). */
	id: string
	label: string
	approxBytes?: number
}

export interface VideoView {
	url: string
	title: string
	uploader?: string
	durationSeconds?: number
	thumbnail?: string
	/** Preenchido quando o vídeo foi achado dentro de um player incorporado: url = player, referer = página. */
	referer?: string
	viaEmbed?: boolean
	qualities: QualityOption[]
}

export type JobStatus = 'queued' | 'running' | 'done' | 'error' | 'cancelled'

export interface JobView {
	id: string
	url: string
	title: string
	qualityLabel: string
	status: JobStatus
	percent: number
	speedBps?: number
	etaSeconds?: number
	fileName?: string
	error?: AppErrorView
}

export interface AppState {
	appName: string
	version: string
	settings: {downloadDir: string}
	binaries: BinaryStatus
	install: InstallProgress | null
	jobs: JobView[]
}

/** API exposta ao renderer em `window.tarrafa`. Nenhum método aceita caminho ou comando. */
export interface TarrafaApi {
	getState(): Promise<AppState>
	probe(url: string, opts?: {referer?: string; impersonate?: boolean}): Promise<Result<VideoView>>
	chooseFolder(): Promise<Result<{downloadDir: string} | null>>
	installBinaries(): Promise<Result<null>>
	enqueue(input: {url: string; referer?: string; impersonate?: boolean; format: OutputFormatId; title: string; qualityId: string}): Promise<Result<{id: string}>>
	cancel(id: string): Promise<Result<null>>
	clearFinished(): Promise<Result<null>>
	showInFolder(id: string): Promise<Result<null>>
	onStateChanged(listener: (state: AppState) => void): () => void
}
