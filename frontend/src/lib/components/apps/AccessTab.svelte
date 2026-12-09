<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Alert, Button, Spinner } from '@sveltestrap/sveltestrap';
	import { appsApi, appErrorDetail, type GroupRef, type ManagedApp } from '#lib/api/apps';
	import GroupPicker from './GroupPicker.svelte';

	let {
		app,
		groups,
		onsaved
	}: { app: ManagedApp; groups: GroupRef[]; onsaved: (a: ManagedApp) => void } = $props();

	let selected = $state([...app.restrict_to_groups]);
	let busy = $state(false);
	let error = $state('');
	let saved = $state(false);

	async function save() {
		busy = true;
		error = '';
		saved = false;
		try {
			const r = await appsApi.setAccessGroups(app.id, selected);
			onsaved({ ...app, restrict_to_groups: r.ids });
			saved = true;
		} catch (err) {
			error = appErrorDetail(err) ?? $_('apps.error_save');
		} finally {
			busy = false;
		}
	}
</script>

<p class="text-muted">{$_('apps.access.explain')}</p>
{#if error}<Alert color="danger" class="py-2">{error}</Alert>{/if}
{#if saved}<Alert color="success" class="py-2">{$_('apps.saved')}</Alert>{/if}
{#if selected.length === 0}
	<Alert color="info" class="py-2">
		<i class="bi bi-people me-1"></i>{$_('apps.access.everyone')}
	</Alert>
{/if}
<div class="mb-3">
	<GroupPicker {groups} bind:selected idPrefix="access-grp" />
</div>
<Button color="primary" onclick={save} disabled={busy}>
	{#if busy}<Spinner size="sm" class="me-1" />{/if}{$_('apps.save')}
</Button>
