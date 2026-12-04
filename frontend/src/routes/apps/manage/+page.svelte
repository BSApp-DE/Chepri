<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { Alert, Badge, Button, Container, Spinner, Table } from '@sveltestrap/sveltestrap';
	import { auth } from '#lib/stores/auth.svelte';
	import { appsApi, appErrorDetail, type ManagedApp } from '#lib/api/apps';
	import { MANAGE_ALL } from '#lib/utils/adminAccess';
	import { can } from '#lib/utils/adminAccess';
	import CreateAppModal from '#lib/components/apps/CreateAppModal.svelte';
	import SecretModal from '#lib/components/apps/SecretModal.svelte';

	const canCreate = $derived(can(MANAGE_ALL));

	let apps = $state<ManagedApp[]>([]);
	let loading = $state(true);
	let loadError = $state('');
	let createOpen = $state(false);
	let secret = $state<string | null>(null);
	let createdId = $state<string | null>(null);

	$effect(() => {
		if (auth.initialized && !auth.isAuthenticated) goto('/login?next=/apps/manage');
	});

	onMount(async () => {
		try {
			apps = await appsApi.list();
		} catch (e) {
			loadError = appErrorDetail(e) ?? $_('apps.error_load');
		} finally {
			loading = false;
		}
	});

	function created(id: string, clientSecret: string | null) {
		createOpen = false;
		createdId = id;
		if (clientSecret) secret = clientSecret;
		else goto(`/apps/manage/${encodeURIComponent(id)}`);
	}

	function closeSecret() {
		secret = null;
		if (createdId) goto(`/apps/manage/${encodeURIComponent(createdId)}`);
	}
</script>

<Container class="py-4">
	<div class="d-flex justify-content-between align-items-center mb-4">
		<h4 class="mb-0">{$_('apps.title')}</h4>
		{#if canCreate}
			<Button color="primary" size="sm" onclick={() => (createOpen = true)}>
				<i class="bi bi-plus-lg me-1"></i>{$_('apps.new')}
			</Button>
		{/if}
	</div>

	{#if loading}
		<div class="text-center py-5"><Spinner /></div>
	{:else if loadError}
		<Alert color="danger">{loadError}</Alert>
	{:else if apps.length === 0}
		<p class="text-muted">{$_(canCreate ? 'apps.empty_admin' : 'apps.empty_owner')}</p>
	{:else}
		<div class="table-responsive">
			<Table hover class="align-middle">
				<thead>
					<tr>
						<th>{$_('apps.col_name')}</th>
						<th>{$_('apps.col_type')}</th>
						<th class="d-none d-md-table-cell">{$_('apps.col_access')}</th>
						<th></th>
					</tr>
				</thead>
				<tbody>
					{#each apps as app (app.id)}
						<tr>
							<td>
								<div class="d-flex align-items-center gap-3">
									{#if app.logo_url}
										<img
											src={app.logo_url}
											alt=""
											width="32"
											height="32"
											class="rounded object-fit-contain"
										/>
									{:else}
										<i class="bi bi-app fs-4 text-secondary"></i>
									{/if}
									<span class="fw-semibold">{app.display_name}</span>
								</div>
							</td>
							<td>
								<Badge color={app.type === 'confidential' ? 'primary' : 'secondary'}>
									{$_(`apps.type.${app.type}`)}
								</Badge>
							</td>
							<td class="d-none d-md-table-cell text-muted small">
								{app.restrict_to_groups.length
									? $_('apps.access_groups_count', {
											values: { count: app.restrict_to_groups.length }
										})
									: $_('apps.access.everyone_short')}
							</td>
							<td class="text-end">
								<Button
									color="outline-secondary"
									size="sm"
									href={`/apps/manage/${encodeURIComponent(app.id)}`}
								>
									<i class="bi bi-gear me-1"></i>{$_('apps.manage')}
								</Button>
							</td>
						</tr>
					{/each}
				</tbody>
			</Table>
		</div>
	{/if}
</Container>

<CreateAppModal isOpen={createOpen} onclose={() => (createOpen = false)} oncreated={created} />
<SecretModal {secret} onclose={closeSecret} />
