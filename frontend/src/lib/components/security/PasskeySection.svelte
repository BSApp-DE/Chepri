<script lang="ts">
	import { _, locale } from 'svelte-i18n';
	import { allauth, type Authenticator } from '#lib/api/allauth';
	import { reauth } from '#lib/stores/reauth.svelte';
	import { failureKey } from '#lib/utils/authResult';
	import { createCredential, webauthnSupported } from '#lib/utils/webauthn';
	import { Alert, Button, Card, CardBody, Form, Icon, Spinner } from '@sveltestrap/sveltestrap';
	import FormField from '../FormField.svelte';

	interface Props {
		passkeys: Authenticator[];
		hasPassword: boolean;
		onchange: () => Promise<void> | void;
		/** Called when allauth generated recovery codes together with the first passkey. */
		oncodes: () => Promise<void> | void;
	}

	let { passkeys, hasPassword, onchange, oncodes }: Props = $props();

	let newName = $state('');
	let adding = $state(false);
	let busy = $state(false);
	let errorKeyValue = $state<string | null>(null);
	let successKey = $state<string | null>(null);
	let renamingId = $state<number | null>(null);
	let renameValue = $state('');

	const isLast = $derived(!hasPassword && passkeys.length <= 1);

	function fmt(ts?: number | null): string {
		return ts ? new Date(ts * 1000).toLocaleString($locale ?? undefined) : $_('passkeys.never');
	}

	function fail(r: Parameters<typeof failureKey>[0]) {
		if (r.kind === 'cancelled') return true;
		const key = failureKey(r);
		if (key) errorKeyValue = key;
		return !!key;
	}

	async function add(e: Event) {
		e.preventDefault();
		errorKeyValue = null;
		successKey = null;
		busy = true;
		try {
			const opts = await reauth.guarded(() => allauth.webauthnCreateOptions());
			if (opts.kind !== 'ok') {
				fail(opts);
				return;
			}
			const credential = await createCredential(opts.data.creation_options);
			if (!credential) return; // dialog dismissed
			const r = await reauth.guarded(() => allauth.addWebauthn(newName.trim(), credential));
			if (fail(r)) return;
			if (r.kind === 'ok' && r.meta?.recovery_codes_generated) await oncodes();
			successKey = 'passkeys.added_ok';
			newName = '';
			adding = false;
			await onchange();
		} catch {
			errorKeyValue = 'passkeys.error_failed';
		} finally {
			busy = false;
		}
	}

	async function rename(e: Event, id: number) {
		e.preventDefault();
		errorKeyValue = null;
		busy = true;
		try {
			const r = await reauth.guarded(() => allauth.renameWebauthn(id, renameValue.trim()));
			if (fail(r)) return;
			renamingId = null;
			await onchange();
		} catch {
			errorKeyValue = 'passkeys.error_failed';
		} finally {
			busy = false;
		}
	}

	async function remove(p: Authenticator) {
		if (p.id === undefined || !confirm($_('passkeys.confirm_delete', { values: { name: p.name } })))
			return;
		errorKeyValue = null;
		successKey = null;
		busy = true;
		try {
			const id = p.id;
			const r = await reauth.guarded(() => allauth.removeWebauthn([id]));
			if (fail(r)) return;
			successKey = 'passkeys.deleted_ok';
			await onchange();
		} catch {
			errorKeyValue = 'passkeys.error_failed';
		} finally {
			busy = false;
		}
	}
</script>

<Card class="shadow-sm mb-4">
	<CardBody class="p-4">
		<h6 class="text-muted text-uppercase small fw-semibold mb-3">{$_('passkeys.section')}</h6>

		{#if successKey}<Alert color="success" class="py-2">{$_(successKey)}</Alert>{/if}
		{#if errorKeyValue}<Alert color="danger" class="py-2">{$_(errorKeyValue)}</Alert>{/if}

		{#if passkeys.length === 0}
			<p class="text-muted small">{$_('passkeys.none')}</p>
		{:else}
			<ul class="list-group mb-3">
				{#each passkeys as p (p.id)}
					<li class="list-group-item">
						{#if renamingId === p.id && p.id !== undefined}
							{@const id = p.id}
							<Form onsubmit={(e: Event) => rename(e, id)}>
								<FormField
									id="rename-passkey"
									label={$_('passkeys.name')}
									bind:value={renameValue}
									required
									icon="key"
								/>
								<div class="d-flex gap-2">
									<Button type="submit" size="sm" color="primary" disabled={busy}>
										{$_('profile.save')}
									</Button>
									<Button
										type="button"
										size="sm"
										color="secondary"
										outline
										onclick={() => (renamingId = null)}
									>
										{$_('admin.cancel')}
									</Button>
								</div>
							</Form>
						{:else}
							<div class="d-flex justify-content-between align-items-start gap-2 flex-wrap">
								<div>
									<div class="fw-semibold"><Icon name="key" class="me-1" />{p.name}</div>
									<div class="small text-muted">
										{$_('passkeys.created')}: {fmt(p.created_at)} · {$_('passkeys.last_used')}:
										{fmt(p.last_used_at)}
									</div>
								</div>
								<div class="d-flex gap-2">
									<Button
										size="sm"
										color="secondary"
										outline
										disabled={busy}
										onclick={() => {
											renamingId = p.id ?? null;
											renameValue = p.name ?? '';
										}}
									>
										{$_('passkeys.rename')}
									</Button>
									<Button
										size="sm"
										color="danger"
										outline
										disabled={busy || isLast}
										title={isLast ? $_('passkeys.last_hint') : undefined}
										onclick={() => remove(p)}
									>
										{$_('passkeys.delete')}
									</Button>
								</div>
							</div>
						{/if}
					</li>
				{/each}
			</ul>
			{#if isLast}
				<p class="text-muted small">{$_('passkeys.last_hint')}</p>
			{/if}
		{/if}

		{#if !webauthnSupported()}
			<Alert color="warning" class="py-2 small">{$_('passkeys.unsupported')}</Alert>
		{:else if adding}
			<Form onsubmit={add}>
				<FormField
					id="new-passkey-name"
					label={$_('passkeys.name')}
					bind:value={newName}
					placeholder={$_('passkeys.name_placeholder')}
					required
					icon="key"
				/>
				<div class="d-flex gap-2">
					<Button type="submit" color="primary" disabled={busy}>
						{#if busy}<Spinner size="sm" class="me-2" />{/if}{$_('passkeys.create')}
					</Button>
					<Button type="button" color="secondary" outline onclick={() => (adding = false)}>
						{$_('admin.cancel')}
					</Button>
				</div>
			</Form>
		{:else}
			<Button color="primary" outline onclick={() => (adding = true)}>
				<Icon name="plus-lg" class="me-1" />{$_('passkeys.add')}
			</Button>
		{/if}
	</CardBody>
</Card>
