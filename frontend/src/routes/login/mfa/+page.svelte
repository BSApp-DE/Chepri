<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { allauth } from '#lib/api/allauth';
	import { Alert, Button, Form, Icon, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';
	import CodeInput from '#lib/components/CodeInput.svelte';
	import { nextTarget, followNext, loginStep } from '#lib/utils/next';
	import { failureKey } from '#lib/utils/authResult';
	import { getAssertion, webauthnSupported } from '#lib/utils/webauthn';

	let code = $state('');
	let recovery = $state(false);
	let errorKey = $state<string | null>(null);
	let keyBusy = $state(false);

	const hasWebauthn = $derived(auth.mfaTypes.includes('webauthn') && webauthnSupported());
	const hasCode = $derived(
		auth.mfaTypes.length === 0 ||
			auth.mfaTypes.includes('totp') ||
			auth.mfaTypes.includes('recovery_codes')
	);
	const hasRecovery = $derived(
		auth.mfaTypes.length === 0 || auth.mfaTypes.includes('recovery_codes')
	);

	$effect(() => {
		if (!auth.initialized) return;
		if (auth.isAuthenticated) followNext(nextTarget(page.url), goto);
		else if (auth.pendingFlow !== 'mfa_authenticate')
			goto(loginStep('/login', page.url), { replaceState: true });
	});

	async function handleCode(e: Event) {
		e.preventDefault();
		errorKey = null;
		try {
			errorKey = failureKey(await auth.submitCode(code.trim()));
		} catch {
			errorKey = 'auth_error.unexpected';
		}
		code = '';
	}

	async function useSecurityKey() {
		errorKey = null;
		keyBusy = true;
		try {
			const options = await allauth.webauthnAuthenticateOptions();
			if (options.kind !== 'ok') throw new Error('options');
			const credential = await getAssertion(options.data.request_options);
			if (credential) errorKey = failureKey(await auth.submitWebauthn(credential));
		} catch {
			errorKey = 'login.passkey_failed';
		} finally {
			keyBusy = false;
		}
	}

	async function cancel() {
		await auth.logout();
		goto('/login');
	}
</script>

<AuthCard title={$_('mfa.step_title')}>
	{#if hasWebauthn}
		<Button
			type="button"
			color="primary"
			class="w-100 mb-3"
			disabled={auth.loading || keyBusy}
			onclick={useSecurityKey}
		>
			{#if keyBusy}
				<Spinner size="sm" class="me-2" />{$_('login.loading')}
			{:else}
				<Icon name="key" class="me-2" />{$_('mfa.use_passkey')}
			{/if}
		</Button>
	{/if}
	{#if hasCode}
		<p class="text-muted small mb-3">{$_(recovery ? 'mfa.recovery_hint' : 'mfa.totp_hint')}</p>
		<Form onsubmit={handleCode}>
			{#key recovery}
				<CodeInput
					autofocus
					id="code"
					label={$_(recovery ? 'mfa.recovery_label' : 'mfa.totp_label')}
					bind:value={code}
					length={recovery ? 8 : 6}
					mode="numeric"
				/>
			{/key}
			{#if errorKey}
				<Alert color="danger" class="py-2 mb-3">{$_(errorKey)}</Alert>
			{/if}
			<Button
				type="submit"
				color="primary"
				class="w-100 mt-1"
				disabled={auth.loading || code.length < (recovery ? 8 : 6)}
			>
				{#if auth.loading}
					<Spinner size="sm" class="me-2" />{$_('login.loading')}
				{:else}
					{$_('mfa.submit')}
				{/if}
			</Button>
		</Form>
		{#if hasRecovery}
			<p class="text-center small mt-3 mb-0">
				<button
					type="button"
					class="btn btn-link btn-sm p-0"
					onclick={() => {
						recovery = !recovery;
						code = '';
						errorKey = null;
					}}
				>
					{$_(recovery ? 'mfa.use_totp' : 'mfa.use_recovery')}
				</button>
			</p>
		{/if}
	{:else if errorKey}
		<Alert color="danger" class="py-2 mb-3">{$_(errorKey)}</Alert>
	{/if}
	<p class="text-center text-muted small mt-2 mb-0">
		<button type="button" class="btn btn-link btn-sm p-0 text-muted" onclick={cancel}>
			{$_('mfa.back')}
		</button>
	</p>
</AuthCard>
