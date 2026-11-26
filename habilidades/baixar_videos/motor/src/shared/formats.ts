export const OUTPUT_FORMATS = [
	{id: 'mp4', label: 'Vídeo · MP4', audio: false},
	{id: 'mkv', label: 'Vídeo · MKV', audio: false},
	{id: 'mp3', label: 'Áudio · MP3 (192 kbps)', audio: true},
	{id: 'm4a', label: 'Áudio · M4A (AAC)', audio: true},
	{id: 'opus', label: 'Áudio · Opus', audio: true}
] as const

export type OutputFormatId = (typeof OUTPUT_FORMATS)[number]['id']
export const OUTPUT_FORMAT_IDS = OUTPUT_FORMATS.map(f => f.id) as [OutputFormatId, ...OutputFormatId[]]

export function isAudioOutput(id: OutputFormatId): boolean {
	return OUTPUT_FORMATS.find(f => f.id === id)?.audio === true
}

export function outputFormatLabel(id: OutputFormatId): string {
	return OUTPUT_FORMATS.find(f => f.id === id)?.label ?? id
}
