import type { Challenge } from 'altcha/lib';
import { apiClient } from './client';

export const signupApi = {
	/** Signed proof-of-work challenge (self-hosted ALTCHA, Issue #42). */
	challenge: () => apiClient.get<Challenge>('/signup/challenge')
};
