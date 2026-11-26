import type {AppErrorView} from './types'

/** Erro de domínio com mensagem já em português, segura para mostrar ao usuário. */
export class AppError extends Error {
	readonly code: string
	constructor(code: string, message: string) {
		super(message)
		this.name = 'AppError'
		this.code = code
	}
	toView(): AppErrorView {
		return {code: this.code, message: this.message}
	}
}

export function toErrorView(error: unknown): AppErrorView {
	if (error instanceof AppError) return error.toView()
	return {code: 'unknown', message: 'Ocorreu um erro inesperado. Tente novamente.'}
}
