import { describe, expect, it } from 'vitest';
import { pbkdf2, solveChallenge, type Challenge } from 'altcha/lib';
import { encodePayload } from './pow';

const challenge: Challenge = {
	parameters: {
		algorithm: 'PBKDF2/SHA-256',
		nonce: '00112233445566778899aabbccddeeff',
		salt: 'ffeeddccbbaa99887766554433221100',
		cost: 1,
		keyLength: 32,
		keyPrefix: '0',
		expiresAt: 4102444800
	},
	signature: 'sig'
};

function decode(payload: string) {
	return JSON.parse(atob(payload));
}

describe('encodePayload', () => {
	it('sends the signed challenge back unchanged together with the solution', () => {
		const solution = { counter: 7, derivedKey: 'ab', time: 1 };
		expect(decode(encodePayload(challenge, solution))).toEqual({ challenge, solution });
	});

	it('drops a code challenge (not part of the signed payload)', () => {
		const withCode = { ...challenge, codeChallenge: { image: 'x' } } as unknown as Challenge;
		expect(decode(encodePayload(withCode, { counter: 1, derivedKey: 'cd' })).challenge).toEqual(
			challenge
		);
	});

	it('is plain base64 JSON (ASCII only)', () => {
		expect(encodePayload(challenge, { counter: 1, derivedKey: 'cd' })).toMatch(/^[A-Za-z0-9+/=]+$/);
	});
});

describe('altcha/lib solver', () => {
	it('finds a key with the required prefix for the server algorithm', async () => {
		const solution = await solveChallenge({
			challenge,
			deriveKey: pbkdf2.deriveKey,
			timeout: 10_000
		});
		expect(solution).not.toBeNull();
		expect(solution!.derivedKey.startsWith('0')).toBe(true);
	});
});
