import { describe, expect, it } from 'vitest';
import { oidcClientFromNext } from './next';
import { safeNext } from './redirect';

const AUTHORIZE =
	'/identity/o/authorize?client_id=app&response_type=code&redirect_uri=https%3A%2F%2Fapp.example%2Fcb&code_challenge=abc&code_challenge_method=S256&state=1&prompt=none%20consent';

describe('authorize URLs as next', () => {
	it('are accepted by safeNext', () => expect(safeNext(AUTHORIZE)).toBe(AUTHORIZE));
	it('keep an absolute redirect_uri inside the query only', () =>
		expect(safeNext('/identity/o/authorize?redirect_uri=//evil.example')).toContain('/identity/'));
	it('extracts client and redirect_uri', () =>
		expect(oidcClientFromNext(AUTHORIZE)).toEqual({
			clientId: 'app',
			redirectUri: 'https://app.example/cb'
		}));
	it('ignores other paths and incomplete URLs', () => {
		expect(oidcClientFromNext('/profile?client_id=a&redirect_uri=b')).toBeNull();
		expect(oidcClientFromNext('/identity/o/authorize?client_id=a')).toBeNull();
	});
});
