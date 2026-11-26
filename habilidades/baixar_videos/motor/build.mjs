// Gera dist/baixar-videos-motor.mjs: um arquivo só (zod e vendor embutidos), sem node_modules em tempo de execução.
import {build} from 'esbuild'
import {createHash} from 'node:crypto'
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'

const root = path.dirname(fileURLToPath(import.meta.url))
const out = path.join(root, 'dist', 'baixar-videos-motor.mjs')
mkdirSync(path.dirname(out), {recursive: true})
await build({
	entryPoints: [path.join(root, 'src/cli/index.ts')],
	outfile: out,
	bundle: true,
	platform: 'node',
	format: 'esm',
	target: 'node22',
	minify: false,
	legalComments: 'none',
	logLevel: 'info',
	alias: {
		'@shared': path.join(root, 'src/shared'),
		'@core': path.join(root, 'src/core'),
		'yt-dlp-bridge': path.join(root, 'vendor/yt-dlp-bridge/src/index.ts'),
		'yt-dlp-bridge/runner': path.join(root, 'vendor/yt-dlp-bridge/src/runner.ts'),
		'yt-dlp-bridge/info': path.join(root, 'vendor/yt-dlp-bridge/src/info.ts'),
		'yt-dlp-bridge/parsers': path.join(root, 'vendor/yt-dlp-bridge/src/parsers.ts'),
		'ytdlp-errors': path.join(root, 'vendor/ytdlp-errors/src/index.ts'),
		...(process.env.MOTOR_ZOD_FALLBACK ? {zod: process.env.MOTOR_ZOD_FALLBACK} : {})
	}
})
const sha = createHash('sha256').update(readFileSync(out)).digest('hex')
writeFileSync(`${out}.sha256`, `${sha}  baixar-videos-motor.mjs\n`)
console.log(`gerado: ${out}\nsha256: ${sha}`)
