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
