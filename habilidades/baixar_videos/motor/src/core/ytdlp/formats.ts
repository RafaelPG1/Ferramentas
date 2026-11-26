import type {QualityOption} from '@shared/types'

interface FormatLike {
	height?: number | undefined
	vcodec?: string | undefined
	acodec?: string | undefined
	filesize?: number | undefined
	filesize_approx?: number | undefined
}

const hasVideo = (f: FormatLike): boolean => !!f.vcodec && f.vcodec !== 'none' && typeof f.height === 'number' && f.height > 0
const hasAudioOnly = (f: FormatLike): boolean => !!f.acodec && f.acodec !== 'none' && (!f.vcodec || f.vcodec === 'none')
const size = (f: FormatLike): number => f.filesize ?? f.filesize_approx ?? 0

export function qualityLabel(id: string): string {
	return id === 'best' ? 'Melhor disponível' : `${id.slice(1)}p`
}

/** Alturas distintas dos formatos com vídeo (maior primeiro), mais "Melhor disponível". */
export function buildQualities(formats: readonly FormatLike[]): QualityOption[] {
	const bestAudio = Math.max(0, ...formats.filter(hasAudioOnly).map(size))
	const byHeight = new Map<number, number>()
	for (const f of formats) {
		if (!hasVideo(f)) continue
		const height = f.height as number
		byHeight.set(height, Math.max(byHeight.get(height) ?? 0, size(f)))
	}
	const heights = [...byHeight.keys()].sort((a, b) => b - a)
	const options: QualityOption[] = [{id: 'best', label: qualityLabel('best')}]
	for (const height of heights) {
		if (height < 100) continue
		const video = byHeight.get(height) ?? 0
		const total = video > 0 ? video + bestAudio : 0
		const id = `h${height}`
		options.push({id, label: qualityLabel(id), ...(total > 0 ? {approxBytes: total} : {})})
	}
	return options
}

/** Seletor de formato do yt-dlp para o id de qualidade validado (`best` ou `h<altura>`). */
export function formatSelectorFor(qualityId: string): string {
	if (qualityId === 'best') return 'bv*+ba/b'
	const match = /^h([1-9]\d{2,3})$/.exec(qualityId)
	if (!match?.[1]) throw new Error(`Qualidade inválida: ${qualityId}`)
	const height = match[1]
	return `bv*[height<=${height}]+ba/b[height<=${height}]`
}
