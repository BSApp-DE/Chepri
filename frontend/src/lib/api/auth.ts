import { apiClient } from './client';

export interface TokenPair {
	access: string;
	refresh: string;
}

export interface MFARequired {
	mfa_token: string;
	method: 'email' | 'totp';
}

export interface TOTPSetup {
	secret: string;
	uri: string;
}

export interface User {
	id: number;
	username: string;
	email: string;
	is_staff: boolean;
	groups: string[];
	permissions: string[];
	mfa_method: 'email' | 'totp';
}

export const authApi = {
	login: (username: string, password: string) =>
		apiClient.post<MFARequired>('/auth/login', { username, password }),

	verifyMfa: (mfa_token: string, pin: string) =>
		apiClient.post<TokenPair>('/auth/mfa/verify', { mfa_token, pin }),

	refresh: (refreshToken: string) =>
		apiClient.post<TokenPair>('/token/refresh', { refresh: refreshToken }),

	register: (username: string, email: string, password: string, password_confirm: string) =>
		apiClient.post<User>('/auth/register', { username, email, password, password_confirm }),

	me: (token: string) => apiClient.get<User>('/auth/me', token),

	totpSetup: (token: string) => apiClient.post<TOTPSetup>('/auth/totp/setup', {}, token),

	totpConfirm: (pin: string, token: string) =>
		apiClient.post<{ detail: string; mfa_method: string }>('/auth/totp/confirm', { pin }, token),

	totpDisable: (token: string) =>
		apiClient.delete<{ detail: string; mfa_method: string }>('/auth/totp', token)
};
