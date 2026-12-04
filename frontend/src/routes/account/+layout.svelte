<script lang="ts">
	import type { Snippet } from 'svelte';
	import { _ } from 'svelte-i18n';
	import { page } from '$app/state';
	import { Container, Nav, NavItem, NavLink } from '@sveltestrap/sveltestrap';

	let { children }: { children: Snippet } = $props();

	const tabs = [
		{ href: '/account/profile', icon: 'person-gear', key: 'nav.profile' },
		{ href: '/account/security', icon: 'shield-lock', key: 'nav.security_page' },
		{ href: '/account/sessions', icon: 'laptop', key: 'sessions.tab' },
		{ href: '/account/apps', icon: 'grid', key: 'grants.tab' },
		{ href: '/account/activity', icon: 'clock-history', key: 'activity.tab' }
	];
</script>

<Container class="py-4">
	<Nav tabs class="mb-4 flex-nowrap overflow-x-auto">
		{#each tabs as t (t.href)}
			<NavItem>
				<NavLink href={t.href} active={page.url.pathname.startsWith(t.href)} class="text-nowrap">
					<i class="bi bi-{t.icon} me-2"></i>{$_(t.key)}
				</NavLink>
			</NavItem>
		{/each}
	</Nav>

	{@render children()}
</Container>
