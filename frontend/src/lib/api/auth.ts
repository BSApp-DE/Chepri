import { apiClient } from './client';

/** Payload of `GET /api/auth/me` (backend `UserSchema`). */
export interface User {
	id: number;
	sub: string;
	username: string;
	email: string;
	first_name: string;
	last_name: string;
	display_name: string;
	locale: string;
	avatar_url: string | null;
	is_staff: boolean;
	groups: string[];
	permissions: string[];
	mfa_enabled: boolean;
	has_usable_password: boolean;
	manages_apps: boolean;
}

export const authApi = {
	me: () => apiClient.get<User>('/auth/me')
};
