<script lang="ts">
	import { _ } from 'svelte-i18n';
	import {
		Modal,
		ModalBody,
		ModalHeader,
		Form,
		Alert,
		Button,
		Spinner
	} from '@sveltestrap/sveltestrap';
	import { allauth, errorKey } from '#lib/api/allauth';
	import { reauth } from '#lib/stores/reauth.svelte';
	import { getAssertion, webauthnSupported } from '#lib/utils/webauthn';
	import FormField from './FormField.svelte';

	type Mode = 'password' | 'code' | 'passkey';

	let mode = $state<Mode>('password');
	let password = $state('');
	let code = $state('');
	let busy = $state(false);
	let errorKeyValue = $state<string | null>(null);

	const hasCode = $derived(
		reauth.mfaTypes.includes('totp') || reauth.mfaTypes.includes('recovery_codes')
	);
	const hasPasskey = $derived(reauth.mfaTypes.includes('webauthn') && webauthnSupported());
	const modes = $derived<Mode[]>([
		...(reauth.canPassword ? (['password'] as const) : []),
		...(hasCode ? (['code'] as const) : []),
		...(hasPasskey ? (['passkey'] as const) : [])
	]);

	$effect(() => {
		if (reauth.open) {
			password = '';
			code = '';
			errorKeyValue = null;
			mode = modes[0] ?? 'password';
		}
	});

	async function run(call: () => ReturnType<typeof allauth.reauthenticate>) {
		busy = true;
		errorKeyValue = null;
		try {
			const r = await call();
			if (r.kind === 'invalid' || r.kind === 'forbidden') {
				errorKeyValue = errorKey(r.errors) ?? 'auth_error.credentials';
			} else if (r.kind === 'ok' || r.kind === 'authenticated') {
				reauth.finish(true);
			} else if (r.kind !== 'pending' && r.kind !== 'reauth_required') {
				errorKeyValue = 'auth_error.unexpected';
			} else {
				// allauth wants a further step (e.g. 2nd factor); offer what it lists now
				reauth.flows = r.flows;
			}
		} catch {
			errorKeyValue = 'auth_error.unexpected';
		} finally {
			busy = false;
		}
	}

	function submitPassword(e: Event) {
		e.preventDefault();
		return run(() => allauth.reauthenticate(password));
	}

	function submitCode(e: Event) {
		e.preventDefault();
		return run(() => allauth.mfaReauthenticate(code.replace(/[\s-]/g, '')));
	}

	async function usePasskey() {
		busy = true;
		errorKeyValue = null;
		try {
			const opts = await allauth.webauthnReauthOptions();
			if (opts.kind !== 'ok') {
				errorKeyValue = 'auth_error.unexpected';
				return;
			}
			const credential = await getAssertion(opts.data.request_options);
			if (!credential) return; // cancelled in the browser dialog
			busy = false;
			await run(() => allauth.webauthnReauthenticate(credential));
		} catch {
			errorKeyValue = 'passkeys.error_failed';
		} finally {
			busy = false;
		}
	}
</script>

<Modal isOpen={reauth.open} toggle={() => reauth.finish(false)} backdrop="static">
	<ModalHeader toggle={() => reauth.finish(false)}>{$_('reauth.title')}</ModalHeader>
	<ModalBody>
		<p class="text-muted small">{$_('reauth.hint')}</p>

		{#if modes.length > 1}
			<div class="btn-group w-100 mb-3" role="group" aria-label={$_('reauth.methods')}>
				{#each modes as m (m)}
					<Button
						type="button"
						size="sm"
						color="primary"
						outline={mode !== m}
						onclick={() => {
							mode = m;
							errorKeyValue = null;
						}}
					>
						{$_(`reauth.mode_${m}`)}
					</Button>
				{/each}
			</div>
		{/if}

		{#if errorKeyValue}
			<Alert color="danger" class="py-2">{$_(errorKeyValue)}</Alert>
		{/if}

		{#if mode === 'password'}
			<Form onsubmit={submitPassword}>
				<FormField
					id="reauth-password"
					label={$_('profile.current_password')}
					type="password"
					bind:value={password}
					placeholder={$_('profile.password_placeholder')}
					required
					autocomplete="current-password"
					icon="lock"
				/>
				<Button type="submit" color="primary" disabled={busy}>
					{#if busy}<Spinner size="sm" class="me-2" />{/if}{$_('mfa.submit')}
				</Button>
			</Form>
		{:else if mode === 'code'}
			<Form onsubmit={submitCode}>
				<FormField
					id="reauth-code"
					label={$_('reauth.code_label')}
					bind:value={code}
					placeholder={$_('mfa.pin_placeholder')}
					required
					autocomplete="one-time-code"
					icon="shield-check"
				/>
				<Button type="submit" color="primary" disabled={busy}>
					{#if busy}<Spinner size="sm" class="me-2" />{/if}{$_('mfa.submit')}
				</Button>
			</Form>
		{:else}
			<Button type="button" color="primary" disabled={busy} onclick={usePasskey}>
				{#if busy}<Spinner size="sm" class="me-2" />{/if}{$_('mfa.use_passkey')}
			</Button>
		{/if}
	</ModalBody>
</Modal>
