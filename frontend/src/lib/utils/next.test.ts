import { describe, expect, it } from 'vitest';
import { loginHintFromNext, oidcClientFromNext, withNext } from './next';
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

const url = (query: string) => new URL(`https://chepri.example/login${query}`);
const authorizeWithHint = (hint: string) =>
	`/identity/o/authorize?client_id=app&redirect_uri=https%3A%2F%2Fapp.example%2Fcb&login_hint=${encodeURIComponent(hint)}`;

describe('withNext', () => {
	it('keeps a validated next', () =>
		expect(withNext('/signup', url(`?next=${encodeURIComponent(AUTHORIZE)}`))).toBe(
			`/signup?next=${encodeURIComponent(AUTHORIZE)}`
		));
	it('drops foreign or missing next', () => {
		expect(withNext('/signup', url('?next=https%3A%2F%2Fevil.example'))).toBe('/signup');
		expect(withNext('/signup', url('?next=%2F%2Fevil.example'))).toBe('/signup');
		expect(withNext('/signup', url(''))).toBe('/signup');
	});
	it('puts extra params first', () =>
		expect(withNext('/login', url('?next=%2Faccount%2Fprofile'), { registered: '1' })).toBe(
			'/login?registered=1&next=%2Faccount%2Fprofile'
		));
});

describe('loginHintFromNext', () => {
	it('reads a plausible e-mail from the authorize request', () =>
		expect(loginHintFromNext(authorizeWithHint(' Max.Muster@liga.example '))).toBe(
			'Max.Muster@liga.example'
		));
	it('ignores non-authorize targets', () =>
		expect(loginHintFromNext('/account/profile?login_hint=a%40b.de')).toBe(''));
	it('ignores implausible values', () => {
		for (const hint of ['', 'max', 'a@b', 'a@@b.de', 'a b@c.de', 'a@b.de\nx', '<script>@x.de y']) {
			expect(loginHintFromNext(authorizeWithHint(hint))).toBe('');
		}
	});
	it('ignores overlong values', () =>
		expect(loginHintFromNext(authorizeWithHint(`${'a'.repeat(250)}@b.de`))).toBe(''));
	it('ignores a hint without authorize next (safeNext fallback)', () =>
		expect(
			loginHintFromNext(
				safeNext('https://evil.example/identity/o/authorize?login_hint=a%40b.de', '')
			)
		).toBe(''));
});
