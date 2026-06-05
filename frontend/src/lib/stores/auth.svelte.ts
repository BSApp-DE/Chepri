import { browser } from '$app/environment';
import { authApi, type User } from '$lib/api/auth';
import { APIError } from '$lib/api/client';

class AuthStore {
	accessToken = $state<string | null>(null);
	refreshToken = $state<string | null>(null);
	user = $state<User | null>(null);
	loading = $state(false);
	initialized = $state(false);

	// MFA step state (transient — not persisted)
	mfaToken = $state<string | null>(null);
	mfaMethod = $state<'email' | 'totp' | null>(null);

	get isAuthenticated() {
		return this.accessToken !== null;
	}

	get mfaPending() {
		return this.mfaToken !== null;
	}

	hasPermission(permission: string): boolean {
		return this.user?.permissions.includes(permission) ?? false;
	}

	hasGroup(group: string): boolean {
		return this.user?.groups.includes(group) ?? false;
	}

	constructor() {
		if (browser) {
			this.accessToken = localStorage.getItem('access_token');
			this.refreshToken = localStorage.getItem('refresh_token');
		}
	}

	async init() {
		if (!this.accessToken) {
			this.initialized = true;
			return;
		}
		try {
			this.user = await authApi.me(this.accessToken);
		} catch (e) {
			if (e instanceof APIError && e.status === 401) {
				const ok = await this.tryRefresh();
				if (!ok) this.clear();
			}
		} finally {
			this.initialized = true;
		}
	}

	async tryRefresh(): Promise<boolean> {
		if (!this.refreshToken) return false;
		try {
			const tokens = await authApi.refresh(this.refreshToken);
			this._storeTokens(tokens.access, tokens.refresh);
			this.user = await authApi.me(tokens.access);
			return true;
		} catch {
			return false;
		}
	}

	/** Step 1: validate credentials → triggers MFA challenge. */
	async login(username: string, password: string): Promise<void> {
		this.loading = true;
		try {
			const result = await authApi.login(username, password);
			this.mfaToken = result.mfa_token;
			this.mfaMethod = result.method;
		} finally {
			this.loading = false;
		}
	}

	/** Step 2: submit MFA PIN → get JWT tokens. */
	async verifyMfa(pin: string): Promise<void> {
		if (!this.mfaToken) throw new Error('No MFA token');
		this.loading = true;
		try {
			const tokens = await authApi.verifyMfa(this.mfaToken, pin);
			this._storeTokens(tokens.access, tokens.refresh);
			this.user = await authApi.me(tokens.access);
			this.mfaToken = null;
			this.mfaMethod = null;
		} finally {
			this.loading = false;
		}
	}

	cancelMfa() {
		this.mfaToken = null;
		this.mfaMethod = null;
	}

	async register(username: string, email: string, password: string, passwordConfirm: string) {
		this.loading = true;
		try {
			return await authApi.register(username, email, password, passwordConfirm);
		} finally {
			this.loading = false;
		}
	}

	logout() {
		this.clear();
	}

	private _storeTokens(access: string, refresh: string) {
		this.accessToken = access;
		this.refreshToken = refresh;
		if (browser) {
			localStorage.setItem('access_token', access);
			localStorage.setItem('refresh_token', refresh);
		}
	}

	private clear() {
		this.accessToken = null;
		this.refreshToken = null;
		this.user = null;
		if (browser) {
			localStorage.removeItem('access_token');
			localStorage.removeItem('refresh_token');
		}
	}
}

export const auth = new AuthStore();
