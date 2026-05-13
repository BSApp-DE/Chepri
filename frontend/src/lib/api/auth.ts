import { apiClient } from './client';

export interface TokenPair {
	access: string;
	refresh: string;
}

export interface User {
	id: number;
	username: string;
	email: string;
	is_staff: boolean;
	groups: string[];
	permissions: string[];
}

export const authApi = {
	login: (username: string, password: string) =>
		apiClient.post<TokenPair>('/token/pair', { username, password }),

	refresh: (refreshToken: string) =>
		apiClient.post<Pick<TokenPair, 'access'>>('/token/refresh', { refresh: refreshToken }),

	register: (username: string, email: string, password: string, password_confirm: string) =>
		apiClient.post<User>('/auth/register', { username, email, password, password_confirm }),

	me: (token: string) => apiClient.get<User>('/auth/me', token)
};
