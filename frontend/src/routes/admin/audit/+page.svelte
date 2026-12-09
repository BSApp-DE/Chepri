<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { ADMIN_GROUP } from '#lib/utils/adminAccess';
	import { sessionsApi, EVENT_TYPES, type AuditPage } from '#lib/api/sessions';
	import { Alert, Spinner, Input, Button, Label } from '@sveltestrap/sveltestrap';
	import AuditTable from '#lib/components/sessions/AuditTable.svelte';

	const pageSize = 25;
	const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
	let data = $state<AuditPage | null>(null);
	let loading = $state(true);
	let error = $state('');
	let page = $state(1);
	let eventType = $state('');
	let user = $state('');
	let client = $state('');
	let dateFrom = $state('');
	let dateTo = $state('');

	async function load() {
		loading = true;
		error = '';
		if (user.trim() && !UUID.test(user.trim())) {
			error = $_('audit_admin.invalid_user');
			loading = false;
			return;
		}
		try {
			data = await sessionsApi.audit({
				page,
				pageSize,
				eventType,
				user: user.trim(),
				client: client.trim(),
				dateFrom,
				dateTo
			});
		} catch {
			error = $_('activity.load_error');
		} finally {
			loading = false;
		}
	}

	function apply(e: Event) {
		e.preventDefault();
		page = 1;
		load();
	}

	onMount(() => {
		if (auth.initialized && !auth.hasGroup(ADMIN_GROUP)) goto('/admin');
		else load();
	});
</script>

<form class="row g-3 mb-4" onsubmit={apply}>
	<div class="col-md-3">
		<Label for="a-event">{$_('activity.event')}</Label>
		<Input id="a-event" type="select" bind:value={eventType}>
			<option value="">{$_('activity.all_events')}</option>
			{#each EVENT_TYPES as t (t)}<option value={t}>{$_(`events.${t}`)}</option>{/each}
		</Input>
	</div>
	<div class="col-md-3">
		<Label for="a-user">{$_('audit_admin.user_sub')}</Label>
		<Input id="a-user" bind:value={user} placeholder={$_('audit_admin.user_placeholder')} />
	</div>
	<div class="col-md-2">
		<Label for="a-client">{$_('audit_admin.client_id')}</Label>
		<Input id="a-client" bind:value={client} />
	</div>
	<div class="col-md-2">
		<Label for="a-from">{$_('audit_admin.date_from')}</Label>
		<Input id="a-from" type="date" bind:value={dateFrom} />
	</div>
	<div class="col-md-2">
		<Label for="a-to">{$_('audit_admin.date_to')}</Label>
		<Input id="a-to" type="date" bind:value={dateTo} />
	</div>
	<div class="col-12">
		<Button type="submit" color="primary">{$_('audit_admin.apply')}</Button>
	</div>
</form>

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
		showUsers
		onpage={(p) => {
			page = p;
			load();
		}}
	/>
{/if}
