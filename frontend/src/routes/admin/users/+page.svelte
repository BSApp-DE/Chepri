<script lang="ts">
	import { _, locale } from 'svelte-i18n';
	import { onDestroy, onMount } from 'svelte';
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
		Nav,
		NavItem,
		NavLink,
		FormGroup,
		Label,
		Input,
		Icon
	} from '@sveltestrap/sveltestrap';
	import {
		adminApi,
		adminErrorCode,
		type AdminRole,
		type AdminUser,
		type AdminUserPage
	} from '#lib/api/admin';
	import UserAccessTab from '#lib/components/sessions/UserAccessTab.svelte';
	import UserSecurityTab from '#lib/components/admin/UserSecurityTab.svelte';
	import UserActivityTab from '#lib/components/admin/UserActivityTab.svelte';
	import ReauthModal from '#lib/components/ReauthModal.svelte';
	import { reauth } from '#lib/stores/reauth.svelte';
	import { can } from '#lib/utils/adminAccess';

	const canCreate = $derived(can('users.add_user'));
	const canEdit = $derived(can('users.change_user'));
	const canDelete = $derived(can('users.delete_user'));

	let pageData = $state<AdminUserPage | null>(null);
	let roles = $state<AdminRole[]>([]);
	let loading = $state(true);
	let loadError = $state(false);
	let query = $state('');
	let page = $state(1);
	const pageSize = 25;
	const pages = $derived(pageData ? Math.max(1, Math.ceil(pageData.total / pageSize)) : 1);

	let timer: ReturnType<typeof setTimeout> | undefined;
	let requestId = 0;

	async function load() {
		const id = ++requestId;
		loading = true;
		loadError = false;
		try {
			const result = await adminApi.listUsers({ q: query.trim(), page, pageSize });
			if (id === requestId) pageData = result;
		} catch {
			if (id === requestId) loadError = true;
		} finally {
			if (id === requestId) loading = false;
		}
	}

	onMount(async () => {
		load();
		if (can('auth.view_group')) {
			try {
				roles = await adminApi.listRoles();
			} catch {
				// group assignment stays unavailable
			}
		}
	});
	onDestroy(() => clearTimeout(timer));

	function onSearch() {
		clearTimeout(timer);
		timer = setTimeout(() => {
			page = 1;
			load();
		}, 300);
	}

	function goPage(p: number) {
		page = Math.min(Math.max(1, p), pages);
		load();
	}

	function fmtDate(value: string | null): string {
		return value ? new Date(value).toLocaleString($locale ?? undefined) : $_('admin.never');
	}

	function errorText(e: unknown, fallbackKey: string): string {
		const code = adminErrorCode(e);
		return code ? $_(`admin.err.${code}`, { default: $_(fallbackKey) }) : $_(fallbackKey);
	}

	function replaceUser(updated: AdminUser) {
		if (!pageData) return;
		pageData = {
			...pageData,
			items: pageData.items.map((u) => (u.sub === updated.sub ? updated : u))
		};
		if (editUser?.sub === updated.sub) editUser = updated;
	}

	// ── edit modal ────────────────────────────────────────────────────────────────

	let editOpen = $state(false);
	let editUser = $state<AdminUser | null>(null);
	let fUsername = $state('');
	let fDisplayName = $state('');
	let fFirstName = $state('');
	let fLastName = $state('');
	let fLocale = $state('de');
	let fActive = $state(true);
	let fGroupIds = $state<number[]>([]);
	let saving = $state(false);
	let editError = $state('');
	let editNotice = $state('');
	let editTab = $state<'details' | 'security' | 'sessions' | 'grants' | 'activity'>('details');

	function openEdit(user: AdminUser) {
		editUser = user;
		fUsername = user.username;
		fDisplayName = user.display_name;
		fFirstName = user.first_name;
		fLastName = user.last_name;
		fLocale = user.locale;
		fActive = user.is_active;
		fGroupIds = user.groups.map((g) => g.id);
		editError = '';
		editNotice = '';
		editTab = 'details';
		editOpen = true;
	}

	function toggleGroup(list: number[], id: number): number[] {
		return list.includes(id) ? list.filter((x) => x !== id) : [...list, id];
	}

	async function saveUser() {
		if (!editUser) return;
		const adminGroup = roles.find((r) => r.protected);
		if (
			canManageGroups &&
			adminGroup &&
			fGroupIds.includes(adminGroup.id) &&
			!editUser.groups.some((g) => g.id === adminGroup.id) &&
			!confirm(
				`${$_('admin.admin_warning_title')}

${$_('admin.admin_warning', { values: { group: adminGroup.name } })}`
			)
		) {
			return;
		}
		saving = true;
		editError = '';
		try {
			const updated = await adminApi.updateUser(editUser.sub, {
				username: fUsername.trim() !== editUser.username ? fUsername.trim() : undefined,
				display_name: fDisplayName,
				first_name: fFirstName,
				last_name: fLastName,
				locale: fLocale,
				is_active: fActive,
				groups: canManageGroups ? fGroupIds : undefined
			});
			replaceUser(updated);
			editOpen = false;
		} catch (e) {
			editError = errorText(e, 'admin.error_save');
		} finally {
			saving = false;
		}
	}

	async function removeAvatar() {
		if (!editUser || !confirm($_('admin.confirm_remove_avatar'))) return;
		editError = '';
		try {
			replaceUser(await adminApi.removeAvatar(editUser.sub));
		} catch (e) {
			editError = errorText(e, 'admin.error_action');
		}
	}

	const canManageGroups = $derived(roles.length > 0 && canEdit);

	// ── create modal ──────────────────────────────────────────────────────────────

	let createOpen = $state(false);
	let nEmail = $state('');
	let nDisplayName = $state('');
	let nLocale = $state('de');
	let nActive = $state(true);
	let nGroupIds = $state<number[]>([]);
	let creating = $state(false);
	let createError = $state('');

	function openCreate() {
		nEmail = '';
		nDisplayName = '';
		nLocale = 'de';
		nActive = true;
		nGroupIds = [];
		createError = '';
		createOpen = true;
	}

	async function createUser() {
		creating = true;
		createError = '';
		try {
			await adminApi.createUser({
				email: nEmail.trim(),
				display_name: nDisplayName.trim(),
				locale: nLocale,
				is_active: nActive,
				groups: nGroupIds
			});
			createOpen = false;
			query = '';
			page = 1;
			await load();
		} catch (e) {
			createError = errorText(e, 'admin.error_create');
		} finally {
			creating = false;
		}
	}

	// ── confirmed admin actions ───────────────────────────────────────────────────

	type ActionKind = 'deactivate' | 'reset_mfa' | 'resend' | 'delete';
	let confirmOpen = $state(false);
	let confirmKind = $state<ActionKind>('deactivate');
	let confirmUser = $state<AdminUser | null>(null);
	let confirmBusy = $state(false);
	let confirmError = $state('');

	function askConfirm(kind: ActionKind, user: AdminUser) {
		confirmKind = kind;
		confirmUser = user;
		confirmError = '';
		confirmOpen = true;
	}

	async function runAction() {
		const user = confirmUser;
		if (!user) return;
		confirmBusy = true;
		confirmError = '';
		try {
			if (confirmKind === 'deactivate') {
				replaceUser(await adminApi.deactivateUser(user.sub));
				fActive = false;
			} else if (confirmKind === 'reset_mfa') {
				const r = await reauth.guarded(() => adminApi.resetMfa(user.sub));
				if (r.kind === 'cancelled') return;
				if (r.kind !== 'ok') throw new Error('reset_failed');
				replaceUser(r.data);
			} else if (confirmKind === 'resend') {
				await adminApi.resendInvitation(user.sub);
				editNotice = $_('admin.notice_invitation_sent');
			} else {
				await adminApi.deleteUser(user.sub);
				editOpen = false;
				await load();
			}
			confirmOpen = false;
		} catch (e) {
			confirmError = errorText(e, 'admin.error_action');
		} finally {
			confirmBusy = false;
		}
	}

	/** Re-reads the edited user after a sensitive action (e-mail, MFA, …). */
	async function refreshEditUser() {
		if (!editUser) return;
		try {
			replaceUser(await adminApi.getUser(editUser.sub));
		} catch {
			/* list is refreshed on the next load */
		}
	}

	function mfaLabel(method: string): string {
		return $_(`admin.mfa.${method}`, { default: method });
	}
