import { apiClient } from './client';
import type { User } from './auth';

export interface UpdateProfileData {
	display_name?: string;
	first_name?: string;
	last_name?: string;
	locale?: 'de' | 'en';
}

export const profileApi = {
	update: (data: UpdateProfileData) => apiClient.patch<User>('/me/profile', data),
	uploadAvatar: (file: File) => {
		const form = new FormData();
		form.append('file', file);
		return apiClient.upload<{ avatar_url: string | null }>('/me/avatar', form);
	},
	deleteAvatar: () => apiClient.delete<{ avatar_url: string | null }>('/me/avatar')
};
