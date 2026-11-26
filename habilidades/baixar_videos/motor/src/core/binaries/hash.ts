import {createHash} from 'node:crypto'
import {createReadStream} from 'node:fs'

export function sha256Hex(data: Uint8Array | string): string {
	return createHash('sha256').update(data).digest('hex')
}

export async function sha256File(path: string): Promise<string> {
	const hash = createHash('sha256')
	for await (const chunk of createReadStream(path)) hash.update(chunk as Buffer)
	return hash.digest('hex')
}

/** Compara dois hashes hex sem diferenciar maiúsculas/minúsculas. */
export function sameHash(a: string, b: string): boolean {
	return /^[0-9a-f]{64}$/i.test(a) && a.toLowerCase() === b.toLowerCase()
}

/** Lê um arquivo de checksums no formato `<sha256>  <nome>` (ou `<sha256> *<nome>`). */
export function parseChecksums(text: string): Map<string, string> {
	const out = new Map<string, string>()
	for (const raw of text.split(/\r?\n/)) {
		const match = /^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$/.exec(raw)
		if (match?.[1] && match[2]) out.set(match[2], match[1].toLowerCase())
	}
	return out
}
