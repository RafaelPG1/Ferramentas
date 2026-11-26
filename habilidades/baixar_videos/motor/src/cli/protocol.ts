import path from 'node:path'
import {z} from 'zod'
import {OUTPUT_FORMAT_IDS} from '@shared/formats'
import {QUALITY_ID} from '@shared/schemas'

/**
 * Protocolo do motor: UMA linha JSON no stdin (o pedido) e linhas JSON no stdout (eventos).
 * Nada de caminho de binário, comando ou argumento livre: o pedido só escolhe uma operação fixa.
 * Depois do pedido, o stdin fica aberto: `{"cmd":"cancel"}` ou o fechamento do stdin cancelam a operação em andamento.
 */
const absPath = z
	.string()
	.min(1)
	.max(1024)
	.refine(p => path.isAbsolute(p), 'o caminho precisa ser absoluto')
const text = z.string().max(2048)
const optional = {referer: text.optional(), impersonate: z.boolean().optional()}

export const requestSchema = z.discriminatedUnion('cmd', [
	z.object({cmd: z.literal('status'), dataDir: absPath}).strict(),
	z.object({cmd: z.literal('install'), dataDir: absPath}).strict(),
	z.object({cmd: z.literal('probe'), dataDir: absPath, url: text, ...optional}).strict(),
	z.object({cmd: z.literal('download'), dataDir: absPath, url: text, ...optional, format: z.enum(OUTPUT_FORMAT_IDS).default('mp4'), quality: z.string().regex(QUALITY_ID).default('best'), stageDir: absPath}).strict()
])
export type Request = z.infer<typeof requestSchema>

export type MotorEvent =
	| {event: 'status'; ytdlp: string; ffmpeg: string; ytdlpVersion: string; node: string}
	| {event: 'install'; step: string; label: string; percent: number | null}
	| {event: 'info'; title: string; durationSeconds?: number; viaEmbed?: boolean; qualities?: string[]}
	| {event: 'progress'; percent?: number; speedBps?: number; etaSeconds?: number}
	| {event: 'result'; filePath?: string; fileName?: string; title?: string; durationSeconds?: number}
	| {event: 'done'}
	| {event: 'error'; code: string; message: string}

/** Códigos de saída do processo. */
export const EXIT = {ok: 0, error: 1, badRequest: 2, cancelled: 130} as const

/** Nenhuma mensagem sai com URL completa (privacidade): troca por <link>. */
export function scrub(text: string): string {
	return text.replace(/https?:\/\/[^\s"'<>)]+/gi, '<link>')
}
