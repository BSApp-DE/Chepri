import { apiClient } from './client';
import type { User } from './auth';

export interface UpdateProfileData {
	display_name?: string;
	first_name?: string;
	last_name?: string;
	locale?: 'de' | 'en';
}

export const profileApi = {
	update: (data: UpdateProfileData) => apiClient.patch<User>('/auth/profile', data)
};
