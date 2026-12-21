import { apiClient } from './client';

export interface SessionInfo {
	id: number;
	user_agent: string;
	ip: string;
	created_at: string | number;
	last_seen_at?: string | number;
	is_current: boolean;
}

export interface Grant {
	client_id: string;
	name: string;
	logo_url: string | null;
	granted_at: string;
	last_used_at: string;
	scopes: string[];
}

export interface AuditUser {
	sub: string;
	email?: string | null;
	display_name?: string | null;
}

export interface AuditEvent {
	id: string;
	timestamp: string;
	event_type: string;
	actor: AuditUser | null;
	subject: AuditUser | null;
	client: { id: string; name: string } | null;
	ip: string | null;
	user_agent: string;
	data: Record<string, unknown>;
}

export interface AuditPage {
	items: AuditEvent[];
	total: number;
	page: number;
	page_size: number;
}

export interface AuditFilter {
	page: number;
	pageSize?: number;
	eventType?: string;
	user?: string;
	client?: string;
	dateFrom?: string;
	dateTo?: string;
}

/** Event types emitted by the backend (`audit.models.AuditEvent.Type`). */
export const EVENT_TYPES = [
	'login_success',
	'login_failure',
	'mfa_success',
	'mfa_failure',
	'logout',
	'signup',
	'email_verified',
	'email_changed',
	'password_changed',
	'password_reset',
	'authenticator_added',
	'authenticator_removed',
	'recovery_codes_regenerated',
	'recovery_code_used',
	'session_revoked',
	'oidc_authorization_granted',
	'oidc_token_refresh_denied',
	'oidc_token_revoked',
	'user_created',
	'user_updated',
	'user_deactivated',
	'user_deleted',
	'mfa_reset',
	'group_changed',
	'app_created',
	'app_changed',
	'app_deleted',
	'app_secret_rotated',
	'app_owners_changed',
	'app_groups_changed',
	'backchannel_logout_sent',
	'backchannel_logout_failed',
	'mail_delivery_failed',
	'signup_blocked',
	'unverified_users_pruned'
] as const;

function qs(params: Record<string, string | number | undefined>): string {
	const p = new URLSearchParams();
	for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '') p.set(k, String(v));
	return p.toString();
}

export const sessionsApi = {
	myGrants: () => apiClient.get<Grant[]>('/me/grants'),
	revokeMyGrant: (clientId: string) =>
		apiClient.delete(`/me/grants/${encodeURIComponent(clientId)}`),
	myAudit: (f: AuditFilter) =>
		apiClient.get<AuditPage>(
			`/me/audit?${qs({ page: f.page, page_size: f.pageSize ?? 25, event_type: f.eventType })}`
		),
	audit: (f: AuditFilter) =>
		apiClient.get<AuditPage>(
			`/audit?${qs({
				page: f.page,
				page_size: f.pageSize ?? 25,
				event_type: f.eventType,
				user: f.user,
				client: f.client,
				date_from: f.dateFrom,
				date_to: f.dateTo
			})}`
		),
	userSessions: (sub: string) => apiClient.get<SessionInfo[]>(`/users/${sub}/sessions`),
	revokeUserSession: (sub: string, id: number) => apiClient.delete(`/users/${sub}/sessions/${id}`),
	revokeUserSessions: (sub: string) => apiClient.delete(`/users/${sub}/sessions`),
	userGrants: (sub: string) => apiClient.get<Grant[]>(`/users/${sub}/grants`),
	revokeUserGrant: (sub: string, clientId: string) =>
		apiClient.delete(`/users/${sub}/grants/${encodeURIComponent(clientId)}`)
};
