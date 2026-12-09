import { describe, expect, it } from 'vitest';
import { safeNext } from './redirect';

describe('safeNext', () => {
	it.each([
		['/'],
		['/profile'],
		['/admin?tab=users#x'],
		['/oidc/authorize?client_id=a&redirect_uri=https%3A%2F%2Fapp.example%2Fcb&state=1']
	])('accepts %s', (p) => expect(safeNext(p)).toBe(p));

	it.each([
		['//evil.com'],
		['/\\evil.com'],
		['\\\\evil.com'],
		['https://evil.com'],
		['http://evil.com/x'],
		['javascript:alert(1)'],
		['%2F%2Fevil.com'],
		['%2f%2fevil.com'],
		['/%2Fevil.com'],
		['/%5Cevil.com'],
		['%252F%252Fevil.com'],
		['/\t/evil.com'],
		['/%09/evil.com'],
		['evil.com'],
		['///evil.com'],
		[' //evil.com'],
		['/%E0%A4%A'],
		['']
	])('rejects %s', (p) => expect(safeNext(p)).toBe('/'));

	it('handles null/undefined and custom fallback', () => {
		expect(safeNext(null)).toBe('/');
		expect(safeNext(undefined, '/home')).toBe('/home');
		expect(safeNext('//x', '/home')).toBe('/home');
	});
});

describe('isBackendPath', () => {
	it('detects OIDC provider paths served by Django', async () => {
		const { isBackendPath } = await import('./next');
		expect(isBackendPath('/identity/o/authorize?client_id=a')).toBe(true);
		expect(isBackendPath('/.well-known/openid-configuration')).toBe(true);
		expect(isBackendPath('/django-admin/auth/user/')).toBe(true);
		expect(isBackendPath('/account/profile')).toBe(false);
	});
});
