import { errorKey, type AuthResult } from '#lib/api/allauth';

/** Translation key for a failed allauth result, or null if there is nothing to show. Always generic. */
export function failureKey(result: AuthResult): string | null {
	if (result.kind === 'invalid' || result.kind === 'forbidden') {
		return errorKey(result.errors) ?? 'auth_error.invalid';
	}
	if (result.kind === 'not_found' || result.kind === 'gone' || result.kind === 'error') {
		return 'auth_error.unexpected';
	}
	return null;
}
