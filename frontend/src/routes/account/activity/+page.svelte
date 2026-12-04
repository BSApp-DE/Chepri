<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { sessionsApi, EVENT_TYPES, type AuditPage } from '#lib/api/sessions';
	import { Container, Alert, Spinner, Input } from '@sveltestrap/sveltestrap';
	import AuditTable from '#lib/components/sessions/AuditTable.svelte';
	import AccountNav from '#lib/components/sessions/AccountNav.svelte';

	const pageSize = 25;
	let data = $state<AuditPage | null>(null);
	let loading = $state(true);
	let error = $state('');
	let page = $state(1);
	let eventType = $state('');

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
		error = '';
		try {
			data = await sessionsApi.myAudit({ page, pageSize, eventType });
		} catch {
			error = $_('activity.load_error');
		} finally {
			loading = false;
		}
	}

	function filter() {
		page = 1;
		load();
	}
</script>

<Container class="py-4">
	<AccountNav active="activity" />
	<h4 class="mb-3">{$_('activity.title')}</h4>
	<p class="text-muted">{$_('activity.intro')}</p>
	<div class="mb-3 col-md-4 p-0">
		<Input
			type="select"
			bind:value={eventType}
			onchange={filter}
			aria-label={$_('activity.filter_event')}
		>
			<option value="">{$_('activity.all_events')}</option>
			{#each EVENT_TYPES as t (t)}<option value={t}>{$_(`events.${t}`)}</option>{/each}
		</Input>
	</div>
	{#if error}<Alert color="danger">{error}</Alert>{/if}
	{#if loading && !data}
		<Spinner />
	{:else if data && !data.items.length}
		<p class="text-muted">{$_('activity.empty')}</p>
	{:else if data}
		<AuditTable
			items={data.items}
			total={data.total}
			{page}
			{pageSize}
			onpage={(p) => {
				page = p;
				load();
			}}
		/>
	{/if}
</Container>
