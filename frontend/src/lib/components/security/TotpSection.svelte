<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { allauth } from '#lib/api/allauth';
	import { reauth } from '#lib/stores/reauth.svelte';
	import { failureKey } from '#lib/utils/authResult';
	import { Alert, Badge, Button, Card, CardBody, Form, Spinner } from '@sveltestrap/sveltestrap';
	import QRCode from 'qrcode';
	import CodeInput from '../CodeInput.svelte';

	interface Props {
		active: boolean;
		onchange: () => Promise<void> | void;
		oncodes: () => Promise<void> | void;
	}

	let { active, onchange, oncodes }: Props = $props();

	let secret = $state('');
	let uri = $state('');
	let qr = $state('');
	let pin = $state('');
	let setup = $state(false);
	let busy = $state(false);
	let errorKeyValue = $state<string | null>(null);
	let successKey = $state<string | null>(null);

	$effect(() => {
		if (uri) QRCode.toDataURL(uri, { width: 200, margin: 2 }).then((u) => (qr = u));
	});

	async function start() {
		errorKeyValue = null;
		successKey = null;
		busy = true;
		try {
			const r = await allauth.getTotp();
			if (r.kind === 'not_found') {
				secret = String(r.meta?.secret ?? '');
				uri = String(r.meta?.totp_url ?? '');
			}
			setup = !!secret;
			if (!setup) errorKeyValue = 'totp.error_failed';
		} catch {
			errorKeyValue = 'totp.error_failed';
		} finally {
			busy = false;
		}
	}

	async function confirmSetup(e: Event) {
		e.preventDefault();
		errorKeyValue = null;
		busy = true;
		try {
			const r = await reauth.guarded(() => allauth.activateTotp(pin));
			if (r.kind === 'cancelled') return;
			if (r.kind === 'invalid') {
				errorKeyValue = 'totp.error_invalid';
				return;
			}
			if (failureKey(r)) {
				errorKeyValue = 'totp.error_failed';
				return;
			}
			successKey = 'totp.enabled_ok';
			setup = false;
			pin = '';
			await oncodes();
			await onchange();
		} catch {
			errorKeyValue = 'totp.error_failed';
		} finally {
			busy = false;
		}
	}

	async function disable() {
		if (!confirm($_('totp.confirm_disable'))) return;
		errorKeyValue = null;
		successKey = null;
		busy = true;
		try {
			const r = await reauth.guarded(() => allauth.deactivateTotp());
			if (r.kind === 'cancelled') return;
			const key = failureKey(r);
			if (key) {
				errorKeyValue = key === 'auth_error.unexpected' ? 'totp.error_failed' : key;
				return;
			}
			successKey = 'totp.disabled_ok';
			await onchange();
		} catch {
			errorKeyValue = 'totp.error_failed';
		} finally {
			busy = false;
		}
	}
</script>

<Card class="shadow-sm mb-4">
	<CardBody class="p-4">
		<h6 class="text-muted text-uppercase small fw-semibold mb-3">{$_('totp.section')}</h6>

		<div class="d-flex align-items-center gap-2 mb-3">
			<span class="small text-secondary">{$_('profile.mfa_active')}:</span>
			{#if active}
				<Badge color="success"><span class="me-1">✓</span>{$_('totp.method_totp')}</Badge>
			{:else}
				<Badge color="secondary">{$_('totp.method_email')}</Badge>
			{/if}
		</div>

		{#if successKey}<Alert color="success" class="py-2">{$_(successKey)}</Alert>{/if}
		{#if errorKeyValue}<Alert color="danger" class="py-2">{$_(errorKeyValue)}</Alert>{/if}

		{#if setup}
			<p class="small text-muted mb-2">{$_('totp.scan_hint')}</p>
			{#if qr}<img src={qr} alt={$_('totp.qr_alt')} class="mb-3 d-block" />{/if}
			<p class="small text-muted mb-1">{$_('totp.secret_label')}</p>
			<!-- prettier-ignore -->
			<code class="d-block mb-3 p-2 bg-body-secondary rounded small user-select-all">{secret}</code>
			<Form onsubmit={confirmSetup}>
				<CodeInput id="totp-pin" label={$_('totp.confirm_label')} length={6} bind:value={pin} />
				<div class="d-flex gap-2">
					<Button type="submit" color="primary" disabled={busy || pin.length !== 6}>
						{#if busy}<Spinner size="sm" class="me-2" />{$_('totp.confirming')}{:else}{$_(
								'totp.confirm_btn'
							)}{/if}
					</Button>
					<Button type="button" color="secondary" outline onclick={() => (setup = false)}>
						{$_('admin.cancel')}
					</Button>
				</div>
			</Form>
		{:else if active}
			<Button color="danger" outline onclick={disable} disabled={busy}>
				{#if busy}<Spinner size="sm" class="me-2" />{/if}{$_('totp.disable_btn')}
			</Button>
		{:else}
			<Button color="primary" outline onclick={start} disabled={busy}>
				{#if busy}<Spinner size="sm" class="me-2" />{/if}{$_('totp.setup_btn')}
			</Button>
		{/if}
	</CardBody>
</Card>
