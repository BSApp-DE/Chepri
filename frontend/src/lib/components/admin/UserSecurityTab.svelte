<script lang="ts">
	import { _, locale } from 'svelte-i18n';
	import { Alert, Badge, Button, Input, Spinner } from '@sveltestrap/sveltestrap';
	import {
		adminApi,
		adminErrorCode,
		type AdminAuthenticator,
		type AdminEmail,
		type AdminUser
	} from '#lib/api/admin';
	import type { AuthResult } from '#lib/api/allauth';
	import { reauth } from '#lib/stores/reauth.svelte';
	import { formatDateTime } from '#lib/utils/format';

	let { user, onchanged }: { user: AdminUser; onchanged: () => void } = $props();

	let emails = $state<AdminEmail[]>([]);
	let authenticators = $state<AdminAuthenticator[]>([]);
	let newEmail = $state('');
	let loading = $state(true);
	let busy = $state(false);
	let error = $state('');
	let notice = $state('');

	async function load() {
		loading = true;
		try {
			[emails, authenticators] = await Promise.all([
				adminApi.listEmails(user.sub),
				adminApi.listAuthenticators(user.sub)
			]);
		} catch {
			error = $_('admin.error_load');
		} finally {
			loading = false;
		}
	}

	/** Confirm, run with re-authentication, report errors by backend code. */
	async function run<D>(
		confirmText: string | null,
		action: () => Promise<AuthResult<D>>,
		after?: (data: D) => void
	) {
		if (confirmText && !confirm(confirmText)) return;
		busy = true;
		error = '';
		notice = '';
		try {
			const r = await reauth.guarded(action);
			if (r.kind === 'cancelled') return;
			if (r.kind !== 'ok') throw new Error('failed');
			after?.(r.data);
			onchanged();
		} catch (e) {
			const code = adminErrorCode(e);
			error = code
				? $_(`admin.err.${code}`, { default: $_('admin.error_action') })
				: $_('admin.error_action');
		} finally {
			busy = false;
		}
	}

	const addEmail = () =>
		run(
			null,
			() => adminApi.addEmail(user.sub, newEmail.trim()),
			(list) => {
				emails = list;
				newEmail = '';
			}
		);

	const setList = (list: AdminEmail[]) => (emails = list);

	$effect(() => {
		void user.sub;
		load();
	});
</script>

{#if error}<Alert color="danger" class="py-2">{error}</Alert>{/if}
{#if notice}<Alert color="success" class="py-2">{notice}</Alert>{/if}
{#if loading}
	<Spinner size="sm" />
{:else}
	<h6>{$_('admin.sec.emails')}</h6>
	<ul class="list-group mb-2">
		{#each emails as e (e.id)}
			<li class="list-group-item d-flex flex-wrap gap-2 align-items-center">
				<span class="me-auto">
					{e.email}
					{#if e.primary}<Badge color="primary" class="ms-1">{$_('admin.sec.primary')}</Badge>{/if}
					<Badge color={e.verified ? 'success' : 'secondary'} class="ms-1">
						{$_(e.verified ? 'admin.verified' : 'admin.unverified')}
					</Badge>
				</span>
				{#if !user.is_self}
					{#if !e.verified}
						<Button
							size="sm"
							color="outline-secondary"
							disabled={busy}
							onclick={() =>
								run(
									$_('admin.sec.confirm_verify', { values: { email: e.email } }),
									() => adminApi.verifyEmail(user.sub, e.id),
									setList
								)}
						>
							{$_('admin.sec.mark_verified')}
						</Button>
					{/if}
					{#if !e.primary}
						<Button
							size="sm"
							color="outline-secondary"
							disabled={busy || !e.verified}
							onclick={() =>
								run(
									$_('admin.sec.confirm_primary', { values: { email: e.email } }),
									() => adminApi.makeEmailPrimary(user.sub, e.id),
									setList
								)}
						>
							{$_('admin.sec.make_primary')}
						</Button>
						<Button
							size="sm"
							color="outline-danger"
							disabled={busy}
							aria-label={$_('admin.delete')}
							onclick={() =>
								run(
									$_('admin.sec.confirm_delete_email', { values: { email: e.email } }),
									() => adminApi.deleteEmail(user.sub, e.id),
									setList
								)}
						>
							<i class="bi bi-trash"></i>
						</Button>
					{/if}
				{/if}
			</li>
		{/each}
	</ul>
	{#if !user.is_self}
		<form
			class="d-flex gap-2 mb-4"
			onsubmit={(ev) => {
				ev.preventDefault();
				addEmail();
			}}
		>
			<Input
				type="email"
				bind:value={newEmail}
				placeholder={$_('admin.sec.add_email_placeholder')}
				aria-label={$_('admin.sec.add_email_placeholder')}
				required
			/>
			<Button color="primary" size="sm" type="submit" disabled={busy || !newEmail.trim()}>
				{$_('admin.sec.add_email')}
			</Button>
		</form>
	{/if}

	<h6>{$_('admin.sec.authenticators')}</h6>
	{#if !authenticators.length}
		<p class="text-muted small">{$_('admin.mfa_none')}</p>
	{:else}
		<ul class="list-group mb-4">
			{#each authenticators as a (a.id)}
				<li class="list-group-item d-flex flex-wrap gap-2 align-items-center">
					<span class="me-auto">
						<i class="bi {a.type === 'webauthn' ? 'bi-key' : 'bi-phone'} me-1"></i>
						{$_(`admin.mfa.${a.type}`)}{a.name ? ` – ${a.name}` : ''}
						<span class="text-muted small ms-2">
							{$_('admin.sec.last_used')}:
							{a.last_used_at ? formatDateTime(a.last_used_at, $locale) : '—'}
						</span>
					</span>
					{#if !user.is_self}
						<Button
							size="sm"
							color="outline-danger"
							disabled={busy}
							onclick={() =>
								run(
									$_('admin.sec.confirm_remove_authenticator', {
										values: { type: $_(`admin.mfa.${a.type}`), name: user.email }
									}),
									() => adminApi.deleteAuthenticator(user.sub, a.id),
									() => {
										authenticators = authenticators.filter((x) => x.id !== a.id);
										notice = $_('admin.sec.authenticator_removed');
									}
								)}
						>
							<i class="bi bi-trash me-1"></i>{$_('admin.sec.remove')}
						</Button>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}

	{#if !user.is_self}
		<h6>{$_('admin.sec.password')}</h6>
		<p class="small text-muted">{$_('admin.sec.force_reset_hint')}</p>
		<Button
			color="outline-warning"
			size="sm"
			disabled={busy || !user.is_active}
			onclick={() =>
				run(
					$_('admin.sec.confirm_force_reset', { values: { name: user.email } }),
					() => adminApi.forcePasswordReset(user.sub),
					() => (notice = $_('admin.sec.force_reset_done'))
				)}
		>
			<i class="bi bi-key me-1"></i>{$_('admin.sec.force_reset')}
		</Button>
	{/if}
{/if}
