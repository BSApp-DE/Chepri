import { apiClient } from './client';

export interface ClientInfo {
	display_name: string;
	logo_url: string | null;
}

export const oidcApi = {
	/** Public branding of a registered client/redirect pair (404 otherwise). */
	clientInfo: (clientId: string, redirectUri: string) =>
		apiClient.get<ClientInfo>(
			`/oidc/client-info?client_id=${encodeURIComponent(clientId)}&redirect_uri=${encodeURIComponent(redirectUri)}`
		)
};
