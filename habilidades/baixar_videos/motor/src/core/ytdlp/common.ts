import path from 'node:path'
import {AppError} from '@shared/errors'
import {parseVideoUrl} from '@shared/schemas'
import type {WorkflowPlanOptions} from 'yt-dlp-bridge'

export interface YtDlpRuntime {
	ytdlpPath: string
	ffmpegDir: string
	/** node.exe portátil que roda o motor (process.execPath): passado ao yt-dlp em `--js-runtimes node:<caminho>`. */
	nodeExecPath: string
	/** Cache do yt-dlp dentro da pasta de dados do app (nada espalhado em %APPDATA%). */
	cacheDir: string
}

/** Sem arquivos de configuração e sem plugins do usuário: nada externo altera os argumentos nem executa código. */
export const PLAN_OPTIONS: WorkflowPlanOptions = {configFiles: {mode: 'disabled'}, plugins: {mode: 'disabled'}}

/** Argumentos fixos, nossos, colocados antes do plano do bridge. A URL continua sendo o último argumento. */
export function runtimeArgs(rt: YtDlpRuntime): string[] {
	return ['--ffmpeg-location', rt.ffmpegDir, '--cache-dir', rt.cacheDir, '--no-js-runtimes', '--js-runtimes', `node:${rt.nodeExecPath}`]
}

/** `--referer` opcional (alguns players só entregam o stream com o Referer da página). Validado como http(s). */
export function refererArgs(referer: string | undefined): string[] {
	if (!referer || referer.trim() === '') return []
	const parsed = parseVideoUrl(referer)
	if (!parsed) throw new AppError('invalid_referer', 'O Referer precisa ser um endereço http(s) completo (a página onde o vídeo aparece).')
	return ['--referer', parsed]
}

/** Faz o yt-dlp se apresentar como um Chrome (curl_cffi vem embutido no yt-dlp.exe oficial). Ajuda em sites que dão 403 a clientes que não parecem navegador. */
export function impersonateArgs(on: boolean | undefined): string[] {
	return on ? ['--impersonate', 'chrome'] : []
}

// Variáveis que o yt-dlp (PyInstaller) e a resolução de proxy realmente precisam no Windows.
const ENV_ALLOWLIST = ['SystemRoot', 'windir', 'ComSpec', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'HOMEDRIVE', 'HOMEPATH', 'ProgramData', 'PROCESSOR_ARCHITECTURE', 'NUMBER_OF_PROCESSORS', 'OS', 'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'http_proxy', 'https_proxy', 'no_proxy']

/**
 * Ambiente mínimo do processo filho (yt-dlp). Não há ELECTRON_RUN_AS_NODE: o desafio JS do YouTube usa o
 * node.exe portátil, indicado por `--js-runtimes node:<caminho>` (ver `runtimeArgs`).
 */
export function buildChildEnv(parent: NodeJS.ProcessEnv): NodeJS.ProcessEnv {
	const env: NodeJS.ProcessEnv = {}
	// No Windows os nomes de variáveis não diferenciam maiúsculas; compara sem caixa.
	const lower = new Map(Object.keys(parent).map(key => [key.toLowerCase(), key] as const))
	for (const name of ENV_ALLOWLIST) {
		const actual = lower.get(name.toLowerCase())
		const value = actual === undefined ? undefined : parent[actual]
		if (value !== undefined) env[name] = value
	}
	env['PYTHONIOENCODING'] = 'utf-8'
	return env
}

export function ffmpegDirOf(ffmpegPath: string): string {
	return path.dirname(ffmpegPath)
}
