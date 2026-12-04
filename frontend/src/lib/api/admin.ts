import { apiClient } from './client';

export interface AdminUser {
	id: number;
	username: string;
	email: string;
	is_staff: boolean;
	is_active: boolean;
	groups: string[]; // role names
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
}

export interface UpdateUserData {
	is_staff?: boolean;
	is_active?: boolean;
	groups?: number[];
}

export interface CreateUserData {
	username: string;
	email: string;
	password: string;
	is_staff: boolean;
	is_active: boolean;
	groups: number[];
}

export interface CreateRoleData {
	name: string;
	permissions: number[];
}

export interface UpdateRoleData {
	name?: string;
	permissions?: number[];
}

export const adminApi = {
	listUsers: () => apiClient.get<AdminUser[]>('/users'),

	createUser: (data: CreateUserData) => apiClient.post<AdminUser>('/users', data),

	updateUser: (userId: number, data: UpdateUserData) =>
		apiClient.patch<AdminUser>(`/users/${userId}`, data),

	deleteUser: (userId: number) => apiClient.delete<void>(`/users/${userId}`),

	listRoles: () => apiClient.get<AdminRole[]>('/groups'),

	createRole: (data: CreateRoleData) => apiClient.post<AdminRole>('/groups', data),

	updateRole: (roleId: number, data: UpdateRoleData) =>
		apiClient.patch<AdminRole>(`/groups/${roleId}`, data),

	deleteRole: (roleId: number) => apiClient.delete<void>(`/groups/${roleId}`),

	listPermissions: () => apiClient.get<AdminPermission[]>('/permissions')
};
