<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { allauth, type Authenticator } from '#lib/api/allauth';
	import { reauth } from '#lib/stores/reauth.svelte';
	import { failureKey } from '#lib/utils/authResult';
	import { Alert, Badge, Button, Card, CardBody, Spinner } from '@sveltestrap/sveltestrap';
	import RecoveryCodes from '../RecoveryCodes.svelte';

	interface Props {
		/** The recovery-code authenticator, if any. */
		status: Authenticator | null;
		/** Codes to display once (set by the page after TOTP/passkey generated them). */
		codes: string[];
		onchange: () => Promise<void> | void;
		onshow: (codes: string[]) => void;
		ondismiss: () => void;
	}

	let { status, codes, onchange, onshow, ondismiss }: Props = $props();

	let busy = $state(false);
	let errorKeyValue = $state<string | null>(null);

	async function regenerate() {
		if (!confirm($_('recovery.confirm_regenerate'))) return;
		errorKeyValue = null;
		busy = true;
		try {
			const r = await reauth.guarded(() => allauth.regenerateRecoveryCodes());
			if (r.kind === 'cancelled') return;
			const key = failureKey(r);
			if (key) {
				errorKeyValue = key;
				return;
			}
			const data = (r.kind === 'ok' ? r.data : undefined) as
				{ unused_codes?: string[] } | undefined;
			onshow(data?.unused_codes ?? []);
			await onchange();
		} catch {
			errorKeyValue = 'auth_error.unexpected';
		} finally {
			busy = false;
		}
	}
</script>

<Card class="shadow-sm mb-4">
	<CardBody class="p-4">
		<h6 class="text-muted text-uppercase small fw-semibold mb-3">{$_('recovery.section')}</h6>

		{#if errorKeyValue}<Alert color="danger" class="py-2">{$_(errorKeyValue)}</Alert>{/if}

		{#if codes.length}
			<RecoveryCodes {codes} oncontinue={ondismiss} />
		{:else if status}
			<p class="mb-3">
				{$_('recovery.status')}
				<Badge color={(status.unused_code_count ?? 0) > 2 ? 'success' : 'warning'}>
					{$_('recovery.remaining', {
						values: { count: status.unused_code_count ?? 0, total: status.total_code_count ?? 0 }
					})}
				</Badge>
			</p>
			<Button color="primary" outline onclick={regenerate} disabled={busy}>
				{#if busy}<Spinner size="sm" class="me-2" />{/if}{$_('recovery.regenerate')}
			</Button>
		{:else}
			<p class="text-muted small mb-0">{$_('recovery.none')}</p>
		{/if}
	</CardBody>
</Card>
