import { safeNext } from './redirect';

/** Validated `?next=` target of the current URL (falls back to `/`). */
export function nextTarget(url: { searchParams: { get(name: string): string | null } }): string {
	return safeNext(url.searchParams.get('next'));
}

/** Path for a login sub-step that keeps a (validated) `next` target. */
export function loginStep(
	path: string,
	url: { searchParams: { get(name: string): string | null } }
): string {
	const raw = url.searchParams.get('next');
	const next = safeNext(raw, '');
	return next ? `${path}?next=${encodeURIComponent(next)}` : path;
}

/** Backend-served paths (OIDC provider) that the SPA router must not handle. */
const BACKEND_PREFIXES = ['/identity/', '/.well-known/'];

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
