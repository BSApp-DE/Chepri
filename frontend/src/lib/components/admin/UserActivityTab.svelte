<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Alert, Spinner } from '@sveltestrap/sveltestrap';
	import { sessionsApi, type AuditPage } from '#lib/api/sessions';
	import AuditTable from '#lib/components/sessions/AuditTable.svelte';

	let { sub }: { sub: string } = $props();

	const pageSize = 10;
	let data = $state<AuditPage | null>(null);
	let page = $state(1);
	let loading = $state(true);
	let error = $state('');

	async function load() {
		loading = true;
		error = '';
		try {
			data = await sessionsApi.audit({ page, pageSize, user: sub });
		} catch {
			error = $_('activity.load_error');
		} finally {
			loading = false;
		}
	}

	$effect(() => {
		void sub;
		page = 1;
		load();
	});
</script>

{#if error}<Alert color="danger" class="py-2">{error}</Alert>{/if}
{#if loading && !data}
	<Spinner size="sm" />
{:else if data && !data.items.length}
	<p class="text-muted">{$_('activity.empty')}</p>
{:else if data}
	<AuditTable
		items={data.items}
		total={data.total}
		{page}
		{pageSize}
		showUsers
		onpage={(p) => {
			page = p;
			load();
		}}
	/>
{/if}
