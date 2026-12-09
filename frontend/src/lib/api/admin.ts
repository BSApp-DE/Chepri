import { apiClient, APIError } from './client';
import type { AuthResult, Flow } from './allauth';

export interface AdminGroupRef {
	id: number;
	name: string;
}

export interface AdminAppRole {
	app_id: string;
	app_name: string;
	role_key: string;
	role_name: string;
	via: string; // 'user' or the group name
}

export interface AdminUser {
	sub: string;
	username: string;
	email: string;
	email_verified: boolean;
	display_name: string;
	first_name: string;
	last_name: string;
	locale: string;
	avatar_url: string | null;
	is_active: boolean;
	is_staff: boolean; // read-only
	is_superuser: boolean; // read-only
	is_self: boolean;
	groups: AdminGroupRef[];
	mfa_methods: string[]; // totp | webauthn | recovery_codes
	last_login: string | null;
	date_joined: string;
	app_roles: AdminAppRole[];
}

export interface AdminUserPage {
	items: AdminUser[];
	total: number;
	page: number;
	page_size: number;
}

export interface AdminPermission {
	id: number;
	name: string;
	codename: string;
	app_label: string;
}

export interface AdminRole {
	id: number;
	name: string;
	permissions: AdminPermission[];
	members_count: number;
	protected: boolean;
}

export interface AdminMember {
	sub: string;
	email: string;
	display_name: string;
	is_active: boolean;
}

export interface UpdateUserData {
	username?: string;
	display_name?: string;
	first_name?: string;
	last_name?: string;
	locale?: string;
	is_active?: boolean;
	groups?: number[];
}

export interface CreateUserData {
	email: string;
	display_name: string;
	locale: string;
	is_active: boolean;
	groups: number[];
}

export interface AdminEmail {
	id: number;
	email: string;
	primary: boolean;
	verified: boolean;
}

export interface AdminAuthenticator {
	id: number;
	type: 'totp' | 'webauthn';
	name: string;
	created_at: string;
	last_used_at: string | null;
}

export interface RoleData {
	name?: string;
	permissions?: number[];
}

/** Backend error code (`detail`) of a failed admin call, e.g. `last_admin`; `null` if unknown. */
export function adminErrorCode(e: unknown): string | null {
	if (e instanceof APIError) {
		const d = (e.data as { detail?: unknown } | undefined)?.detail;
		if (typeof d === 'string') return d;
	}
	return null;
}

/**
 * Runs a sensitive admin call. A `401 reauth_required` becomes an `AuthResult` so that
 * `reauth.guarded()` can open the re-authentication prompt and retry the action.
 */
async function reauthCall<T>(call: () => Promise<T>): Promise<AuthResult<T>> {
	try {
		return { kind: 'ok', status: 200, data: await call() };
	} catch (e) {
		if (e instanceof APIError) {
			if (e.status === 401 && adminErrorCode(e) === 'reauth_required') {
				const flows = ((e.data as { flows?: Flow[] }).flows ?? []) as Flow[];
				return { kind: 'reauth_required', flows };
			}
		}
		throw e; // other errors keep their `detail` code for `adminErrorCode()`
	}
}

export const adminApi = {
	listUsers: (params: { q?: string; page?: number; pageSize?: number } = {}) => {
		const qs = new URLSearchParams();
		if (params.q) qs.set('q', params.q);
		qs.set('page', String(params.page ?? 1));
		qs.set('page_size', String(params.pageSize ?? 25));
		return apiClient.get<AdminUserPage>(`/users?${qs}`);
	},

	getUser: (sub: string) => apiClient.get<AdminUser>(`/users/${sub}`),

	createUser: (data: CreateUserData) => apiClient.post<AdminUser>('/users', data),

	updateUser: (sub: string, data: UpdateUserData) =>
		apiClient.patch<AdminUser>(`/users/${sub}`, data),

	deactivateUser: (sub: string) => apiClient.post<AdminUser>(`/users/${sub}/deactivate`, {}),

	resendInvitation: (sub: string) => apiClient.post<void>(`/users/${sub}/resend-verification`, {}),

	deleteUser: (sub: string) => apiClient.delete<void>(`/users/${sub}`),

	/**
	 * Needs a recent admin re-authentication: answers with an `AuthResult` so that
	 * `reauth.guarded()` can open the re-authentication prompt and retry.
	 */
	resetMfa: async (sub: string): Promise<AuthResult<AdminUser>> => {
		try {
			const user = await apiClient.post<AdminUser>(`/users/${sub}/reset-mfa`, {});
			return { kind: 'ok', status: 200, data: user };
		} catch (e) {
			if (e instanceof APIError) {
				if (e.status === 401 && adminErrorCode(e) === 'reauth_required') {
					const flows = ((e.data as { flows?: Flow[] }).flows ?? []) as Flow[];
					return { kind: 'reauth_required', flows };
				}
				return { kind: 'error', status: e.status };
			}
			throw e;
		}
	},

	listEmails: (sub: string) => apiClient.get<AdminEmail[]>(`/users/${sub}/emails`),

	addEmail: (sub: string, email: string) =>
		reauthCall(() => apiClient.post<AdminEmail[]>(`/users/${sub}/emails`, { email })),

	verifyEmail: (sub: string, id: number) =>
		reauthCall(() => apiClient.post<AdminEmail[]>(`/users/${sub}/emails/${id}/verify`, {})),

	makeEmailPrimary: (sub: string, id: number) =>
		reauthCall(() => apiClient.post<AdminEmail[]>(`/users/${sub}/emails/${id}/primary`, {})),

	deleteEmail: (sub: string, id: number) =>
		reauthCall(() => apiClient.delete<AdminEmail[]>(`/users/${sub}/emails/${id}`)),

	listAuthenticators: (sub: string) =>
		apiClient.get<AdminAuthenticator[]>(`/users/${sub}/authenticators`),

	deleteAuthenticator: (sub: string, id: number) =>
		reauthCall(() => apiClient.delete<void>(`/users/${sub}/authenticators/${id}`)),

	forcePasswordReset: (sub: string) =>
		reauthCall(() => apiClient.post<void>(`/users/${sub}/force-password-reset`, {})),

	removeAvatar: (sub: string) => apiClient.post<AdminUser>(`/users/${sub}/avatar/remove`, {}),

	listRoles: () => apiClient.get<AdminRole[]>('/groups'),

	createRole: (data: RoleData) => apiClient.post<AdminRole>('/groups', data),

	updateRole: (roleId: number, data: RoleData) =>
		apiClient.patch<AdminRole>(`/groups/${roleId}`, data),

	deleteRole: (roleId: number) => apiClient.delete<void>(`/groups/${roleId}`),

	listMembers: (roleId: number) => apiClient.get<AdminMember[]>(`/groups/${roleId}/members`),

	setMembers: (roleId: number, userSubs: string[]) =>
		apiClient.put<AdminRole>(`/groups/${roleId}/members`, { user_subs: userSubs }),

	listPermissions: () => apiClient.get<AdminPermission[]>('/permissions')
};
