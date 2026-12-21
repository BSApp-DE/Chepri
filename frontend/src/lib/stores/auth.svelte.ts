import { browser } from '$app/env';
import { authApi, type User } from '#lib/api/auth';
import { allauth, type AuthResult, type FlowId } from '#lib/api/allauth';
import type { SignupProtection } from '#lib/utils/pow';

/** Flows the UI can currently handle after the password step. */
export type PendingFlow = Extract<
	FlowId,
	| 'verify_email'
	| 'login_by_code'
	| 'mfa_authenticate'
	| 'reauthenticate'
	| 'mfa_reauthenticate'
	| 'mfa_signup_webauthn'
>;

const HANDLED: ReadonlySet<string> = new Set<PendingFlow>([
	'verify_email',
	'login_by_code',
	'mfa_authenticate',
	'reauthenticate',
	'mfa_reauthenticate',
	'mfa_signup_webauthn'
]);

class AuthStore {
	user = $state<User | null>(null);
	initialized = $state(false);
	loading = $state(false);
	pendingFlow = $state<PendingFlow | null>(null);
	/** Authenticator types usable in the pending `mfa_authenticate` stage (totp, recovery_codes, webauthn). */
	mfaTypes = $state<string[]>([]);

	get isAuthenticated() {
		return this.user !== null;
	}

	get hasPendingFlow() {
		return this.pendingFlow !== null;
	}

	hasPermission(permission: string): boolean {
		return this.user?.permissions.includes(permission) ?? false;
	}

	hasGroup(group: string): boolean {
		return this.user?.groups.includes(group) ?? false;
	}

	/** Restore auth state from the server session (survives reloads). */
	async init() {
		if (browser) {
			// Migration: tokens were stored in localStorage before the allauth switch.
			localStorage.removeItem('access_token');
			localStorage.removeItem('refresh_token');
		}
		try {
			await this.apply(await allauth.getSession());
		} catch {
			this.user = null;
			this.pendingFlow = null;
		} finally {
			this.initialized = true;
		}
	}

	/** Translate an allauth result into store state. Returns the result for UI error handling. */
	async apply<D>(result: AuthResult<D>): Promise<AuthResult<D>> {
		switch (result.kind) {
			case 'authenticated':
				// Load the user first and flip user/pendingFlow together: while `me()` is in flight the
				// store must not look "unauthenticated without pending flow" (step pages would then
				// bounce to /login and drop `?next=`).
				{
					const me = await authApi.me();
					this.user = me;
					this.pendingFlow = null;
					this.mfaTypes = [];
				}
				break;
			case 'pending':
				this.user = null;
				this.pendingFlow = HANDLED.has(result.pending?.id ?? '')
					? (result.pending!.id as PendingFlow)
					: null;
				this.mfaTypes =
					result.pending?.id === 'mfa_authenticate' ? (result.pending.types ?? []) : [];
				break;
			case 'unauthenticated':
			case 'gone':
				this.user = null;
				this.pendingFlow = null;
				this.mfaTypes = [];
				break;
		}
		return result;
	}

	private async run<D>(fn: () => Promise<AuthResult<D>>): Promise<AuthResult<D>> {
		this.loading = true;
		try {
			return await this.apply(await fn());
		} finally {
			this.loading = false;
		}
	}

	login(email: string, password: string) {
		return this.run(() => allauth.login({ email, password }));
	}

	/** Passwordless login with an already obtained WebAuthn credential (passkey). */
	loginWithPasskey(credential: unknown) {
		return this.run(() => allauth.webauthnLogin(credential));
	}

	/** WebAuthn as 2nd factor while `mfa_authenticate` is pending. */
	submitWebauthn(credential: unknown) {
		return this.run(() => allauth.webauthnAuthenticate(credential));
	}

	/** Send a fresh e-mail code (allauth rate-limits this). */
	resendCode() {
		return this.run(() =>
			this.pendingFlow === 'verify_email'
				? allauth.resendEmailVerification()
				: allauth.resendLoginCode()
		);
	}

	/** `protection`: proof-of-work payload + honeypot (`utils/pow.ts`). */
	signup(email: string, password: string, protection: SignupProtection) {
		return this.run(() => allauth.signup({ email, password, ...protection }));
	}

	/** Start a passkey signup; the next pending flow tells which step follows. */
	signupWithPasskey(email: string, protection: SignupProtection) {
		return this.run(() => allauth.webauthnSignup({ email, ...protection }));
	}

	/** Finish the passkey signup with the created credential. */
	finishPasskeySignup(name: string, credential: unknown) {
		return this.run(() => allauth.webauthnSignupFinish(name, credential));
	}

	/** Submit the code for whichever step is pending (e-mail code, TOTP/recovery code, e-mail verification). */
	submitCode(code: string) {
		switch (this.pendingFlow) {
			case 'login_by_code':
				return this.run(() => allauth.confirmLoginCode(code));
			case 'mfa_authenticate':
				return this.run(() => allauth.mfaAuthenticate(code));
			case 'verify_email':
				return this.run(() => allauth.verifyEmail(code));
			default:
				throw new Error('No code step pending');
		}
	}

	/** Reload the user payload (e.g. after authenticators changed). */
	async refreshUser() {
		this.user = await authApi.me();
	}

	/** Abort a pending flow or end the session. */
	async logout() {
		try {
			await allauth.logout();
		} finally {
			this.user = null;
			this.pendingFlow = null;
			this.mfaTypes = [];
		}
	}
}

export const auth = new AuthStore();
