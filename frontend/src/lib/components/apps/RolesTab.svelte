<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import {
		Alert,
		Button,
		FormGroup,
		Input,
		Label,
		ListGroup,
		ListGroupItem,
		Modal,
		ModalBody,
		ModalFooter,
		ModalHeader,
		Spinner
	} from '@sveltestrap/sveltestrap';
	import {
		appsApi,
		appErrorDetail,
		type AppRole,
		type GroupRef,
		type UserRef
	} from '#lib/api/apps';
	import GroupPicker from './GroupPicker.svelte';
	import UserPicker from './UserPicker.svelte';

	let { appId, groups }: { appId: string; groups: GroupRef[] } = $props();

	let roles = $state<AppRole[]>([]);
	let loading = $state(true);
	let loadError = $state(false);

	async function load() {
		try {
			roles = await appsApi.listRoles(appId);
		} catch {
			loadError = true;
		} finally {
			loading = false;
		}
	}
	onMount(load);

	// ── edit/create modal ──
	let open = $state(false);
	let editing = $state<AppRole | null>(null);
	let key = $state('');
	let name = $state('');
	let description = $state('');
	let users = $state<UserRef[]>([]);
	let groupIds = $state<number[]>([]);
	let busy = $state(false);
	let error = $state('');

	function openModal(role: AppRole | null) {
		editing = role;
		key = role?.key ?? '';
		name = role?.name ?? '';
		description = role?.description ?? '';
		users = role ? [...role.users] : [];
		groupIds = role ? role.groups.map((g) => g.id) : [];
		error = '';
		open = true;
	}

	async function save(e: Event) {
		e.preventDefault();
		busy = true;
		error = '';
		try {
			const role = editing
				? await appsApi.updateRole(appId, editing.id, {
						name: name.trim(),
						description: description.trim()
					})
				: await appsApi.createRole(appId, {
						key: key.trim(),
						name: name.trim(),
						description: description.trim()
					});
			// a retry after a failed assignment step must update, not re-create
			editing = role;
			await appsApi.setAssignments(
				appId,
				role.id,
				users.map((u) => u.sub),
				groupIds
			);
			open = false;
			await load();
		} catch (err) {
			error = appErrorDetail(err) ?? $_('apps.error_save');
		} finally {
			busy = false;
		}
	}

	// ── delete ──
	let deleteTarget = $state<AppRole | null>(null);
	let deleting = $state(false);
	let deleteError = $state('');

	async function doDelete() {
		if (!deleteTarget) return;
		deleting = true;
		deleteError = '';
		try {
			await appsApi.deleteRole(appId, deleteTarget.id);
			deleteTarget = null;
			await load();
		} catch (err) {
			deleteError = appErrorDetail(err) ?? $_('apps.roles.delete_error');
		} finally {
			deleting = false;
		}
	}
</script>

<div class="d-flex justify-content-between align-items-start mb-3">
	<p class="text-muted mb-0 me-3">{$_('apps.roles.explain')}</p>
	<Button color="primary" size="sm" class="text-nowrap" onclick={() => openModal(null)}>
		<i class="bi bi-plus-lg me-1"></i>{$_('apps.roles.new')}
	</Button>
</div>

{#if loading}
	<div class="text-center py-4"><Spinner /></div>
{:else if loadError}
	<Alert color="danger">{$_('apps.error_load')}</Alert>
{:else if roles.length === 0}
	<p class="text-muted">{$_('apps.roles.empty')}</p>
{:else}
	<ListGroup>
		{#each roles as role (role.id)}
			<ListGroupItem class="d-flex justify-content-between align-items-center gap-3">
				<div>
					<div class="fw-semibold">{role.name} <code class="ms-1 small">{role.key}</code></div>
					{#if role.description}<div class="text-muted small">{role.description}</div>{/if}
					<div class="text-muted small">
						{$_('apps.roles.assigned', {
							values: { users: role.users.length, groups: role.groups.length }
						})}
					</div>
				</div>
				<div class="d-flex gap-1 text-nowrap">
					<Button color="outline-secondary" size="sm" onclick={() => openModal(role)}>
						<i class="bi bi-pencil me-1"></i>{$_('apps.edit')}
					</Button>
					<Button
						color="outline-danger"
						size="sm"
						aria-label={$_('apps.roles.delete_aria', { values: { name: role.name } })}
						onclick={() => {
							deleteError = '';
							deleteTarget = role;
						}}
					>
						<i class="bi bi-trash"></i>
					</Button>
				</div>
			</ListGroupItem>
		{/each}
	</ListGroup>
{/if}

<Modal isOpen={open} toggle={() => (open = false)} size="lg">
	<form onsubmit={save}>
		<ModalHeader toggle={() => (open = false)}>
			{editing ? $_('apps.roles.edit') : $_('apps.roles.new')}
		</ModalHeader>
		<ModalBody>
			{#if error}<Alert color="danger" class="py-2">{error}</Alert>{/if}
			<FormGroup>
				<Label for="role-key">{$_('apps.roles.key')}</Label>
				<Input
					id="role-key"
					bind:value={key}
					required
					disabled={editing !== null}
					maxlength={64}
					pattern="[-a-zA-Z0-9_]+"
					class="font-monospace"
				/>
				<div class="form-text">{$_('apps.roles.key_hint')}</div>
			</FormGroup>
			<FormGroup>
				<Label for="role-name">{$_('apps.roles.name')}</Label>
				<Input id="role-name" bind:value={name} required maxlength={100} />
			</FormGroup>
			<FormGroup>
				<Label for="role-desc">{$_('apps.roles.description')}</Label>
				<Input id="role-desc" bind:value={description} maxlength={500} />
			</FormGroup>
			<FormGroup>
				<Label for="role-users">{$_('apps.roles.users')}</Label>
				<UserPicker bind:selected={users} id="role-users" />
			</FormGroup>
			<FormGroup>
				<Label>{$_('apps.roles.groups')}</Label>
				<GroupPicker {groups} bind:selected={groupIds} idPrefix="role-grp" />
			</FormGroup>
		</ModalBody>
		<ModalFooter>
			<Button type="button" color="secondary" outline onclick={() => (open = false)}>
				{$_('apps.cancel')}
			</Button>
			<Button type="submit" color="primary" disabled={busy}>
				{#if busy}<Spinner size="sm" class="me-1" />{/if}{$_('apps.save')}
			</Button>
		</ModalFooter>
	</form>
</Modal>

<Modal isOpen={deleteTarget !== null} toggle={() => (deleteTarget = null)}>
	<ModalHeader toggle={() => (deleteTarget = null)}>{$_('apps.roles.delete_title')}</ModalHeader>
	<ModalBody>
		{#if deleteError}<Alert color="danger" class="py-2">{deleteError}</Alert>{/if}
		<p class="mb-0">
			{$_('apps.roles.delete_confirm', { values: { name: deleteTarget?.name ?? '' } })}
		</p>
	</ModalBody>
	<ModalFooter>
		<Button color="secondary" outline onclick={() => (deleteTarget = null)}>
			{$_('apps.cancel')}
		</Button>
		<Button color="danger" onclick={doDelete} disabled={deleting}>
			{#if deleting}<Spinner size="sm" class="me-1" />{/if}{$_('apps.delete')}
		</Button>
	</ModalFooter>
</Modal>
