<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { sessionsApi, type Grant } from '#lib/api/sessions';
	import { Container, Alert, Spinner } from '@sveltestrap/sveltestrap';
	import GrantList from '#lib/components/sessions/GrantList.svelte';
	import AccountNav from '#lib/components/sessions/AccountNav.svelte';

	let grants = $state<Grant[]>([]);
	let loading = $state(true);
	let error = $state('');

	$effect(() => {
		if (auth.initialized && !auth.isAuthenticated) goto('/login');
	});

	let loaded = false;
	$effect(() => {
		if (auth.isAuthenticated && !loaded) {
			loaded = true;
			load();
		}
	});

	async function load() {
		loading = true;
		try {
			grants = await sessionsApi.myGrants();
		} catch {
			error = $_('grants.load_error');
		} finally {
			loading = false;
		}
	}

	async function revoke(g: Grant) {
		if (!confirm($_('grants.confirm', { values: { name: g.name } }))) return;
		error = '';
		try {
			await sessionsApi.revokeMyGrant(g.client_id);
			await load();
		} catch {
			error = $_('grants.revoke_error');
		}
	}
</script>

<Container class="py-4">
	<AccountNav active="apps" />
	<h4 class="mb-3">{$_('grants.title')}</h4>
	<p class="text-muted">{$_('grants.intro')}</p>
	{#if error}<Alert color="danger">{error}</Alert>{/if}
	{#if loading}
		<Spinner />
	{:else if !grants.length}
		<p class="text-muted">{$_('grants.empty')}</p>
	{:else}
		<GrantList {grants} onrevoke={revoke} />
	{/if}
</Container>
