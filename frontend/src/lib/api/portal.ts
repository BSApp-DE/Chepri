import { apiClient } from './client';

export interface PortalApp {
	id: string;
	display_name: string;
	description: string;
	launch_url: string;
	logo_url: string | null;
}

export const portalApi = {
	apps: () => apiClient.get<PortalApp[]>('/portal/apps')
};
