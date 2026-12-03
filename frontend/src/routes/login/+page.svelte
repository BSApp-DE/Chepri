<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { auth } from '#lib/stores/auth.svelte';
	import { appConfig } from '#lib/stores/config.svelte';
	import { goto } from '$app/navigation';
	import { errorKey as mapErrorKey, type AuthResult } from '#lib/api/allauth';
	import { Alert, Button, Form, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';
	import FormField from '#lib/components/FormField.svelte';

	let username = $state('');
	let password = $state('');
	let pin = $state('');
	let errorKey = $state<string | null>(null);

	const stepHint = $derived(
		auth.pendingFlow === 'login_by_code'
			? 'mfa.email_hint'
			: auth.pendingFlow === 'verify_email'
				? 'mfa.verify_email_hint'
				: 'mfa.mfa_hint'
	);

	$effect(() => {
		if (auth.initialized && auth.isAuthenticated) goto('/');
	});

	function failure(result: AuthResult): string | null {
		if (result.kind === 'invalid' || result.kind === 'forbidden') {
			return mapErrorKey(result.errors) ?? 'auth_error.invalid';
		}
		if (result.kind === 'error') return 'auth_error.unexpected';
		return null;
	}

	async function handleCredentials(e: Event) {
		e.preventDefault();
		errorKey = null;
		try {
			const result = await auth.login(username, password);
			errorKey = failure(result);
			// 'pending' → auth.pendingFlow switches the UI to the next step
			// 'authenticated' → the effect above redirects
			if (result.kind === 'unauthenticated') errorKey = 'auth_error.unexpected';
		} catch {
			errorKey = 'auth_error.unexpected';
		}
	}

	async function handleCode(e: Event) {
		e.preventDefault();
		errorKey = null;
		try {
			const result = await auth.submitCode(pin);
			errorKey = failure(result);
			pin = '';
		} catch {
			errorKey = 'auth_error.unexpected';
			pin = '';
		}
	}

	async function cancelStep() {
		await auth.logout();
		pin = '';
		errorKey = null;
	}
</script>

{#if auth.pendingFlow === 'login_by_code' || auth.pendingFlow === 'mfa_authenticate' || auth.pendingFlow === 'verify_email'}
	<AuthCard title={$_('mfa.step_title')}>
		<p class="text-muted small mb-3">
			{$_(stepHint)}
		</p>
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
			<Button type="submit" color="primary" class="w-100 mt-1" disabled={auth.loading}>
				{#if auth.loading}
					<Spinner size="sm" class="me-2" />{$_('login.loading')}
				{:else}
					{$_('mfa.submit')}
				{/if}
			</Button>
		</Form>
		<p class="text-center text-muted small mt-3 mb-0">
			<button type="button" class="btn btn-link btn-sm p-0 text-muted" onclick={cancelStep}>
				{$_('mfa.back')}
			</button>
		</p>
	</AuthCard>
{:else}
	<AuthCard title={$_('login.title')}>
		<Form onsubmit={handleCredentials}>
			<FormField
				id="username"
				label={$_('login.username')}
				bind:value={username}
				placeholder={$_('login.username_placeholder')}
				required
				autocomplete="username"
				icon="person"
			/>
			<FormField
				id="password"
				label={$_('login.password')}
				type="password"
				bind:value={password}
				placeholder={$_('login.password_placeholder')}
				required
				autocomplete="current-password"
				icon="lock"
			/>
			{#if errorKey}
				<Alert color="danger" class="py-2 mb-3">{$_(errorKey)}</Alert>
			{/if}
			<Button type="submit" color="primary" class="w-100 mt-1" disabled={auth.loading}>
				{#if auth.loading}
					<Spinner size="sm" class="me-2" />{$_('login.loading')}
				{:else}
					{$_('login.submit')}
				{/if}
			</Button>
		</Form>
		{#if appConfig.allowRegistration}
			<p class="text-center text-muted small mt-3 mb-0">
				{$_('login.no_account')}
				<a href="/register" class="text-decoration-none">{$_('nav.register')}</a>
			</p>
		{/if}
	</AuthCard>
{/if}
