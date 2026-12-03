<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onDestroy } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { Alert, Button, Form, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';
	import FormField from '#lib/components/FormField.svelte';
	import { nextTarget } from '#lib/utils/next';
	import { failureKey } from '#lib/utils/authResult';

	const RESEND_COOLDOWN = 30;

	let pin = $state('');
	let errorKey = $state<string | null>(null);
	let infoKey = $state<string | null>(null);
	let cooldown = $state(RESEND_COOLDOWN);
	let timer: ReturnType<typeof setInterval> | undefined;

	const hint = $derived(
		auth.pendingFlow === 'verify_email' ? 'mfa.verify_email_hint' : 'mfa.email_hint'
	);

	function startCooldown() {
		cooldown = RESEND_COOLDOWN;
		clearInterval(timer);
		timer = setInterval(() => {
			cooldown -= 1;
			if (cooldown <= 0) clearInterval(timer);
		}, 1000);
	}
	startCooldown();
	onDestroy(() => clearInterval(timer));

	$effect(() => {
		if (!auth.initialized) return;
		if (auth.isAuthenticated) goto(nextTarget(page.url), { replaceState: true });
		else if (auth.pendingFlow !== 'login_by_code' && auth.pendingFlow !== 'verify_email')
			goto('/login', { replaceState: true });
	});

	async function handleCode(e: Event) {
		e.preventDefault();
		errorKey = infoKey = null;
		try {
			errorKey = failureKey(await auth.submitCode(pin.trim()));
		} catch {
			errorKey = 'auth_error.unexpected';
		}
		pin = '';
	}

	async function resend() {
		errorKey = infoKey = null;
		try {
			const result = await auth.resendCode();
			errorKey = failureKey(result);
			if (!errorKey) infoKey = 'mfa.resent';
			startCooldown();
		} catch {
			errorKey = 'auth_error.unexpected';
		}
	}

	async function cancel() {
		await auth.logout();
		goto('/login');
	}
</script>

<AuthCard title={$_('mfa.step_title')}>
	<p class="text-muted small mb-3">{$_(hint)}</p>
	<Form onsubmit={handleCode}>
		<FormField
			id="pin"
			label={$_('mfa.pin_label')}
			bind:value={pin}
			placeholder={$_('mfa.pin_placeholder')}
			required
			autocomplete="one-time-code"
			icon="shield-lock"
		/>
		{#if errorKey}
			<Alert color="danger" class="py-2 mb-3">{$_(errorKey)}</Alert>
		{/if}
		{#if infoKey}
			<Alert color="success" class="py-2 mb-3">{$_(infoKey)}</Alert>
		{/if}
		<Button type="submit" color="primary" class="w-100 mt-1" disabled={auth.loading}>
			{#if auth.loading}
				<Spinner size="sm" class="me-2" />{$_('login.loading')}
			{:else}
				{$_('mfa.submit')}
			{/if}
		</Button>
	</Form>
	<div class="d-flex justify-content-between mt-3 small">
		<button type="button" class="btn btn-link btn-sm p-0 text-muted" onclick={cancel}>
			{$_('mfa.back')}
		</button>
		<button
			type="button"
			class="btn btn-link btn-sm p-0"
			disabled={cooldown > 0 || auth.loading}
			onclick={resend}
		>
			{cooldown > 0 ? $_('mfa.resend_in', { values: { seconds: cooldown } }) : $_('mfa.resend')}
		</button>
	</div>
</AuthCard>
