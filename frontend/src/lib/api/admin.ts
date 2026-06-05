import { apiClient } from './client';

export interface AdminUser {
	id: number;
	username: string;
	email: string;
	is_staff: boolean;
	is_active: boolean;
	groups: string[]; // role names
	mfa_method: 'email' | 'totp';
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
	listUsers: (token: string) => apiClient.get<AdminUser[]>('/users', token),

	createUser: (token: string, data: CreateUserData) =>
		apiClient.post<AdminUser>('/users', data, token),

	updateUser: (token: string, userId: number, data: UpdateUserData) =>
		apiClient.patch<AdminUser>(`/users/${userId}`, data, token),

	deleteUser: (token: string, userId: number) => apiClient.delete<void>(`/users/${userId}`, token),

	resetUserTotp: (token: string, userId: number) =>
		apiClient.delete<AdminUser>(`/users/${userId}/totp`, token),

	listRoles: (token: string) => apiClient.get<AdminRole[]>('/groups', token),

	createRole: (token: string, data: CreateRoleData) =>
		apiClient.post<AdminRole>('/groups', data, token),

	updateRole: (token: string, roleId: number, data: UpdateRoleData) =>
		apiClient.patch<AdminRole>(`/groups/${roleId}`, data, token),

	deleteRole: (token: string, roleId: number) => apiClient.delete<void>(`/groups/${roleId}`, token),

	listPermissions: (token: string) => apiClient.get<AdminPermission[]>('/permissions', token)
};
