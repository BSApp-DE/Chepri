<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import {
		Table,
		Badge,
		Button,
		Spinner,
		Alert,
		Modal,
		ModalHeader,
		ModalBody,
		ModalFooter,
		FormGroup,
		Label,
		Input
	} from '@sveltestrap/sveltestrap';
	import {
		adminApi,
		adminErrorCode,
		type AdminMember,
		type AdminPermission,
		type AdminRole,
		type AdminUser
	} from '#lib/api/admin';
	import { can } from '#lib/utils/adminAccess';

	const canCreate = $derived(can('auth.add_group'));
	const canChange = $derived(can('auth.change_group'));
	const canDelete = $derived(can('auth.delete_group'));
	const canPickUsers = $derived(can('users.view_user'));

	let roles = $state<AdminRole[]>([]);
	let loading = $state(true);
	let loadError = $state(false);

	async function load() {
		loading = true;
		loadError = false;
		try {
			roles = await adminApi.listRoles();
		} catch {
			loadError = true;
		} finally {
			loading = false;
		}
	}
	onMount(load);

	function errorText(e: unknown, fallbackKey: string): string {
		const code = adminErrorCode(e);
		return code ? $_(`admin.err.${code}`, { default: $_(fallbackKey) }) : $_(fallbackKey);
	}

	// ── create / edit modal (name, permissions, members) ──────────────────────────

	let open = $state(false);
	let editing = $state<AdminRole | null>(null);
	let name = $state('');
	let permIds = $state<number[]>([]);
	let permissions = $state<AdminPermission[]>([]);
	let members = $state<AdminMember[]>([]);
	let memberSubs = $state<string[]>([]);
	let candidates = $state<AdminUser[]>([]);
	let memberQuery = $state('');
	let busy = $state(false);
	let modalError = $state('');

	const permsByApp = $derived(
		permissions.reduce(
			(acc, p) => {
				(acc[p.app_label] ??= []).push(p);
				return acc;
			},
			{} as Record<string, AdminPermission[]>
		)
	);

	const memberInfo = $derived(
		new Map<string, { email: string; display_name: string }>([
			...members.map((m) => [m.sub, m] as const),
			...candidates.map((u) => [u.sub, u] as const)
		])
	);

	async function openModal(role: AdminRole | null) {
		editing = role;
		name = role?.name ?? '';
		permIds = role?.permissions.map((p) => p.id) ?? [];
		members = [];
		memberSubs = [];
		candidates = [];
		memberQuery = '';
		modalError = '';
		open = true;
		try {
			if (permissions.length === 0) permissions = await adminApi.listPermissions();
		} catch {
			// permissions stay empty
		}
		if (role) {
			try {
				members = await adminApi.listMembers(role.id);
				memberSubs = members.map((m) => m.sub);
			} catch {
				// members unavailable
			}
		}
	}

	async function searchCandidates() {
		const q = memberQuery.trim();
		if (!q) {
			candidates = [];
			return;
		}
		try {
			candidates = (await adminApi.listUsers({ q, pageSize: 8 })).items;
		} catch {
			candidates = [];
		}
	}

	function toggle<T>(list: T[], v: T): T[] {
		return list.includes(v) ? list.filter((x) => x !== v) : [...list, v];
	}

	async function save() {
		busy = true;
		modalError = '';
		try {
			const payload = { name: name.trim(), permissions: permIds };
			const role = editing
				? await adminApi.updateRole(
						editing.id,
						editing.protected ? { permissions: permIds } : payload
					)
				: await adminApi.createRole(payload);
			if (canChange && canPickUsers) {
				const before = new Set(members.map((m) => m.sub));
				const changed =
					!editing || memberSubs.length !== before.size || memberSubs.some((s) => !before.has(s));
				if (changed && (editing || memberSubs.length)) {
					await adminApi.setMembers(role.id, memberSubs);
				}
			}
			open = false;
			await load();
		} catch (e) {
			modalError = errorText(e, 'admin.error_save');
		} finally {
			busy = false;
		}
	}

	// ── delete ────────────────────────────────────────────────────────────────────

	let deleteTarget = $state<AdminRole | null>(null);
	let deleting = $state(false);
	let deleteError = $state('');

	async function doDelete() {
		if (!deleteTarget) return;
		deleting = true;
		deleteError = '';
		try {
			await adminApi.deleteRole(deleteTarget.id);
			deleteTarget = null;
			await load();
		} catch (e) {
			deleteError = errorText(e, 'admin.error_delete');
		} finally {
			deleting = false;
		}
	}
</script>

