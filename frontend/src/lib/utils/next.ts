import { safeNext } from './redirect';

/** Validated `?next=` target of the current URL (falls back to `/`). */
export function nextTarget(url: { searchParams: { get(name: string): string | null } }): string {
	return safeNext(url.searchParams.get('next'));
}

type UrlLike = { searchParams: { get(name: string): string | null } };

/**
 * `path` with the (validated) `next` target of `url` appended; `extra` query params come first.
 * Used to carry an OIDC authorize request through login, signup and their sub-steps.
 */
export function withNext(path: string, url: UrlLike, extra: Record<string, string> = {}): string {
	const params = new URLSearchParams(extra);
	const next = safeNext(url.searchParams.get('next'), '');
	if (next) params.set('next', next);
	const query = params.toString();
	return query ? `${path}?${query}` : path;
}

/** Path for a login sub-step that keeps a (validated) `next` target. */
export function loginStep(path: string, url: UrlLike): string {
	return withNext(path, url);
}

const MAX_EMAIL_LENGTH = 254;
// One @, no whitespace/control characters, something on both sides, a dot in the domain.
/* eslint-disable no-control-regex */
const PLAUSIBLE_EMAIL =
	/^[^\s@\u0000-\u001f\u007f]+@[^\s@\u0000-\u001f\u007f]+\.[^\s@\u0000-\u001f\u007f]+$/;
/* eslint-enable no-control-regex */

/**
 * E-mail address suggested by the app via OIDC `login_hint` (only from an authorize URL in a
 * validated `next`). Untrusted input: it only prefills an editable field, is never submitted
 * automatically and never sent to any endpoint by itself. Anything implausible yields `''`.
 */
export function loginHintFromNext(target: string): string {
	if (!target.startsWith('/identity/o/authorize')) return '';
	let hint: string | null;
	try {
		hint = new URL(target, 'https://chepri.invalid').searchParams.get('login_hint');
	} catch {
		return '';
	}
	const value = (hint ?? '').trim();
	if (!value || value.length > MAX_EMAIL_LENGTH) return '';
	if (!PLAUSIBLE_EMAIL.test(value)) return '';
	return value;
}

/** Backend-served paths (OIDC provider) that the SPA router must not handle. */
const BACKEND_PREFIXES = ['/identity/', '/.well-known/', '/django-admin/'];

export function isBackendPath(target: string): boolean {
	return BACKEND_PREFIXES.some((p) => target.startsWith(p));
}

/**
 * Navigate to a validated `next` target. OIDC authorize URLs are served by Django, so they need
 * a full page load; `goto()` would render the SPA's 404 page.
 */
export function followNext(
	target: string,
	goto: (url: string, opts?: { replaceState?: boolean }) => unknown
) {
	if (isBackendPath(target)) {
		window.location.assign(target);
		return;
	}
	void goto(target, { replaceState: true });
}

/**
 * Client identity requested by an OIDC authorize URL in `next` (for the app banner on the login
 * pages). Untrusted input: only used as query values for the public client-info endpoint, which
 * answers only for registered client/redirect pairs.
 */
export function oidcClientFromNext(
	target: string
): { clientId: string; redirectUri: string } | null {
	if (!target.startsWith('/identity/o/authorize')) return null;
	try {
		const params = new URL(target, 'https://chepri.invalid').searchParams;
		const clientId = params.get('client_id');
		const redirectUri = params.get('redirect_uri');
		return clientId && redirectUri ? { clientId, redirectUri } : null;
	} catch {
		return null;
	}
}
