<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Alert, Button, Spinner } from '@sveltestrap/sveltestrap';
	import { appsApi, appErrorDetail, type ManagedApp, type UserRef } from '#lib/api/apps';
	import UserPicker from './UserPicker.svelte';

	let { app, onsaved }: { app: ManagedApp; onsaved: (a: ManagedApp) => void } = $props();

	let owners = $state<UserRef[]>([...app.owners]);
	let busy = $state(false);
	let error = $state('');
	let saved = $state(false);

	async function save() {
		busy = true;
		error = '';
		saved = false;
		try {
			const r = await appsApi.setOwners(
				app.id,
				owners.map((o) => o.sub)
			);
			owners = r.owners;
			onsaved({ ...app, owners: r.owners });
			saved = true;
		} catch (err) {
			error = appErrorDetail(err) ?? $_('apps.error_save');
		} finally {
			busy = false;
		}
	}
</script>

<p class="text-muted">{$_('apps.owners.explain')}</p>
{#if error}<Alert color="danger" class="py-2">{error}</Alert>{/if}
{#if saved}<Alert color="success" class="py-2">{$_('apps.saved')}</Alert>{/if}
<div class="mb-3"><UserPicker bind:selected={owners} id="owner-picker" /></div>
<Button color="primary" onclick={save} disabled={busy}>
	{#if busy}<Spinner size="sm" class="me-1" />{/if}{$_('apps.save')}
</Button>
