/** Client-side mirror of backend `apps_registry/validators.py` (the backend stays authoritative). */

export const MAX_URIS = 20;
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]']);

export type UriError =
	'empty' | 'whitespace' | 'invalid' | 'https' | 'wildcard' | 'fragment' | 'userinfo';

/** `null` if valid. `allowLocalHttp` is for dev builds (backend: only with DEBUG). */
export function validateUri(value: string, allowLocalHttp = false): UriError | null {
	if (!value) return 'empty';
	if (/\s/.test(value)) return 'whitespace';
	if (value.includes('*')) return 'wildcard';
	let url: URL;
	try {
		url = new URL(value);
	} catch {
		return 'invalid';
	}
	if (value.includes('#')) return 'fragment';
	if (url.username || url.password) return 'userinfo';
	const localHttp = url.protocol === 'http:' && allowLocalHttp && LOCAL_HOSTS.has(url.hostname);
	if (url.protocol !== 'https:' && !localHttp) return 'https';
	return null;
}

/** Splits a textarea into trimmed, non-empty, de-duplicated lines. */
export function parseUriLines(text: string): string[] {
	return [
		...new Set(
			text
				.split('\n')
				.map((l) => l.trim())
				.filter(Boolean)
		)
	];
}

/** First invalid line as `{ line, error }`, or `null` if all are valid. */
export function firstUriError(
	uris: string[],
	allowLocalHttp = false
): { uri: string; error: UriError } | null {
	for (const uri of uris) {
		const error = validateUri(uri, allowLocalHttp);
		if (error) return { uri, error };
	}
	return null;
}
