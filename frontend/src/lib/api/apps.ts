import { apiClient, APIError } from './client';

export interface UserRef {
	sub: string;
	email: string;
	display_name: string;
	avatar_url: string | null;
}

export interface GroupRef {
	id: number;
	name: string;
}

export interface ManagedApp {
	id: string;
	display_name: string;
	description: string;
	launch_url: string;
	logo_url: string | null;
	show_in_portal: boolean;
	type: 'confidential' | 'public';
	redirect_uris: string[];
	post_logout_redirect_uris: string[];
	restrict_to_groups: number[];
	owners: UserRef[];
	offline_grace_hours: number;
	backchannel_logout_uri: string;
	backchannel_logout_session_required: boolean;
	/** User must approve on the consent screen (switching off: Chepri admins only). */
	require_consent: boolean;
	/** Scopes the user cannot deselect (`openid` is always required and not listed). */
	required_scopes: string[];
	can_manage_all: boolean;
	can_create: boolean;
}

export interface CreatedApp extends ManagedApp {
	/** Plaintext secret, delivered exactly once (null for public clients). */
	client_secret: string | null;
}

export interface AppRole {
	id: number;
	key: string;
	name: string;
	description: string;
	users: UserRef[];
	groups: GroupRef[];
}

export interface CreateAppData {
	display_name: string;
	type: 'confidential' | 'public';
	redirect_uris: string[];
}

export interface UpdateAppData {
	display_name?: string;
	description?: string;
	launch_url?: string;
	show_in_portal?: boolean;
	offline_grace_hours?: number;
	backchannel_logout_uri?: string;
	backchannel_logout_session_required?: boolean;
	require_consent?: boolean;
	required_scopes?: string[];
}

const base = (id: string) => `/apps/${encodeURIComponent(id)}`;

/** Server error text (`detail`) of a failed call, if any. */
export function appErrorDetail(e: unknown): string | null {
	if (e instanceof APIError) {
		const d = (e.data as { detail?: unknown } | undefined)?.detail;
		if (typeof d === 'string') return d;
	}
	return null;
}

export const appsApi = {
	list: () => apiClient.get<ManagedApp[]>('/apps'),
	get: (id: string) => apiClient.get<ManagedApp>(base(id)),
	create: (data: CreateAppData) => apiClient.post<CreatedApp>('/apps', data),
	update: (id: string, data: UpdateAppData) => apiClient.patch<ManagedApp>(base(id), data),
	remove: (id: string) => apiClient.delete<void>(base(id)),
	rotateSecret: (id: string) =>
		apiClient.post<{ client_secret: string }>(`${base(id)}/rotate-secret`, {}),
	setRedirectUris: (id: string, uris: string[]) =>
		apiClient.put<{ uris: string[] }>(`${base(id)}/redirect-uris`, { uris }),
	setPostLogoutUris: (id: string, uris: string[]) =>
		apiClient.put<{ uris: string[] }>(`${base(id)}/post-logout-redirect-uris`, { uris }),
	setOwners: (id: string, userSubs: string[]) =>
		apiClient.put<{ owners: UserRef[] }>(`${base(id)}/owners`, { user_subs: userSubs }),
	setAccessGroups: (id: string, ids: number[]) =>
		apiClient.put<{ ids: number[] }>(`${base(id)}/access-groups`, { ids }),
	uploadLogo: (id: string, file: File) => {
		const fd = new FormData();
		fd.append('file', file);
		return apiClient.upload<{ logo_url: string | null }>(`${base(id)}/logo`, fd);
	},
	deleteLogo: (id: string) => apiClient.delete<{ logo_url: string | null }>(`${base(id)}/logo`),
	listRoles: (id: string) => apiClient.get<AppRole[]>(`${base(id)}/roles`),
	createRole: (id: string, data: { key: string; name: string; description: string }) =>
		apiClient.post<AppRole>(`${base(id)}/roles`, data),
	updateRole: (id: string, roleId: number, data: { name?: string; description?: string }) =>
		apiClient.patch<AppRole>(`${base(id)}/roles/${roleId}`, data),
	deleteRole: (id: string, roleId: number) => apiClient.delete<void>(`${base(id)}/roles/${roleId}`),
	setAssignments: (id: string, roleId: number, userSubs: string[], groupIds: number[]) =>
		apiClient.put<AppRole>(`${base(id)}/roles/${roleId}/assignments`, {
			user_subs: userSubs,
			group_ids: groupIds
		}),
	lookupUsers: (q: string) =>
		apiClient.get<UserRef[]>(`/apps/user-lookup?q=${encodeURIComponent(q)}`),
	lookupGroups: () => apiClient.get<GroupRef[]>('/apps/group-lookup')
};
