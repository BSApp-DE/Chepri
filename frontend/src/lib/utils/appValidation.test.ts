import { describe, expect, it } from 'vitest';
import {
	firstUriError,
	normalizeRequiredScopes,
	parseUriLines,
	validateUri
} from './appValidation';

describe('validateUri', () => {
	it('accepts exact https URLs', () => {
		expect(validateUri('https://app.example.com/cb')).toBeNull();
	});
	it('rejects http, wildcards, fragments, userinfo, whitespace', () => {
		expect(validateUri('http://app.example.com/cb')).toBe('https');
		expect(validateUri('https://*.example.com/cb')).toBe('wildcard');
		expect(validateUri('https://a.example.com/cb#x')).toBe('fragment');
		expect(validateUri('https://u:p@a.example.com/cb')).toBe('userinfo');
		expect(validateUri('https://a.example.com/a b')).toBe('whitespace');
		expect(validateUri('nonsense')).toBe('invalid');
		expect(validateUri('')).toBe('empty');
	});
	it('allows local http only when enabled', () => {
		expect(validateUri('http://localhost:3000/cb')).toBe('https');
		expect(validateUri('http://localhost:3000/cb', true)).toBeNull();
		expect(validateUri('http://evil.example.com/cb', true)).toBe('https');
	});
});

describe('parseUriLines / firstUriError', () => {
	it('trims and de-duplicates', () => {
		expect(parseUriLines(' https://a.de/x \n\nhttps://a.de/x\nhttps://b.de/y')).toEqual([
			'https://a.de/x',
			'https://b.de/y'
		]);
	});
	it('reports the first invalid entry', () => {
		expect(firstUriError(['https://a.de/x', 'http://b.de'])).toEqual({
			uri: 'http://b.de',
			error: 'https'
		});
		expect(firstUriError(['https://a.de/x'])).toBeNull();
	});
});

describe('normalizeRequiredScopes', () => {
	it('keeps canonical order, drops openid, duplicates and unknown scopes', () => {
		expect(normalizeRequiredScopes(['roles', 'openid', 'email', 'email', 'admin'])).toEqual([
			'email',
			'roles'
		]);
	});
});
