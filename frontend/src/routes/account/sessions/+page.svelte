<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { allauth } from '#lib/api/allauth';
	import type { SessionInfo } from '#lib/api/sessions';
	import { reauth } from '#lib/stores/reauth.svelte';
	import { Container, Alert, Button, Spinner } from '@sveltestrap/sveltestrap';
	import ReauthModal from '#lib/components/ReauthModal.svelte';
	import SessionList from '#lib/components/sessions/SessionList.svelte';
	import AccountNav from '#lib/components/sessions/AccountNav.svelte';

	let sessions = $state<SessionInfo[]>([]);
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
		const r = await allauth.listSessions();
		if (r.kind === 'ok') sessions = r.data ?? [];
		else error = $_('sessions.load_error');
		loading = false;
	}

	async function revoke(ids: number[]) {
		error = '';
		const r = await reauth.guarded(() => allauth.deleteSessions(ids));
		if (r.kind === 'cancelled') return;
		if (r.kind === 'ok' || r.kind === 'authenticated') await load();
		else error = $_('sessions.revoke_error');
	}

	function revokeOne(s: SessionInfo) {
		if (confirm($_('sessions.confirm_one'))) revoke([s.id]);
	}

	const others = $derived(sessions.filter((s) => !s.is_current));

	function revokeOthers() {
		if (confirm($_('sessions.confirm_all'))) revoke(others.map((s) => s.id));
	}
</script>

<Container class="py-4">
	<AccountNav active="sessions" />
	<div class="d-flex justify-content-between align-items-center mb-3 flex-wrap gap-2">
		<h4 class="mb-0">{$_('sessions.title')}</h4>
		<Button color="danger" outline disabled={!others.length} onclick={revokeOthers}>
			{$_('sessions.revoke_others')}
		</Button>
	</div>
	<p class="text-muted">{$_('sessions.intro')}</p>
	{#if error}<Alert color="danger">{error}</Alert>{/if}
	{#if loading}
		<Spinner />
	{:else if !sessions.length}
		<p class="text-muted">{$_('sessions.empty')}</p>
	{:else}
		<SessionList {sessions} onrevoke={revokeOne} />
	{/if}
</Container>
<ReauthModal />
