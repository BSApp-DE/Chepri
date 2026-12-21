import { rawRequest } from './client';

const BASE = '/_allauth/browser/v1';

export type FlowId =
	| 'verify_email'
	| 'login'
	| 'login_by_code'
	| 'signup'
	| 'mfa_authenticate'
	| 'reauthenticate'
	| 'mfa_reauthenticate'
	| 'mfa_trust'
	| 'mfa_signup_webauthn'
	| 'password_reset_by_code'
	| 'provider_redirect'
	| 'provider_signup';

export interface Flow {
	id: FlowId;
	is_pending?: boolean;
	types?: string[];
}

export interface FieldError {
	message: string;
	code: string;
	param?: string;
}

export interface AllauthUser {
	id?: number | string;
	display?: string;
	email?: string;
	username?: string;
	has_usable_password?: boolean;
}

/** Discriminated union over every outcome of an allauth headless call. */
export type AuthResult<D = unknown> =
	| { kind: 'ok'; status: 200 | 201 | 204; data: D; meta?: Record<string, unknown> }
	| { kind: 'authenticated'; user: AllauthUser }
	| { kind: 'pending'; flows: Flow[]; pending: Flow | null }
	| { kind: 'unauthenticated'; flows: Flow[] }
	| { kind: 'reauth_required'; flows: Flow[] }
	| { kind: 'invalid'; errors: FieldError[] }
	| { kind: 'forbidden'; errors: FieldError[] }
	| { kind: 'not_found'; meta?: Record<string, unknown>; data?: D }
	| { kind: 'gone' }
	| { kind: 'error'; status: number }
	/** The user dismissed the re-authentication prompt. */
	| { kind: 'cancelled' };

interface Envelope {
	status?: number;
	data?: Record<string, unknown> & { flows?: Flow[]; user?: AllauthUser };
	meta?: Record<string, unknown> & { is_authenticated?: boolean };
	errors?: FieldError[];
}

function interpret<D>(status: number, body: unknown): AuthResult<D> {
	const env = (body ?? {}) as Envelope;
	switch (status) {
		case 200:
		case 201:
		case 204:
			if (env.meta?.is_authenticated && env.data?.user) {
				return { kind: 'authenticated', user: env.data.user };
			}
			return { kind: 'ok', status, data: env.data as D, meta: env.meta };
		case 400:
			return { kind: 'invalid', errors: env.errors ?? [] };
		case 401: {
			const flows = env.data?.flows ?? [];
			const pending = flows.find((f) => f.is_pending) ?? null;
			if (pending) return { kind: 'pending', flows, pending };
			// still signed in, but the action needs a fresh password/MFA confirmation
			if (env.meta?.is_authenticated) return { kind: 'reauth_required', flows };
			return { kind: 'unauthenticated', flows };
		}
		case 403:
			return { kind: 'forbidden', errors: env.errors ?? [] };
		case 404:
			return { kind: 'not_found', meta: env.meta, data: env.data as D };
		case 409:
			return { kind: 'error', status };
		case 410:
			return { kind: 'gone' };
		default:
			return { kind: 'error', status };
	}
}

async function call<D = unknown>(
	method: string,
	path: string,
	body?: unknown,
	headers?: Record<string, string>
): Promise<AuthResult<D>> {
	const { status, data } = await rawRequest(`${BASE}${path}`, {
		method,
		body: body === undefined ? undefined : JSON.stringify(body),
		headers
	});
	return interpret<D>(status, data);
}

export interface Authenticator {
	type: 'totp' | 'recovery_codes' | 'webauthn';
	created_at?: number;
	last_used_at?: number | null;
	id?: number;
	name?: string;
	total_code_count?: number;
	unused_code_count?: number;
}

export interface UserSession {
	id: number;
	user_agent: string;
	ip: string;
	created_at: number;
	is_current: boolean;
	last_seen_at?: number;
}

export interface EmailAddress {
	email: string;
	primary: boolean;
	verified: boolean;
}

