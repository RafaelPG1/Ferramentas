import {execFile} from 'node:child_process'
import path from 'node:path'
import {AppError} from '@shared/errors'

export type ExtractZip = (zipPath: string, destDir: string, members: readonly string[]) => Promise<void>

/**
 * Extrai SOMENTE os membros pedidos usando o tar.exe do próprio Windows (bsdtar lê zip).
 * Caminho absoluto em System32: não depende do PATH.
 */
export const extractWithWindowsTar: ExtractZip = (zipPath, destDir, members) =>
	new Promise((resolve, reject) => {
		const systemRoot = process.env['SystemRoot'] ?? 'C:\\Windows'
		const tar = path.join(systemRoot, 'System32', 'tar.exe')
		execFile(tar, ['-xf', zipPath, '-C', destDir, ...members], {windowsHide: true, timeout: 120_000}, error => {
			if (error) reject(new AppError('extract_failed', 'Não foi possível extrair o FFmpeg (tar.exe do Windows falhou).'))
			else resolve()
		})
	})
