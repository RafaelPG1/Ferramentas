import path from 'node:path'
import readline from 'node:readline'
import {runCommand} from 'yt-dlp-bridge/runner'
import {BinaryManager} from '@core/binaries/manager'
import {handle} from './handle'
import {EXIT, requestSchema, type MotorEvent} from './protocol'

const emit = (event: MotorEvent): void => {
	process.stdout.write(`${JSON.stringify(event)}\n`)
}

/**
 * Motor sem interface. Lê UM pedido JSON do stdin e escreve eventos JSON no stdout.
 * Com --cancel-on-eof, cancela e sai quando o stdin fecha antes do fim (quem chamou morreu).
 */
function main(): void {
	// Cancelar quando o stdin fecha só vale com --cancel-on-eof (a habilidade da Lumi passa a flag). Por padrão, `echo {...} | node motor` funciona.
	const cancelOnEof = process.argv.includes('--cancel-on-eof')
	const abort = new AbortController()
	let running = false
	let finished = false
	const rl = readline.createInterface({input: process.stdin, crlfDelay: Infinity})
	const finish = (code: number): void => {
		finished = true
		process.exitCode = code
		rl.close()
		process.stdin.destroy()
	}
	const onRequest = async (line: string): Promise<void> => {
		let raw: unknown
		try {
			raw = JSON.parse(line)
		} catch {
			emit({event: 'error', code: 'bad_request', message: 'Pedido inválido (JSON).'})
			return finish(EXIT.badRequest)
		}
		const parsed = requestSchema.safeParse(raw)
		if (!parsed.success) {
			emit({event: 'error', code: 'bad_request', message: 'Pedido inválido (campos).'})
			return finish(EXIT.badRequest)
		}
		const request = parsed.data
		running = true
		const code = await handle(request, {
			binaries: new BinaryManager({dir: path.join(request.dataDir, 'bin')}),
			run: runCommand,
			env: process.env,
			nodeExecPath: process.execPath,
			nodeVersion: process.version,
			cacheDir: path.join(request.dataDir, 'cache', 'yt-dlp'),
			emit,
			signal: abort.signal
		})
		running = false
		finish(code)
	}
	let first = true
	rl.on('line', line => {
		if (first) {
			first = false
			void onRequest(line)
			return
		}
		try {
			if ((JSON.parse(line) as {cmd?: string}).cmd === 'cancel') abort.abort()
		} catch {
			// ignora linhas que não são JSON
		}
	})
	rl.on('close', () => {
		if (first) return finish(EXIT.badRequest)
		if (cancelOnEof && running && !finished) abort.abort()
	})
}

main()
