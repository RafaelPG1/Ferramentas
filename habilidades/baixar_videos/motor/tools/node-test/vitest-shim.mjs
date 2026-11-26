// Subconjunto mínimo da API do vitest (describe/it/expect/hooks) sobre node:test, só para o sandbox.
import assert from 'node:assert/strict'
import {afterEach, beforeEach, describe, it} from 'node:test'

export {afterEach, beforeEach, describe, it}
export const test = it

function matchers(actual, negate) {
	const check = (ok, msg) => assert.ok(negate ? !ok : ok, (negate ? 'NOT ' : '') + msg)
	return {
		toBe: v => check(Object.is(actual, v), `expected ${String(actual)} toBe ${String(v)}`),
		toEqual: v => {
			if (negate) assert.notDeepEqual(actual, v)
			else assert.deepEqual(actual, v)
		},
		toBeNull: () => check(actual === null, `expected ${String(actual)} toBeNull`),
		toBeUndefined: () => check(actual === undefined, `expected ${String(actual)} toBeUndefined`),
		toBeTruthy: () => check(!!actual, `expected ${String(actual)} truthy`),
		toBeFalsy: () => check(!actual, `expected ${String(actual)} falsy`),
		toContain: v => check(actual.includes(v), `expected ${JSON.stringify(actual)} toContain ${JSON.stringify(v)}`),
		toMatch: re => check(re.test(actual), `expected ${JSON.stringify(actual)} toMatch ${re}`),
		toHaveLength: n => check(actual.length === n, `expected length ${actual.length} toHaveLength ${n}`),
		toBeGreaterThan: n => check(actual > n, `expected ${actual} > ${n}`),
		toBeLessThanOrEqual: n => check(actual <= n, `expected ${actual} <= ${n}`),
		toMatchObject: v => {
			const sub = (a, b) => (b !== null && typeof b === 'object' ? a !== null && typeof a === 'object' && Object.keys(b).every(k => sub(a[k], b[k])) : Object.is(a, b))
			check(sub(actual, v), `expected ${JSON.stringify(actual)} toMatchObject ${JSON.stringify(v)}`)
		},
		toThrow: re => {
			let threw = false
			let err
			try {
				actual()
			} catch (e) {
				threw = true
				err = e
			}
			check(threw && (!re || (re instanceof RegExp ? re.test(String(err?.message)) : String(err?.message).includes(re))), 'expected function toThrow')
		}
	}
}

export function expect(actual) {
	const base = matchers(actual, false)
	base.not = matchers(actual, true)
	base.rejects = {
		toThrow: async re => {
			let threw = false
			let err
			try {
				await actual
			} catch (e) {
				threw = true
				err = e
			}
			assert.ok(threw && (!re || (re instanceof RegExp ? re.test(String(err?.message)) : String(err?.message).includes(re))), 'expected promise to reject')
		}
	}
	return base
}
