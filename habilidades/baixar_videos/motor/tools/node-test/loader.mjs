// Loader SÓ para verificação local sem npm (sandbox): resolve aliases, extensão .ts e substitui `vitest` por um shim sobre node:test.
// No Windows do usuário os testes rodam com o vitest de verdade (`npm test`).
import {existsSync, statSync} from 'node:fs'
import path from 'node:path'
import {fileURLToPath, pathToFileURL} from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const alias = [
	[/^@shared\/(.+)$/, p => path.join(root, 'src/shared', p)],
	[/^@core\/(.+)$/, p => path.join(root, 'src/core', p)],
	[/^@main\/(.+)$/, p => path.join(root, 'src/main', p)],
	[/^yt-dlp-bridge\/(.+)$/, p => path.join(root, 'vendor/yt-dlp-bridge/src', p)],
	[/^yt-dlp-bridge$/, () => path.join(root, 'vendor/yt-dlp-bridge/src/index')],
	[/^ytdlp-errors$/, () => path.join(root, 'vendor/ytdlp-errors/src/index')]
]
const exts = ['', '.ts', '.json', '/index.ts']

function tryFile(base) {
	const candidates = base.endsWith('.js') ? [base.slice(0, -3) + '.ts', base] : exts.map(e => base + e)
	for (const c of candidates) if (existsSync(c) && statSync(c).isFile()) return c
	return null
}

export async function resolve(specifier, context, nextResolve) {
	if (specifier === 'vitest') return {url: pathToFileURL(path.join(root, 'tools/node-test/vitest-shim.mjs')).href, shortCircuit: true}
	if (specifier === 'zod') {
		try {
			return await nextResolve(specifier, context)
		} catch {
			// Só no sandbox sem npm: usa o zod/v4 da pasta de ferramentas. Na sua máquina, `npm ci` instala o zod fixado.
			return nextResolve('zod/v4', {...context, parentURL: 'file:///opt/npm-tools/x.js'})
		}
	}
	for (const [re, fn] of alias) {
		const m = re.exec(specifier)
		if (m) {
			const file = tryFile(fn(m[1]))
			if (file) return {url: pathToFileURL(file).href, shortCircuit: true}
		}
	}
	if ((specifier.startsWith('./') || specifier.startsWith('../')) && context.parentURL?.startsWith('file:')) {
		const file = tryFile(path.resolve(path.dirname(fileURLToPath(context.parentURL)), specifier))
		if (file) return {url: pathToFileURL(file).href, shortCircuit: true}
	}
	return nextResolve(specifier, context)
}