</script>

<div class="d-flex flex-wrap gap-2 justify-content-between mb-3">
	<Input
		type="search"
		class="w-auto flex-grow-1"
		style="max-width: 24rem"
		placeholder={$_('admin.search_placeholder')}
		aria-label={$_('admin.search_placeholder')}
		bind:value={query}
		oninput={onSearch}
	/>
	{#if canCreate}
		<Button color="primary" size="sm" onclick={openCreate}>
			<i class="bi bi-person-plus me-1"></i>{$_('admin.new_user')}
		</Button>
	{/if}
</div>

{#if loadError}
	<Alert color="danger">{$_('admin.error_load')}</Alert>
{:else if !pageData}
	<div class="text-center py-5"><Spinner /></div>
{:else}
	<div class="table-responsive" class:opacity-50={loading}>
		<Table hover class="align-middle">
			<thead>
				<tr>
					<th>{$_('admin.user')}</th>
					<th>{$_('admin.email')}</th>
					<th>{$_('admin.roles')}</th>
					<th>{$_('admin.mfa_title')}</th>
					<th>{$_('admin.last_login')}</th>
					<th class="text-center">{$_('admin.active')}</th>
					<th></th>
				</tr>
			</thead>
			<tbody>
				{#each pageData.items as user (user.sub)}
					<tr>
						<td>
							<div class="d-flex align-items-center gap-2">
								{#if user.avatar_url}
									<img src={user.avatar_url} alt="" width="32" height="32" class="rounded-circle" />
								{:else}
									<Icon name="person-circle" class="fs-4 text-secondary" />
								{/if}
								<div>
									<div class="fw-semibold">{user.display_name || user.email}</div>
									<div class="text-muted small">{user.username}</div>
								</div>
							</div>
						</td>
						<td>
							{user.email}
							{#if user.email_verified}
								<Badge color="success" pill>{$_('admin.verified')}</Badge>
							{:else}
								<Badge color="warning" pill>{$_('admin.unverified')}</Badge>
							{/if}
						</td>
						<td>
							{#if user.groups.length}
								<div class="d-flex flex-wrap gap-1">
									{#each user.groups as g (g.id)}
										<Badge color="secondary" pill>{g.name}</Badge>
									{/each}
								</div>
							{:else}
								<span class="text-muted small">{$_('admin.no_roles')}</span>
							{/if}
						</td>
						<td>
							{#if user.mfa_methods.length}
								{user.mfa_methods.map(mfaLabel).join(', ')}
							{:else}
								<span class="text-muted small">{$_('admin.mfa_none')}</span>
							{/if}
						</td>
						<td class="small">{fmtDate(user.last_login)}</td>
						<td class="text-center">
							{#if user.is_active}
								<i class="bi bi-check-circle-fill text-success" title={$_('admin.active')}></i>
							{:else}
								<i class="bi bi-x-circle-fill text-danger" title={$_('admin.inactive')}></i>
							{/if}
						</td>
						<td class="text-nowrap">
							{#if canEdit}
								<Button color="outline-secondary" size="sm" onclick={() => openEdit(user)}>
									<i class="bi bi-pencil me-1"></i>{$_('admin.edit')}
								</Button>
							{/if}
						</td>
					</tr>
				{:else}
					<tr><td colspan="7" class="text-center text-muted py-4">{$_('admin.no_users')}</td></tr>
				{/each}
			</tbody>
		</Table>
	</div>

	<div class="d-flex flex-wrap gap-2 justify-content-between align-items-center">
		<span class="text-muted small">
			{$_('admin.users_count', { values: { count: pageData.total } })}
		</span>
		<div class="d-flex align-items-center gap-2">
			<Button
				size="sm"
				color="outline-secondary"
				disabled={page <= 1 || loading}
				onclick={() => goPage(page - 1)}
				aria-label={$_('admin.prev')}
			>
				<i class="bi bi-chevron-left"></i>
			</Button>
			<span class="small">{$_('admin.page_of', { values: { page, pages } })}</span>
			<Button
				size="sm"
				color="outline-secondary"
				disabled={page >= pages || loading}
				onclick={() => goPage(page + 1)}
				aria-label={$_('admin.next')}
			>
				<i class="bi bi-chevron-right"></i>
			</Button>
		</div>
	</div>
{/if}

<!-- Edit user -->
<Modal isOpen={editOpen} toggle={() => (editOpen = false)} size="lg">
	<ModalHeader toggle={() => (editOpen = false)}>
		{$_('admin.edit_user')}: <strong>{editUser?.email}</strong>
	</ModalHeader>
	<ModalBody>
		<Nav tabs class="mb-3">
			{#each ['details', 'security', 'sessions', 'grants', 'activity'] as const as t (t)}
				<NavItem>
					<NavLink
						active={editTab === t}
						href="#"
						onclick={(e) => {
							e.preventDefault();
							editTab = t;
						}}
					>
						{$_(`admin.edit_tab_${t}`)}
					</NavLink>
				</NavItem>
			{/each}
		</Nav>
		{#if editUser && editTab === 'security'}
			<UserSecurityTab user={editUser} onchanged={refreshEditUser} />
		{:else if editUser && editTab === 'activity'}
			<UserActivityTab sub={editUser.sub} />
		{:else if editUser && (editTab === 'sessions' || editTab === 'grants')}
			<UserAccessTab sub={editUser.sub} kind={editTab} />
		{/if}
		{#if editTab === 'details'}
			{#if editError}<Alert color="danger" class="py-2">{editError}</Alert>{/if}
			{#if editNotice}<Alert color="success" class="py-2">{editNotice}</Alert>{/if}
			{#if editUser}
				<div class="row g-3">
					<FormGroup class="col-12">
						<Label for="e-username">{$_('admin.username')}</Label>
						<Input id="e-username" bind:value={fUsername} maxlength={150} />
						<small class="text-muted">{$_('admin.username_hint')}</small>
					</FormGroup>
					<FormGroup class="col-md-6">
						<Label for="e-display">{$_('admin.display_name')}</Label>
						<Input id="e-display" bind:value={fDisplayName} maxlength={150} />
					</FormGroup>
					<FormGroup class="col-md-6">
						<Label for="e-locale">{$_('admin.locale')}</Label>
						<Input id="e-locale" type="select" bind:value={fLocale}>
							<option value="de">{$_('admin.locale_de')}</option>
							<option value="en">{$_('admin.locale_en')}</option>
						</Input>
					</FormGroup>
					<FormGroup class="col-md-6">
						<Label for="e-first">{$_('admin.first_name')}</Label>
						<Input id="e-first" bind:value={fFirstName} maxlength={150} />
					</FormGroup>
					<FormGroup class="col-md-6">
						<Label for="e-last">{$_('admin.last_name')}</Label>
						<Input id="e-last" bind:value={fLastName} maxlength={150} />
					</FormGroup>
				</div>
				<FormGroup class="my-3">
					<Input
						type="switch"
						id="e-active"
						bind:checked={fActive}
						disabled={editUser.is_self}
						label={$_('admin.active')}
					/>
				</FormGroup>
				{#if canManageGroups}
					<FormGroup class="mb-3">
						<Label>{$_('admin.roles')}</Label>
						<div class="d-flex flex-wrap gap-3 mt-1">
							{#each roles as role (role.id)}
								<div class="form-check">
									<input
										class="form-check-input"
										type="checkbox"
										id="e-role-{role.id}"
										checked={fGroupIds.includes(role.id)}
										onchange={() => (fGroupIds = toggleGroup(fGroupIds, role.id))}
									/>
									<label class="form-check-label" for="e-role-{role.id}">{role.name}</label>
								</div>
							{/each}
						</div>
					</FormGroup>
				{/if}

				{#if editUser.avatar_url}
					<Button color="outline-secondary" size="sm" class="mb-3" onclick={removeAvatar}>
						<i class="bi bi-image me-1"></i>{$_('admin.remove_avatar')}
					</Button>
				{/if}

				<h6 class="mt-2">{$_('admin.rights_readonly')}</h6>
				<p class="mb-3">
					{#if editUser.is_staff}<Badge color="secondary" class="me-1">
							{$_('admin.flag_staff')}
						</Badge>{/if}
					{#if editUser.is_superuser}<Badge color="danger">{$_('admin.flag_superuser')}</Badge>{/if}
					{#if !editUser.is_staff && !editUser.is_superuser}
						<span class="text-muted">{$_('admin.flag_none')}</span>
					{/if}
				</p>

				<h6 class="mt-4">{$_('admin.mfa_title')}</h6>
				<p class="mb-3">
					{#if editUser.mfa_methods.length}
						{editUser.mfa_methods.map(mfaLabel).join(', ')}
					{:else}
						<span class="text-muted">{$_('admin.mfa_none')}</span>
					{/if}
				</p>

				<h6>{$_('admin.app_roles')}</h6>
				{#if editUser.app_roles.length}
					<ul class="list-unstyled small mb-3">
						{#each editUser.app_roles as ar (`${ar.app_id}:${ar.role_key}:${ar.via}`)}
							<li>
								<strong>{ar.app_name}</strong> · {ar.role_name}
								<span class="text-muted">
									({ar.via === 'user' ? $_('admin.via_direct') : ar.via})
								</span>
							</li>
						{/each}
					</ul>
				{:else}
					<p class="text-muted small">{$_('admin.no_app_roles')}</p>
				{/if}

				{#if canEdit}
					<div class="d-flex flex-wrap gap-2 border-top pt-3">
						<Button
							color="outline-secondary"
							size="sm"
							onclick={() => askConfirm('resend', editUser!)}
							disabled={!editUser.is_active}
						>
							<i class="bi bi-envelope me-1"></i>{$_('admin.action_resend')}
						</Button>
						{#if !editUser.is_self}
							<Button
								color="outline-warning"
								size="sm"
								onclick={() => askConfirm('reset_mfa', editUser!)}
								disabled={!editUser.mfa_methods.length}
							>
								<i class="bi bi-shield-x me-1"></i>{$_('admin.action_reset_mfa')}
							</Button>
							<Button
								color="outline-danger"
								size="sm"
								onclick={() => askConfirm('deactivate', editUser!)}
								disabled={!editUser.is_active}
							>
								<i class="bi bi-person-slash me-1"></i>{$_('admin.action_deactivate')}
							</Button>
							{#if canDelete}
								<Button color="danger" size="sm" onclick={() => askConfirm('delete', editUser!)}>
									<i class="bi bi-trash me-1"></i>{$_('admin.delete')}
								</Button>
							{/if}
						{/if}
					</div>
				{/if}
			{/if}
		{/if}
	</ModalBody>
	<ModalFooter>
		<Button color="primary" onclick={saveUser} disabled={saving || editTab !== 'details'}>
			{#if saving}<Spinner size="sm" class="me-2" />{$_('admin.saving')}{:else}{$_(
					'admin.save'
				)}{/if}
		</Button>
		<Button color="secondary" onclick={() => (editOpen = false)}>{$_('admin.cancel')}</Button>
	</ModalFooter>
</Modal>

<!-- Create user -->
<Modal isOpen={createOpen} toggle={() => (createOpen = false)}>
	<ModalHeader toggle={() => (createOpen = false)}>{$_('admin.create_user')}</ModalHeader>
	<ModalBody>
		{#if createError}<Alert color="danger" class="py-2">{createError}</Alert>{/if}
		<p class="text-muted small">{$_('admin.create_hint')}</p>
		<FormGroup class="mb-3">
			<Label for="n-email">{$_('admin.email')}</Label>
			<Input id="n-email" type="email" bind:value={nEmail} autocomplete="off" required />
		</FormGroup>
		<FormGroup class="mb-3">
			<Label for="n-display">{$_('admin.display_name')}</Label>
			<Input id="n-display" bind:value={nDisplayName} maxlength={150} />
		</FormGroup>
		<FormGroup class="mb-3">
			<Label for="n-locale">{$_('admin.locale')}</Label>
			<Input id="n-locale" type="select" bind:value={nLocale}>
				<option value="de">{$_('admin.locale_de')}</option>
				<option value="en">{$_('admin.locale_en')}</option>
			</Input>
		</FormGroup>
		<FormGroup class="mb-3">
			<Input type="switch" id="n-active" bind:checked={nActive} label={$_('admin.active')} />
		</FormGroup>
		{#if roles.length}
			<FormGroup>
				<Label>{$_('admin.roles')}</Label>
				<div class="d-flex flex-wrap gap-3 mt-1">
					{#each roles as role (role.id)}
						<div class="form-check">
							<input
								class="form-check-input"
								type="checkbox"
								id="n-role-{role.id}"
								checked={nGroupIds.includes(role.id)}
								onchange={() => (nGroupIds = toggleGroup(nGroupIds, role.id))}
							/>
							<label class="form-check-label" for="n-role-{role.id}">{role.name}</label>
						</div>
					{/each}
				</div>
			</FormGroup>
		{/if}
	</ModalBody>
	<ModalFooter>
		<Button color="primary" onclick={createUser} disabled={creating || !nEmail.trim()}>
			{#if creating}<Spinner size="sm" class="me-2" />{$_('admin.saving')}{:else}{$_(
					'admin.create_user'
				)}{/if}
		</Button>
		<Button color="secondary" onclick={() => (createOpen = false)}>{$_('admin.cancel')}</Button>
	</ModalFooter>
</Modal>

<!-- Confirmation dialog for admin actions -->
<Modal isOpen={confirmOpen} toggle={() => (confirmOpen = false)}>
	<ModalHeader toggle={() => (confirmOpen = false)}>
		{$_(`admin.confirm.${confirmKind}_title`)}
	</ModalHeader>
	<ModalBody>
		{#if confirmError}<Alert color="danger" class="py-2">{confirmError}</Alert>{/if}
		<p class="mb-0">
			{$_(`admin.confirm.${confirmKind}`, { values: { name: confirmUser?.email ?? '' } })}
		</p>
	</ModalBody>
	<ModalFooter>
		<Button
			color={confirmKind === 'resend' ? 'primary' : 'danger'}
			onclick={runAction}
			disabled={confirmBusy}
		>
			{#if confirmBusy}<Spinner size="sm" class="me-2" />{/if}{$_('admin.confirm_button')}
		</Button>
		<Button color="secondary" onclick={() => (confirmOpen = false)}>{$_('admin.cancel')}</Button>
	</ModalFooter>
</Modal>

<ReauthModal />
