<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Alert, Button, Spinner } from '@sveltestrap/sveltestrap';
	import { sessionsApi, type Grant, type SessionInfo } from '#lib/api/sessions';
	import SessionList from './SessionList.svelte';
	import GrantList from './GrantList.svelte';

	let { sub, kind }: { sub: string; kind: 'sessions' | 'grants' } = $props();

	let sessions = $state<SessionInfo[]>([]);
	let grants = $state<Grant[]>([]);
	let loading = $state(true);
	let error = $state('');

	async function load() {
		loading = true;
		error = '';
		try {
			if (kind === 'sessions') sessions = await sessionsApi.userSessions(sub);
			else grants = await sessionsApi.userGrants(sub);
		} catch {
			error = $_(kind === 'sessions' ? 'sessions.load_error' : 'grants.load_error');
		} finally {
			loading = false;
		}
	}

	async function run(action: () => Promise<unknown>, message: string) {
		if (!confirm(message)) return;
		error = '';
		try {
			await action();
			await load();
		} catch {
			error = $_(kind === 'sessions' ? 'sessions.revoke_error' : 'grants.revoke_error');
		}
	}

	$effect(() => {
		void sub;
		void kind;
		load();
	});
</script>

{#if error}<Alert color="danger" class="py-2">{error}</Alert>{/if}
{#if loading}
	<Spinner size="sm" />
{:else if kind === 'sessions'}
	{#if !sessions.length}
		<p class="text-muted">{$_('sessions.empty')}</p>
	{:else}
		<div class="mb-2">
			<Button
				color="outline-danger"
				size="sm"
				onclick={() =>
					run(() => sessionsApi.revokeUserSessions(sub), $_('sessions.admin_confirm_all'))}
			>
				{$_('sessions.revoke_all')}
			</Button>
		</div>
		<!-- the admin's own browser is never marked "this device" for another user's list -->
		<SessionList
			{sessions}
			showCurrent={false}
			onrevoke={(s) =>
				run(() => sessionsApi.revokeUserSession(sub, s.id), $_('sessions.confirm_one'))}
		/>
	{/if}
{:else if !grants.length}
	<p class="text-muted">{$_('grants.empty_admin')}</p>
{:else}
	<GrantList
		{grants}
		onrevoke={(g) =>
			run(
				() => sessionsApi.revokeUserGrant(sub, g.client_id),
				$_('grants.confirm', { values: { name: g.name } })
			)}
	/>
{/if}
