import { auth } from '#lib/stores/auth.svelte';

/** Name of the built-in administrator group (see backend `apps_registry.models.ADMIN_GROUP`). */
export const ADMIN_GROUP = 'Chepri-Admins';

/** Mirrors the backend rule: Django permission **or** membership in `Chepri-Admins`. */
export function can(permission: string): boolean {
	return auth.hasPermission(permission) || auth.hasGroup(ADMIN_GROUP);
}

/** Django permission that lets a user manage every app (backend `apps_registry.models.MANAGE_ALL`). */
export const MANAGE_ALL = 'apps_registry.manage_all_clients';

/** Developer permission: register new apps and manage/delete own ones (backend `CREATE_CLIENTS`). */
export const CREATE_CLIENTS = 'apps_registry.create_clients';
