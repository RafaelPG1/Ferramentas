// Só para o typecheck local sem npm: tipos mínimos do vitest.
declare module 'vitest' {
	export const describe: (name: string, fn: () => void) => void
	export const it: (name: string, fn: () => void | Promise<void>) => void
	export const beforeEach: (fn: () => void | Promise<void>) => void
	export const afterEach: (fn: () => void | Promise<void>) => void
	// eslint-disable-next-line @typescript-eslint/no-explicit-any
	export const expect: (actual: any) => any
}
