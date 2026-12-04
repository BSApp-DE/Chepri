<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import {
		Alert,
		Button,
		Container,
		FormGroup,
		Input,
		Label,
		Modal,
		ModalBody,
		ModalFooter,
		ModalHeader,
		Spinner,
		TabContent,
		TabPane
	} from '@sveltestrap/sveltestrap';
	import { auth } from '#lib/stores/auth.svelte';
	import { appsApi, appErrorDetail, type GroupRef, type ManagedApp } from '#lib/api/apps';
	import GeneralTab from '#lib/components/apps/GeneralTab.svelte';
	import OidcTab from '#lib/components/apps/OidcTab.svelte';
	import AccessTab from '#lib/components/apps/AccessTab.svelte';
	import RolesTab from '#lib/components/apps/RolesTab.svelte';
	import OwnersTab from '#lib/components/apps/OwnersTab.svelte';

	const id = $derived(page.params.id ?? '');

	let app = $state<ManagedApp | null>(null);
	let groups = $state<GroupRef[]>([]);
	let loading = $state(true);
	let notFound = $state(false);
	let loadError = $state('');

	$effect(() => {
		if (auth.initialized && !auth.isAuthenticated)
			goto(`/login?next=${encodeURIComponent(page.url.pathname)}`);
	});

	onMount(async () => {
		try {
			[app, groups] = await Promise.all([appsApi.get(id), appsApi.lookupGroups()]);
		} catch (e) {
			// unknown and forbidden are both 404 by design
			if (e && typeof e === 'object' && 'status' in e && e.status === 404) notFound = true;
			else loadError = appErrorDetail(e) ?? $_('apps.error_load');
		} finally {
			loading = false;
		}
	});

	// ── delete (admin only, typed-name confirmation) ──
	let deleteOpen = $state(false);
	let typed = $state('');
	let deleting = $state(false);
	let deleteError = $state('');
	const nameMatches = $derived(app !== null && typed.trim() === app.display_name);

	async function doDelete() {
		if (!app || !nameMatches) return;
		deleting = true;
		deleteError = '';
		try {
			await appsApi.remove(app.id);
			goto('/apps/manage');
		} catch (e) {
			deleteError = appErrorDetail(e) ?? $_('apps.delete_error');
			deleting = false;
		}
	}
</script>

<Container class="py-4">
	<a href="/apps/manage" class="text-decoration-none small">
		<i class="bi bi-arrow-left me-1"></i>{$_('apps.back')}
	</a>

	{#if loading}
		<div class="text-center py-5"><Spinner /></div>
	{:else if notFound}
		<Alert color="warning" class="mt-3">{$_('apps.not_found')}</Alert>
	{:else if loadError}
		<Alert color="danger" class="mt-3">{loadError}</Alert>
	{:else if app}
		{@const current = app}
		<div class="d-flex align-items-center gap-3 my-3">
			{#if current.logo_url}
				<img
					src={current.logo_url}
					alt=""
					width="40"
					height="40"
					class="rounded object-fit-contain"
				/>
			{/if}
			<h4 class="mb-0">{current.display_name}</h4>
		</div>

		<TabContent class="mt-3">
			<TabPane tabId="general" active tab={$_('apps.tab.general')}>
				<div class="pt-3"><GeneralTab app={current} onsaved={(a) => (app = a)} /></div>
			</TabPane>
			<TabPane tabId="oidc" tab={$_('apps.tab.oidc')}>
				<div class="pt-3"><OidcTab app={current} onsaved={(a) => (app = a)} /></div>
			</TabPane>
			<TabPane tabId="access" tab={$_('apps.tab.access')}>
				<div class="pt-3"><AccessTab app={current} {groups} onsaved={(a) => (app = a)} /></div>
			</TabPane>
			<TabPane tabId="roles" tab={$_('apps.tab.roles')}>
				<div class="pt-3"><RolesTab appId={current.id} {groups} /></div>
			</TabPane>
			{#if current.can_manage_all}
				<TabPane tabId="owners" tab={$_('apps.tab.owners')}>
					<div class="pt-3"><OwnersTab app={current} onsaved={(a) => (app = a)} /></div>
				</TabPane>
				<TabPane tabId="danger" tab={$_('apps.tab.danger')}>
					<div class="pt-3">
						<p class="text-muted">{$_('apps.danger_text')}</p>
						<Button
							color="danger"
							outline
							onclick={() => {
								typed = '';
								deleteError = '';
								deleteOpen = true;
							}}
						>
							<i class="bi bi-trash me-1"></i>{$_('apps.delete_app')}
						</Button>
					</div>
				</TabPane>
			{/if}
		</TabContent>

		<Modal isOpen={deleteOpen} toggle={() => (deleteOpen = false)}>
			<ModalHeader toggle={() => (deleteOpen = false)}>{$_('apps.delete_app')}</ModalHeader>
			<ModalBody>
				{#if deleteError}<Alert color="danger" class="py-2">{deleteError}</Alert>{/if}
				<p>{$_('apps.delete_confirm', { values: { name: current.display_name } })}</p>
				<FormGroup>
					<Label for="delete-app-name">{$_('apps.delete_type_label')}</Label>
					<Input id="delete-app-name" bind:value={typed} autocomplete="off" />
				</FormGroup>
			</ModalBody>
			<ModalFooter>
				<Button color="secondary" outline onclick={() => (deleteOpen = false)}>
					{$_('apps.cancel')}
				</Button>
				<Button color="danger" onclick={doDelete} disabled={!nameMatches || deleting}>
					{#if deleting}<Spinner size="sm" class="me-1" />{/if}{$_('apps.delete')}
				</Button>
			</ModalFooter>
		</Modal>
	{/if}
</Container>