{#if canCreate}
	<div class="d-flex justify-content-end mb-3">
		<Button color="primary" size="sm" onclick={() => openModal(null)}>
			<i class="bi bi-shield-plus me-1"></i>{$_('admin.new_role')}
		</Button>
	</div>
{/if}

{#if loading}
	<div class="text-center py-5"><Spinner /></div>
{:else if loadError}
	<Alert color="danger">{$_('admin.error_load')}</Alert>
{:else}
	<div class="table-responsive">
		<Table hover class="align-middle">
			<thead>
				<tr>
					<th>{$_('admin.role_name')}</th>
					<th>{$_('admin.members')}</th>
					<th>{$_('admin.permissions')}</th>
					<th></th>
				</tr>
			</thead>
			<tbody>
				{#each roles as role (role.id)}
					<tr>
						<td class="fw-semibold">
							<i class="bi bi-shield me-2 text-secondary"></i>{role.name}
							{#if role.protected}
								<Badge color="primary" pill class="ms-1">{$_('admin.protected')}</Badge>
							{/if}
						</td>
						<td class="text-muted small">
							{$_('admin.members_count', { values: { count: role.members_count } })}
						</td>
						<td class="text-muted small">
							{role.permissions.length
								? $_('admin.permissions_count', { values: { count: role.permissions.length } })
								: $_('admin.no_permissions')}
						</td>
						<td class="text-nowrap">
							<div class="d-flex gap-1">
								{#if canChange}
									<Button color="outline-secondary" size="sm" onclick={() => openModal(role)}>
										<i class="bi bi-pencil me-1"></i>{$_('admin.edit')}
									</Button>
								{/if}
								{#if canDelete && !role.protected}
									<Button
										color="outline-danger"
										size="sm"
										aria-label={$_('admin.delete')}
										onclick={() => {
											deleteError = '';
											deleteTarget = role;
										}}
									>
										<i class="bi bi-trash"></i>
									</Button>
								{/if}
							</div>
						</td>
					</tr>
				{/each}
			</tbody>
		</Table>
	</div>
{/if}

<Modal isOpen={open} toggle={() => (open = false)} size="lg">
	<ModalHeader toggle={() => (open = false)}>
		{editing ? $_('admin.edit_role') : $_('admin.create_role')}
		{#if editing}: <strong>{editing.name}</strong>{/if}
	</ModalHeader>
	<ModalBody>
		{#if modalError}<Alert color="danger" class="py-2">{modalError}</Alert>{/if}
		<FormGroup class="mb-4">
			<Label for="role-name">{$_('admin.role_name')}</Label>
			<Input id="role-name" bind:value={name} disabled={editing?.protected} maxlength={150} />
		</FormGroup>

		<FormGroup class="mb-4">
			<Label>{$_('admin.permissions')}</Label>
			<div class="border rounded p-3 overflow-auto permission-list">
				{#each Object.entries(permsByApp) as [appLabel, perms] (appLabel)}
					<p class="text-muted text-uppercase small fw-semibold mb-1">{appLabel}</p>
					{#each perms as perm (perm.id)}
						<div class="form-check">
							<input
								class="form-check-input"
								type="checkbox"
								id="perm-{perm.id}"
								checked={permIds.includes(perm.id)}
								onchange={() => (permIds = toggle(permIds, perm.id))}
							/>
							<label class="form-check-label" for="perm-{perm.id}">{perm.name}</label>
						</div>
					{/each}
				{:else}
					<p class="text-muted small mb-0">{$_('admin.no_permissions')}</p>
				{/each}
			</div>
		</FormGroup>

		{#if canChange && canPickUsers}
			<FormGroup>
				<Label>{$_('admin.members')}</Label>
				<div class="d-flex flex-wrap gap-1 mb-2">
					{#each memberSubs as sub (sub)}
						<Badge color="secondary" pill class="d-inline-flex align-items-center gap-1">
							{memberInfo.get(sub)?.display_name || memberInfo.get(sub)?.email || sub}
							<button
								type="button"
								class="btn-close btn-close-white ms-1 remove-member"
								aria-label={$_('admin.remove_member')}
								onclick={() => (memberSubs = memberSubs.filter((s) => s !== sub))}
							></button>
						</Badge>
					{:else}
						<span class="text-muted small">{$_('admin.no_members')}</span>
					{/each}
				</div>
				<Input
					type="search"
					placeholder={$_('admin.add_member_placeholder')}
					aria-label={$_('admin.add_member_placeholder')}
					bind:value={memberQuery}
					oninput={searchCandidates}
				/>
				{#if candidates.length}
					<div class="list-group mt-1">
						{#each candidates.filter((c) => !memberSubs.includes(c.sub)) as c (c.sub)}
							<button
								type="button"
								class="list-group-item list-group-item-action py-1"
								onclick={() => (memberSubs = [...memberSubs, c.sub])}
							>
								<i class="bi bi-plus-circle me-2"></i>{c.display_name || c.email}
								<span class="text-muted small">{c.email}</span>
							</button>
						{/each}
					</div>
				{/if}
			</FormGroup>
		{/if}
	</ModalBody>
	<ModalFooter>
		<Button color="primary" onclick={save} disabled={busy || !name.trim()}>
			{#if busy}<Spinner size="sm" class="me-2" />{$_('admin.saving')}{:else}{$_('admin.save')}{/if}
		</Button>
		<Button color="secondary" onclick={() => (open = false)}>{$_('admin.cancel')}</Button>
	</ModalFooter>
</Modal>

<Modal isOpen={deleteTarget !== null} toggle={() => (deleteTarget = null)}>
	<ModalHeader toggle={() => (deleteTarget = null)}>{$_('admin.delete')}</ModalHeader>
	<ModalBody>
		{#if deleteError}<Alert color="danger" class="py-2">{deleteError}</Alert>{/if}
		<p class="mb-0">{$_('admin.confirm_delete', { values: { name: deleteTarget?.name ?? '' } })}</p>
	</ModalBody>
	<ModalFooter>
		<Button color="danger" onclick={doDelete} disabled={deleting}>
			{#if deleting}<Spinner size="sm" class="me-2" />{$_('admin.deleting')}{:else}{$_(
					'admin.delete'
				)}{/if}
		</Button>
		<Button color="secondary" onclick={() => (deleteTarget = null)}>{$_('admin.cancel')}</Button>
	</ModalFooter>
</Modal>

<style>
	/* Class instead of a style attribute: the production CSP blocks inline styles. */
	.permission-list {
		max-height: 240px;
	}
	.remove-member {
		font-size: 0.55rem;
	}
</style>
