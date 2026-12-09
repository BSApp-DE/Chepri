const BASE = 'https://chepri.invalid';
const FALLBACK = '/';

/**
 * Accept only same-origin relative paths for post-login redirects (no open redirect).
 * Anything else — absolute URLs, protocol-relative `//host`, backslash tricks,
 * control characters, (multiply) encoded variants — yields `fallback`.
 */
export function safeNext(raw: string | null | undefined, fallback: string = FALLBACK): string {
	if (typeof raw !== 'string' || raw === '' || raw.length > 2048) return fallback;

	// Check the raw value and every decoding stage (blocks %2F%2Fevil.com, %252F…).
	let value = raw;
	for (let i = 0; i < 4; i++) {
		if (!isSafeStage(value)) return fallback;
		let decoded: string;
		try {
			decoded = decodeURIComponent(value);
		} catch {
			return fallback;
		}
		if (decoded === value) break;
		value = decoded;
	}
	if (!isSafeStage(value)) return fallback;

	try {
		const url = new URL(raw, BASE);
		if (url.origin !== BASE) return fallback;
	} catch {
		return fallback;
	}
	return raw;
}

function isSafeStage(v: string): boolean {
	// eslint-disable-next-line no-control-regex
	if (/[\u0000-\u001f\u007f\\]/.test(v)) return false;
	if (!v.startsWith('/')) return false;
	return !v.startsWith('//');
}
