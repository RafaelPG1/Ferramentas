// Única fonte de verdade das origens de binários. Mudar aqui exige mudar docs/EXTERNAL-CONNECTIONS.md.

/** yt-dlp fixado em uma versão. O hash vem do arquivo oficial SHA2-256SUMS da release (conferido na criação do projeto). */
export const YTDLP_VERSION = '2026.10.21'
export const YTDLP_URL = `https://github.com/yt-dlp/yt-dlp/releases/download/${YTDLP_VERSION}/yt-dlp.exe`
export const YTDLP_SHA256 = '33121d192d706e62f684a06f80918e3f3a8ba52ac3a65213b6951c39c7d9f555'
export const YTDLP_MAX_BYTES = 120 * 1024 * 1024

/** FFmpeg GPL (win64) da BtbN. A release "latest" é móvel: o hash vem do `checksums.sha256` da mesma release. */
export const FFMPEG_ASSET = 'ffmpeg-master-latest-win64-gpl.zip'
export const FFMPEG_BASE_URL = 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest'
export const FFMPEG_ZIP_URL = `${FFMPEG_BASE_URL}/${FFMPEG_ASSET}`
export const FFMPEG_CHECKSUMS_URL = `${FFMPEG_BASE_URL}/checksums.sha256`
export const FFMPEG_ZIP_MAX_BYTES = 600 * 1024 * 1024
export const FFMPEG_CHECKSUMS_MAX_BYTES = 256 * 1024
/** Pasta raiz dentro do zip (nome do asset sem `.zip`). */
export const FFMPEG_ZIP_ROOT = FFMPEG_ASSET.replace(/\.zip$/, '')
export const FFMPEG_ZIP_MEMBERS = [`${FFMPEG_ZIP_ROOT}/bin/ffmpeg.exe`, `${FFMPEG_ZIP_ROOT}/bin/ffprobe.exe`, `${FFMPEG_ZIP_ROOT}/LICENSE.txt`] as const

/** Hosts aceitos em qualquer salto de redirecionamento (GitHub serve releases por githubusercontent). */
export const ALLOWED_HOST_SUFFIXES = ['github.com', 'githubusercontent.com'] as const