export const allauth = {
	// Session
	getSession: () => call('GET', '/auth/session'),
	logout: () => call('DELETE', '/auth/session'),

	// Login / signup
	login: (body: { email: string; password: string }) => call('POST', '/auth/login', body),
	/** `altcha` + `website`: bot protection (proof of work, honeypot), see `utils/pow.ts`. */
	signup: (body: { email: string; password: string; altcha: string; website: string }) =>
		call('POST', '/auth/signup', body),
	verifyEmail: (key: string) => call('POST', '/auth/email/verify', { key }),
	mfaAuthenticate: (code: string) => call('POST', '/auth/2fa/authenticate', { code }),
	confirmLoginCode: (code: string) => call('POST', '/auth/code/confirm', { code }),
	resendLoginCode: () => call('POST', '/auth/code/resend'),
	resendEmailVerification: () => call('POST', '/auth/email/verify/resend'),
	reauthenticate: (password: string) => call('POST', '/auth/reauthenticate', { password }),
	/** Re-authenticate with a TOTP or recovery code. */
	mfaReauthenticate: (code: string) => call('POST', '/auth/2fa/reauthenticate', { code }),
	webauthnReauthOptions: () =>
		call<{ request_options: unknown }>('GET', '/auth/webauthn/reauthenticate'),
	webauthnReauthenticate: (credential: unknown) =>
		call('POST', '/auth/webauthn/reauthenticate', { credential }),

	// WebAuthn
	/** Options for passwordless (passkey) login. */
	webauthnLoginOptions: () => call<{ request_options: unknown }>('GET', '/auth/webauthn/login'),
	/** Options for WebAuthn as 2nd factor in the pending `mfa_authenticate` stage. */
	webauthnAuthenticateOptions: () =>
		call<{ request_options: unknown }>('GET', '/auth/webauthn/authenticate'),
	webauthnLogin: (credential: unknown) => call('POST', '/auth/webauthn/login', { credential }),
	webauthnAuthenticate: (credential: unknown) =>
		call('POST', '/auth/webauthn/authenticate', { credential }),
	/** Creation options for the pending passkey-signup stage (`mfa_signup_webauthn`). */
	webauthnSignupOptions: () => call<{ creation_options: unknown }>('GET', '/auth/webauthn/signup'),
	/** Start a passkey signup (no password). */
	webauthnSignup: (body: { email: string; altcha: string; website: string }) =>
		call('POST', '/auth/webauthn/signup', body),
	/** Finish a passkey signup with the created credential. */
	webauthnSignupFinish: (name: string, credential: unknown) =>
		call('PUT', '/auth/webauthn/signup', { name, credential }),

	// Password
	requestPasswordReset: (email: string) => call('POST', '/auth/password/request', { email }),
	/** Validate a reset key from the e-mail link before showing the form. */
	validateResetKey: (key: string) =>
		call('GET', '/auth/password/reset', undefined, { 'X-Password-Reset-Key': key }),
	resetPassword: (key: string, password: string) =>
		call('POST', '/auth/password/reset', { key, password }),
	/** `current_password` is omitted for accounts without a usable password (passkey signup). */
	changePassword: (current_password: string | undefined, new_password: string) =>
		call('POST', '/account/password/change', { current_password, new_password }),

	// E-mail addresses
	listEmails: () => call<EmailAddress[]>('GET', '/account/email'),
	addEmail: (email: string) => call<EmailAddress[]>('POST', '/account/email', { email }),
	removeEmail: (email: string) => call('DELETE', '/account/email', { email }),

	// Authenticators
	listAuthenticators: () => call<Authenticator[]>('GET', '/account/authenticators'),
	getTotp: () => call<Authenticator>('GET', '/account/authenticators/totp'),
	activateTotp: (code: string) =>
		call<Authenticator>('POST', '/account/authenticators/totp', { code }),
	deactivateTotp: () => call('DELETE', '/account/authenticators/totp'),
	getRecoveryCodes: () =>
		call<{ unused_codes?: string[] }>('GET', '/account/authenticators/recovery-codes'),
	regenerateRecoveryCodes: () => call('POST', '/account/authenticators/recovery-codes'),
	listWebauthn: () => call<Authenticator[]>('GET', '/account/authenticators/webauthn'),
	/** Creation options for registering an additional passkey. */
	webauthnCreateOptions: () =>
		call<{ creation_options: unknown }>('GET', '/account/authenticators/webauthn'),
	renameWebauthn: (id: number, name: string) =>
		call('PUT', '/account/authenticators/webauthn', { id, name }),
	addWebauthn: (name: string, credential: unknown) =>
		call('POST', '/account/authenticators/webauthn', { name, credential }),
	removeWebauthn: (ids: number[]) =>
		call('DELETE', '/account/authenticators/webauthn', { authenticators: ids }),

	// Sessions
	listSessions: () => call<UserSession[]>('GET', '/auth/sessions'),
	deleteSessions: (ids: number[]) => call('DELETE', '/auth/sessions', { sessions: ids })
};

/** Map allauth error codes to translation keys; unknown codes yield null (use backend `message`). */
const ERROR_KEYS: Record<string, string> = {
	invalid: 'auth_error.invalid',
	required: 'auth_error.required',
	email_password_mismatch: 'auth_error.credentials',
	username_password_mismatch: 'auth_error.credentials',
	too_many_login_attempts: 'auth_error.rate_limit',
	rate_limit_exceeded: 'auth_error.rate_limit',
	incorrect_code: 'auth_error.code',
	invalid_or_expired_key: 'auth_error.key',
	enter_current_password: 'auth_error.wrong_password',
	incorrect_password: 'auth_error.wrong_password',
	password_too_short: 'auth_error.password_weak',
	password_too_common: 'auth_error.password_weak',
	password_entirely_numeric: 'auth_error.password_weak',
	password_too_similar: 'auth_error.password_weak',
	email_taken: 'auth_error.email_taken',
	signup_closed: 'auth_error.signup_closed',
	bot_check_failed: 'auth_error.bot_check',
	signup_limited: 'auth_error.signup_limited',
	last_login_method: 'auth_error.last_method'
};

export function errorKey(errors: FieldError[]): string | null {
	for (const e of errors) if (ERROR_KEYS[e.code]) return ERROR_KEYS[e.code];
	return null;
}
