<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { portalApi, type PortalApp } from '#lib/api/portal';
	import AppTile from '#lib/components/portal/AppTile.svelte';
	import {
		Alert,
		Col,
		Container,
		Icon,
		Input,
		InputGroup,
		InputGroupText,
		Row,
		Spinner
	} from '@sveltestrap/sveltestrap';

	const SEARCH_THRESHOLD = 8;

	let apps = $state<PortalApp[]>([]);
	let loading = $state(true);
	let failed = $state(false);
	let query = $state('');

	$effect(() => {
		if (!auth.initialized) return;
		if (!auth.isAuthenticated) {
			goto('/login');
			return;
		}
		loading = true;
		failed = false;
		portalApi
			.apps()
			.then((list) => (apps = list))
			.catch(() => (failed = true))
			.finally(() => (loading = false));
	});

	const filtered = $derived.by(() => {
		const q = query.trim().toLowerCase();
		if (!q) return apps;
		return apps.filter(
			(a) => a.display_name.toLowerCase().includes(q) || a.description.toLowerCase().includes(q)
		);
	});
</script>

{#if auth.isAuthenticated}
	<Container class="py-4">
		<h1 class="h3 mb-4">{$_('portal.title')}</h1>

		{#if loading}
			<div class="text-center py-5"><Spinner /></div>
		{:else if failed}
			<Alert color="danger">{$_('portal.load_error')}</Alert>
		{:else if apps.length === 0}
			<div class="text-center text-body-secondary py-5">
				<Icon name="grid-3x3-gap" class="fs-1 d-block mb-2" />
				<p class="mb-0">{$_('portal.empty')}</p>
			</div>
		{:else}
			{#if apps.length > SEARCH_THRESHOLD}
				<InputGroup class="mb-4">
					<InputGroupText><Icon name="search" /></InputGroupText>
					<Input
						type="search"
						bind:value={query}
						placeholder={$_('portal.search_placeholder')}
						aria-label={$_('portal.search_placeholder')}
					/>
				</InputGroup>
			{/if}
			{#if filtered.length === 0}
				<p class="text-center text-body-secondary py-4">{$_('portal.no_results')}</p>
			{:else}
				<Row class="g-3">
					{#each filtered as app (app.id)}
						<Col xs="12" sm="6" lg="4" xl="3"><AppTile {app} /></Col>
					{/each}
				</Row>
			{/if}
		{/if}
	</Container>
{/if}
