import { API_URL } from '#lib/config';

export const CSRF_COOKIE = 'chepri_csrftoken';
const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);

export class APIError extends Error {
	constructor(
		public readonly status: number,
		public readonly data: unknown
	) {
		super(`API Error ${status}`);
	}
}

function readCookie(name: string): string | null {
	if (typeof document === 'undefined') return null;
	for (const part of document.cookie.split(';')) {
		const [k, ...v] = part.trim().split('=');
		if (k === name) return decodeURIComponent(v.join('='));
	}
	return null;
}

/** Low-level request: same-origin session cookie, CSRF header on unsafe methods. Never throws on HTTP status. */
export async function rawRequest(
	endpoint: string,
	options: RequestInit = {}
): Promise<{ status: number; data: unknown }> {
	const method = (options.method ?? 'GET').toUpperCase();
	const headers: Record<string, string> = { Accept: 'application/json' };
	if (typeof options.body === 'string') headers['Content-Type'] = 'application/json';
	if (!SAFE_METHODS.has(method)) {
		const csrf = readCookie(CSRF_COOKIE);
		if (csrf) headers['X-CSRFToken'] = csrf;
	}
	Object.assign(headers, options.headers ?? {});

	const res = await fetch(`${API_URL}${endpoint}`, {
		...options,
		method,
		headers,
		credentials: 'same-origin'
	});
	const data = res.status === 204 ? undefined : await res.json().catch(() => ({}));
	return { status: res.status, data };
}

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
	const { status, data } = await rawRequest(endpoint, options);
	if (status < 200 || status >= 300) throw new APIError(status, data);
	return data as T;
}

export const apiClient = {
	get: <T>(endpoint: string) => request<T>(endpoint, { method: 'GET' }),
	post: <T>(endpoint: string, body: unknown) =>
		request<T>(endpoint, { method: 'POST', body: JSON.stringify(body) }),
	patch: <T>(endpoint: string, body: unknown) =>
		request<T>(endpoint, { method: 'PATCH', body: JSON.stringify(body) }),
	/** Multipart upload; the browser sets the Content-Type boundary itself. */
	upload: <T>(endpoint: string, body: FormData) => request<T>(endpoint, { method: 'POST', body }),
	put: <T>(endpoint: string, body: unknown) =>
		request<T>(endpoint, { method: 'PUT', body: JSON.stringify(body) }),
	delete: <T>(endpoint: string) => request<T>(endpoint, { method: 'DELETE' })
};
