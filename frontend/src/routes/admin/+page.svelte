<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { adminApi, type AdminPermission, type AdminRole, type AdminUser } from '#lib/api/admin';
	import {
		Container,
		Nav,
		NavItem,
		NavLink,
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

	// ── access guards ────────────────────────────────────────────────────────────

	const canAccess = $derived(
		!!(
			auth.user?.is_staff ||
			auth.hasPermission('auth.view_user') ||
			auth.hasPermission('auth.view_group')
		)
	);
	const canCreateUser = $derived(!!(auth.user?.is_staff || auth.hasPermission('auth.add_user')));
	const canEditUsers = $derived(!!(auth.user?.is_staff || auth.hasPermission('auth.change_user')));
	const canDeleteUser = $derived(!!(auth.user?.is_staff || auth.hasPermission('auth.delete_user')));
	const canManageRoles = $derived(
		!!(
			auth.user?.is_staff ||
			auth.hasPermission('auth.add_group') ||
			auth.hasPermission('auth.change_group')
		)
	);
	const canDeleteRole = $derived(
		!!(auth.user?.is_staff || auth.hasPermission('auth.delete_group'))
	);

	$effect(() => {
		if (auth.initialized && !canAccess) goto('/');
	});

	// ── main data ────────────────────────────────────────────────────────────────

	let activeTab = $state<'users' | 'roles'>('users');
	let users = $state<AdminUser[]>([]);
	let roles = $state<AdminRole[]>([]);
	let loadError = $state(false);
	let loading = $state(true);

	onMount(async () => {
		if (!auth.initialized) return;
		await loadData();
	});

	$effect(() => {
		if (auth.initialized && canAccess && users.length === 0 && roles.length === 0 && !loadError) {
			loadData();
		}
	});

	async function loadData() {
		loading = true;
		loadError = false;
		try {
			[users, roles] = await Promise.all([
				adminApi.listUsers(auth.accessToken!),
				adminApi.listRoles(auth.accessToken!)
			]);
		} catch {
			loadError = true;
		} finally {
			loading = false;
		}
	}

	// ── edit user modal ───────────────────────────────────────────────────────────

	let editOpen = $state(false);
	let editUser = $state<AdminUser | null>(null);
	let editIsStaff = $state(false);
	let editIsActive = $state(false);
	let editRoleIds = $state<number[]>([]);
	let saveError = $state(false);
	let saving = $state(false);

	function openEditUser(user: AdminUser) {
		editUser = user;
		editIsStaff = user.is_staff;
		editIsActive = user.is_active;
		editRoleIds = roles.filter((r) => user.groups.includes(r.name)).map((r) => r.id);
		saveError = false;
		totpResetSuccess = false;
		totpResetError = false;
		editOpen = true;
	}

	function toggleEditRole(id: number) {
		editRoleIds = editRoleIds.includes(id)
			? editRoleIds.filter((r) => r !== id)
			: [...editRoleIds, id];
	}

	async function saveUser() {
		if (!editUser) return;
		saving = true;
		saveError = false;
		try {
			const updated = await adminApi.updateUser(auth.accessToken!, editUser.id, {
				is_staff: editIsStaff,
				is_active: editIsActive,
				groups: editRoleIds
			});
			users = users.map((u) => (u.id === updated.id ? updated : u));
			editOpen = false;
		} catch {
			saveError = true;
		} finally {
			saving = false;
		}
	}

	// ── create user modal ─────────────────────────────────────────────────────────

	let createUserOpen = $state(false);
	let newUsername = $state('');
	let newEmail = $state('');
	let newPassword = $state('');
	let newIsStaff = $state(false);
	let newIsActive = $state(true);
	let newRoleIds = $state<number[]>([]);
	let createUserError = $state(false);
	let creatingUser = $state(false);

	function openCreateUser() {
		newUsername = '';
		newEmail = '';
		newPassword = '';
		newIsStaff = false;
		newIsActive = true;
		newRoleIds = [];
		createUserError = false;
		createUserOpen = true;
	}

	function toggleNewRole(id: number) {
		newRoleIds = newRoleIds.includes(id) ? newRoleIds.filter((r) => r !== id) : [...newRoleIds, id];
	}

	async function createUser() {
		creatingUser = true;
		createUserError = false;
		try {
			const created = await adminApi.createUser(auth.accessToken!, {
				username: newUsername,
				email: newEmail,
				password: newPassword,
				is_staff: newIsStaff,
				is_active: newIsActive,
				groups: newRoleIds
			});
			users = [...users, created].sort((a, b) => a.username.localeCompare(b.username));
			createUserOpen = false;
		} catch {
			createUserError = true;
		} finally {
			creatingUser = false;
		}
	}

	// ── role modal (create + edit) ────────────────────────────────────────────────

	let roleModalOpen = $state(false);
	let editingRole = $state<AdminRole | null>(null);
	let roleName = $state('');
	let rolePermIds = $state<number[]>([]);
	let permissions = $state<AdminPermission[]>([]);
	let loadingPerms = $state(false);
	let savingRole = $state(false);
	let roleError = $state(false);

	const permsByApp = $derived(
		permissions.reduce(
			(acc, p) => {
				(acc[p.app_label] ??= []).push(p);
				return acc;
			},
			{} as Record<string, AdminPermission[]>
		)
	);

	async function openRoleModal(role: AdminRole | null = null) {
		editingRole = role;
		roleName = role?.name ?? '';
		rolePermIds = role?.permissions.map((p) => p.id) ?? [];
		roleError = false;

		if (permissions.length === 0) {
			loadingPerms = true;
			try {
				permissions = await adminApi.listPermissions(auth.accessToken!);
			} catch {
				// proceed without permissions list
			} finally {
				loadingPerms = false;
			}
		}

		roleModalOpen = true;
	}

	function togglePerm(id: number) {
		rolePermIds = rolePermIds.includes(id)
			? rolePermIds.filter((p) => p !== id)
			: [...rolePermIds, id];
	}

	async function saveRole() {
		savingRole = true;
		roleError = false;
		try {
			if (editingRole) {
				const updated = await adminApi.updateRole(auth.accessToken!, editingRole.id, {
					name: roleName,
					permissions: rolePermIds
				});
				roles = roles.map((r) => (r.id === updated.id ? updated : r));
			} else {
				const created = await adminApi.createRole(auth.accessToken!, {
					name: roleName,
					permissions: rolePermIds
				});
				roles = [...roles, created].sort((a, b) => a.name.localeCompare(b.name));
			}
			roleModalOpen = false;
		} catch {
			roleError = true;
		} finally {
			savingRole = false;
		}
	}

	// ── TOTP reset ────────────────────────────────────────────────────────────────

	let resettingTotp = $state(false);
	let totpResetSuccess = $state(false);
	let totpResetError = $state(false);

	async function resetEditUserTotp() {
		if (!editUser) return;
		if (!confirm($_('admin.reset_totp_confirm', { values: { name: editUser.username } }))) return;
		resettingTotp = true;
		totpResetSuccess = false;
		totpResetError = false;
		try {
			const updated = await adminApi.resetUserTotp(auth.accessToken!, editUser.id);
			users = users.map((u) => (u.id === updated.id ? updated : u));
			editUser = updated;
			totpResetSuccess = true;
		} catch {
			totpResetError = true;
		} finally {
			resettingTotp = false;
		}
	}

	// ── delete confirm modal ──────────────────────────────────────────────────────

	let deleteOpen = $state(false);
	let deleteTarget = $state<{ type: 'user' | 'role'; id: number; name: string } | null>(null);
	let deleting = $state(false);
	let deleteError = $state(false);

	function openDelete(type: 'user' | 'role', id: number, name: string) {
		deleteTarget = { type, id, name };
		deleteError = false;
		deleteOpen = true;
	}

	async function executeDelete() {
		if (!deleteTarget) return;
		deleting = true;
		deleteError = false;
		try {
			if (deleteTarget.type === 'user') {
				await adminApi.deleteUser(auth.accessToken!, deleteTarget.id);
				users = users.filter((u) => u.id !== deleteTarget!.id);
			} else {
				await adminApi.deleteRole(auth.accessToken!, deleteTarget.id);
				roles = roles.filter((r) => r.id !== deleteTarget!.id);
			}
			deleteOpen = false;
			deleteTarget = null;
		} catch {
			deleteError = true;
		} finally {
			deleting = false;
		}
	}
</script>

<Container class="py-4">
	<h4 class="mb-4">{$_('admin.title')}</h4>

	<Nav tabs class="mb-4">
		<NavItem>
			<NavLink active={activeTab === 'users'} onclick={() => (activeTab = 'users')} href="#">
				<i class="bi bi-people me-2"></i>{$_('admin.tab_users')}
				{#if !loading}
					<Badge color="secondary" class="ms-1">{users.length}</Badge>
				{/if}
			</NavLink>
		</NavItem>
		<NavItem>
			<NavLink active={activeTab === 'roles'} onclick={() => (activeTab = 'roles')} href="#">
				<i class="bi bi-shield-lock me-2"></i>{$_('admin.tab_roles')}
				{#if !loading}
					<Badge color="secondary" class="ms-1">{roles.length}</Badge>
				{/if}
			</NavLink>
		</NavItem>
	</Nav>

	{#if loading}
		<div class="text-center py-5"><Spinner /></div>
	{:else if loadError}
		<Alert color="danger">{$_('admin.error_load')}</Alert>
	{:else if activeTab === 'users'}
		{#if canCreateUser}
			<div class="d-flex justify-content-end mb-3">
				<Button color="primary" size="sm" onclick={openCreateUser}>
					<i class="bi bi-person-plus me-1"></i>{$_('admin.new_user')}
				</Button>
			</div>
		{/if}
		<div class="table-responsive">
			<Table hover class="align-middle">
				<thead class="table-light">
					<tr>
						<th>{$_('admin.username')}</th>
						<th>{$_('admin.email')}</th>
						<th>{$_('admin.roles')}</th>
						<th class="text-center">{$_('admin.active')}</th>
						<th class="text-center">{$_('admin.staff')}</th>
						<th></th>
					</tr>
				</thead>
				<tbody>
					{#each users as user (user.id)}
						<tr>
							<td class="fw-semibold">{user.username}</td>
							<td class="text-muted">{user.email}</td>
							<td>
								{#if user.groups.length}
									<div class="d-flex flex-wrap gap-1">
										{#each user.groups as role (role)}
											<Badge color="secondary" pill>{role}</Badge>
										{/each}
									</div>
								{:else}
									<span class="text-muted small">{$_('admin.no_roles')}</span>
								{/if}
							</td>
							<td class="text-center">
								{#if user.is_active}
									<i class="bi bi-check-circle-fill text-success"></i>
								{:else}
									<i class="bi bi-x-circle-fill text-danger"></i>
								{/if}
							</td>
							<td class="text-center">
								{#if user.is_staff}
									<i class="bi bi-shield-fill-check text-primary"></i>
								{:else}
									<span class="text-muted">—</span>
								{/if}
							</td>
							<td>
								<div class="d-flex gap-1">
									{#if canEditUsers}
										<Button color="outline-secondary" size="sm" onclick={() => openEditUser(user)}>
											<i class="bi bi-pencil me-1"></i>{$_('admin.edit')}
										</Button>
									{/if}
									{#if canDeleteUser}
										<Button
											color="outline-danger"
											size="sm"
											onclick={() => openDelete('user', user.id, user.username)}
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
	{:else}
		{#if canManageRoles}
			<div class="d-flex justify-content-end mb-3">
				<Button color="primary" size="sm" onclick={() => openRoleModal(null)}>
					<i class="bi bi-shield-plus me-1"></i>{$_('admin.new_role')}
				</Button>
			</div>
		{/if}
		<div class="table-responsive">
			<Table hover class="align-middle">
				<thead class="table-light">
					<tr>
						<th>{$_('admin.role_name')}</th>
						<th>{$_('admin.permissions')}</th>
						<th></th>
					</tr>
				</thead>
				<tbody>
					{#each roles as role (role.id)}
						<tr>
							<td class="fw-semibold">
								<i class="bi bi-shield me-2 text-secondary"></i>{role.name}
							</td>
							<td>
								{#if role.permissions.length}
									<span class="text-muted small"
										>{$_('admin.permissions_count', {
											values: { count: role.permissions.length }
										})}</span
									>
								{:else}
									<span class="text-muted small">{$_('admin.no_permissions')}</span>
								{/if}
							</td>
							<td>
								<div class="d-flex gap-1">
									{#if canManageRoles}
										<Button color="outline-secondary" size="sm" onclick={() => openRoleModal(role)}>
											<i class="bi bi-pencil me-1"></i>{$_('admin.edit')}
										</Button>
									{/if}
									{#if canDeleteRole}
										<Button
											color="outline-danger"
											size="sm"
											onclick={() => openDelete('role', role.id, role.name)}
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
</Container>

<!-- Edit User Modal -->
<Modal isOpen={editOpen} toggle={() => (editOpen = !editOpen)}>
	<ModalHeader toggle={() => (editOpen = false)}>
		{$_('admin.edit_user')}: <strong>{editUser?.username}</strong>
	</ModalHeader>
	<ModalBody>
		{#if saveError}
			<Alert color="danger" class="py-2">{$_('admin.error_save')}</Alert>
		{/if}
		<FormGroup class="mb-3">
			<div class="form-check form-switch">
				<Input
					type="switch"
					id="edit-active"
					bind:checked={editIsActive}
					label={$_('admin.active')}
				/>
			</div>
		</FormGroup>
		<FormGroup class="mb-3">
			<div class="form-check form-switch">
				<Input type="switch" id="edit-staff" bind:checked={editIsStaff} label={$_('admin.staff')} />
			</div>
		</FormGroup>
		{#if roles.length}
			<FormGroup>
				<Label>{$_('admin.roles')}</Label>
				<div class="d-flex flex-wrap gap-2 mt-1">
					{#each roles as role (role.id)}
						<div class="form-check">
							<input
								class="form-check-input"
								type="checkbox"
								id="edit-role-{role.id}"
								checked={editRoleIds.includes(role.id)}
								onchange={() => toggleEditRole(role.id)}
							/>
							<label class="form-check-label" for="edit-role-{role.id}">{role.name}</label>
						</div>
					{/each}
				</div>
			</FormGroup>
		{/if}
		{#if canEditUsers}
			<hr class="my-3" />
			<FormGroup class="mb-0">
				<Label class="text-muted text-uppercase small fw-semibold">{$_('admin.mfa_section')}</Label>
				<div class="d-flex align-items-center gap-2 mt-1">
					{#if editUser?.mfa_method === 'totp'}
						<Badge color="success"
							><i class="bi bi-phone me-1"></i>{$_('admin.mfa_method_totp')}</Badge
						>
						<Button
							color="outline-warning"
							size="sm"
							onclick={resetEditUserTotp}
							disabled={resettingTotp}
						>
							{#if resettingTotp}
								<Spinner size="sm" class="me-1" />
							{:else}
								<i class="bi bi-arrow-counterclockwise me-1"></i>
							{/if}
							{$_('admin.reset_totp')}
						</Button>
					{:else}
						<Badge color="secondary"
							><i class="bi bi-envelope me-1"></i>{$_('admin.mfa_method_email')}</Badge
						>
					{/if}
				</div>
				{#if totpResetSuccess}
					<Alert color="success" class="py-2 mt-2 mb-0">{$_('admin.reset_totp_ok')}</Alert>
				{/if}
				{#if totpResetError}
					<Alert color="danger" class="py-2 mt-2 mb-0">{$_('admin.error_reset_totp')}</Alert>
				{/if}
			</FormGroup>
		{/if}
	</ModalBody>
	<ModalFooter>
		<Button color="primary" onclick={saveUser} disabled={saving}>
			{#if saving}
				<Spinner size="sm" class="me-2" />{$_('admin.saving')}
			{:else}
				{$_('admin.save')}
			{/if}
		</Button>
		<Button color="secondary" onclick={() => (editOpen = false)}>{$_('admin.cancel')}</Button>
	</ModalFooter>
</Modal>

<!-- Create User Modal -->
<Modal isOpen={createUserOpen} toggle={() => (createUserOpen = !createUserOpen)}>
	<ModalHeader toggle={() => (createUserOpen = false)}>
		{$_('admin.create_user')}
	</ModalHeader>
	<ModalBody>
		{#if createUserError}
			<Alert color="danger" class="py-2">{$_('admin.error_create')}</Alert>
		{/if}
		<FormGroup class="mb-3">
			<Label for="new-username">{$_('admin.username')}</Label>
			<Input id="new-username" bind:value={newUsername} required />
		</FormGroup>
		<FormGroup class="mb-3">
			<Label for="new-email">{$_('admin.email')}</Label>
			<Input id="new-email" type="email" bind:value={newEmail} />
		</FormGroup>
		<FormGroup class="mb-3">
			<Label for="new-password">{$_('admin.password')}</Label>
			<Input id="new-password" type="password" bind:value={newPassword} required />
		</FormGroup>
		<FormGroup class="mb-3">
			<div class="form-check form-switch">
				<Input
					type="switch"
					id="new-active"
					bind:checked={newIsActive}
					label={$_('admin.active')}
				/>
			</div>
		</FormGroup>
		<FormGroup class="mb-3">
			<div class="form-check form-switch">
				<Input type="switch" id="new-staff" bind:checked={newIsStaff} label={$_('admin.staff')} />
			</div>
		</FormGroup>
		{#if roles.length}
			<FormGroup>
				<Label>{$_('admin.roles')}</Label>
				<div class="d-flex flex-wrap gap-2 mt-1">
					{#each roles as role (role.id)}
						<div class="form-check">
							<input
								class="form-check-input"
								type="checkbox"
								id="new-role-{role.id}"
								checked={newRoleIds.includes(role.id)}
								onchange={() => toggleNewRole(role.id)}
							/>
							<label class="form-check-label" for="new-role-{role.id}">{role.name}</label>
						</div>
					{/each}
				</div>
			</FormGroup>
		{/if}
	</ModalBody>
	<ModalFooter>
		<Button
			color="primary"
			onclick={createUser}
			disabled={creatingUser || !newUsername || !newPassword}
		>
			{#if creatingUser}
				<Spinner size="sm" class="me-2" />{$_('admin.saving')}
			{:else}
				{$_('admin.create_user')}
			{/if}
		</Button>
		<Button color="secondary" onclick={() => (createUserOpen = false)}>{$_('admin.cancel')}</Button>
	</ModalFooter>
</Modal>

<!-- Role Modal (create + edit) -->
<Modal isOpen={roleModalOpen} toggle={() => (roleModalOpen = !roleModalOpen)} size="lg">
	<ModalHeader toggle={() => (roleModalOpen = false)}>
		{editingRole ? $_('admin.edit_role') : $_('admin.create_role')}
		{#if editingRole}: <strong>{editingRole.name}</strong>{/if}
	</ModalHeader>
	<ModalBody>
		{#if roleError}
			<Alert color="danger" class="py-2">{$_('admin.error_save')}</Alert>
		{/if}
		<FormGroup class="mb-4">
			<Label for="role-name">{$_('admin.role_name')}</Label>
			<Input id="role-name" bind:value={roleName} required />
		</FormGroup>
		<FormGroup>
			<Label>{$_('admin.permissions')}</Label>
			{#if loadingPerms}
				<div class="text-center py-3"><Spinner size="sm" /></div>
			{:else if Object.keys(permsByApp).length === 0}
				<p class="text-muted small">{$_('admin.no_permissions')}</p>
			{:else}
				<div class="border rounded p-3" style="max-height: 320px; overflow-y: auto;">
					{#each Object.entries(permsByApp) as [appLabel, perms] (appLabel)}
						<div class="mb-3">
							<p class="text-muted text-uppercase small fw-semibold mb-1">{appLabel}</p>
							<div class="d-flex flex-wrap gap-x-3">
								{#each perms as perm (perm.id)}
									<div class="form-check w-100">
										<input
											class="form-check-input"
											type="checkbox"
											id="perm-{perm.id}"
											checked={rolePermIds.includes(perm.id)}
											onchange={() => togglePerm(perm.id)}
										/>
										<label class="form-check-label" for="perm-{perm.id}">{perm.name}</label>
									</div>
								{/each}
							</div>
						</div>
					{/each}
				</div>
			{/if}
		</FormGroup>
	</ModalBody>
	<ModalFooter>
		<Button color="primary" onclick={saveRole} disabled={savingRole || !roleName}>
			{#if savingRole}
				<Spinner size="sm" class="me-2" />{$_('admin.saving')}
			{:else}
				{$_('admin.save')}
			{/if}
		</Button>
		<Button color="secondary" onclick={() => (roleModalOpen = false)}>{$_('admin.cancel')}</Button>
	</ModalFooter>
</Modal>

<!-- Delete Confirm Modal -->
<Modal isOpen={deleteOpen} toggle={() => (deleteOpen = !deleteOpen)}>
	<ModalHeader toggle={() => (deleteOpen = false)}>
		{$_('admin.delete')}
	</ModalHeader>
	<ModalBody>
		{#if deleteError}
			<Alert color="danger" class="py-2">{$_('admin.error_delete')}</Alert>
		{/if}
		<p>{$_('admin.confirm_delete', { values: { name: deleteTarget?.name ?? '' } })}</p>
	</ModalBody>
	<ModalFooter>
		<Button color="danger" onclick={executeDelete} disabled={deleting}>
			{#if deleting}
				<Spinner size="sm" class="me-2" />{$_('admin.deleting')}
			{:else}
				{$_('admin.delete')}
			{/if}
		</Button>
		<Button color="secondary" onclick={() => (deleteOpen = false)}>{$_('admin.cancel')}</Button>
	</ModalFooter>
</Modal>
