<script lang="ts">
	import type { Snippet } from 'svelte';
	import { _ } from 'svelte-i18n';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { Container, Nav, NavItem, NavLink } from '@sveltestrap/sveltestrap';
	import { auth } from '#lib/stores/auth.svelte';
	import { can, ADMIN_GROUP } from '#lib/utils/adminAccess';

	let { children }: { children: Snippet } = $props();

	const canUsers = $derived(can('users.view_user'));
	const canGroups = $derived(can('auth.view_group'));
	const canAudit = $derived(auth.hasGroup(ADMIN_GROUP));

	$effect(() => {
		if (auth.initialized && !canUsers && !canGroups) goto('/');
	});
</script>

<Container class="py-4">
	<h4 class="mb-4">{$_('admin.title')}</h4>

	<Nav tabs class="mb-4">
		{#if canUsers}
			<NavItem>
				<NavLink href="/admin/users" active={page.url.pathname.startsWith('/admin/users')}>
					<i class="bi bi-people me-2"></i>{$_('admin.tab_users')}
				</NavLink>
			</NavItem>
		{/if}
		{#if canGroups}
			<NavItem>
				<NavLink href="/admin/groups" active={page.url.pathname.startsWith('/admin/groups')}>
					<i class="bi bi-shield-lock me-2"></i>{$_('admin.tab_roles')}
				</NavLink>
			</NavItem>
		{/if}
		{#if canAudit}
			<NavItem>
				<NavLink href="/admin/audit" active={page.url.pathname.startsWith('/admin/audit')}>
					<i class="bi bi-journal-text me-2"></i>{$_('admin.tab_audit')}
				</NavLink>
			</NavItem>
		{/if}
	</Nav>

	{@render children()}
</Container>
