import {z} from 'zod'
import {OUTPUT_FORMAT_IDS} from './formats'

/** Só http(s). Bloqueia `file:`, `javascript:`, argumentos que começam com `-` etc. */
export function parseVideoUrl(raw: string): string | null {
	const text = raw.trim()
	if (text.length === 0 || text.length > 2048) return null
	if (/[\s\u0000-\u001f]/.test(text)) return null
	let url: URL
	try {
		url = new URL(text)
	} catch {
		return null
	}
	if (url.protocol !== 'https:' && url.protocol !== 'http:') return null
	if (url.username || url.password) return null
	if (!url.hostname || !url.hostname.includes('.')) return null
	return url.toString()
}

export const QUALITY_ID = /^(best|h[1-9]\d{2,3})$/

export const urlPayload = z.object({url: z.string().max(2048), referer: z.string().max(2048).optional(), impersonate: z.boolean().optional()}).strict()
export const enqueuePayload = z.object({url: z.string().max(2048), referer: z.string().max(2048).optional(), impersonate: z.boolean().optional(), format: z.enum(OUTPUT_FORMAT_IDS), title: z.string().max(500), qualityId: z.string().regex(QUALITY_ID)}).strict()
export const idPayload = z.object({id: z.string().min(1).max(64)}).strict()
