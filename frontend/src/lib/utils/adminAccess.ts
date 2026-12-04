import { auth } from '#lib/stores/auth.svelte';

/** Name of the built-in administrator group (see backend `apps_registry.models.ADMIN_GROUP`). */
export const ADMIN_GROUP = 'Chepri-Admins';

/** Mirrors the backend rule: Django permission **or** membership in `Chepri-Admins`. */
export function can(permission: string): boolean {
	return auth.hasPermission(permission) || auth.hasGroup(ADMIN_GROUP);
}
