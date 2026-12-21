<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onDestroy, onMount } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { appConfig } from '#lib/stores/config.svelte';
	import { allauth } from '#lib/api/allauth';
	import { Alert, Button, Form, Icon, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';
	import FormField from '#lib/components/FormField.svelte';
	import { nextTarget, followNext, loginHintFromNext, loginStep, withNext } from '#lib/utils/next';
	import { failureKey } from '#lib/utils/authResult';
	import { conditionalUiSupported, getAssertion, webauthnSupported } from '#lib/utils/webauthn';

	// Prefilled from the app's OIDC `login_hint` (only an editable suggestion, Issue #40).
	let email = $state(loginHintFromNext(nextTarget(page.url)));
	let password = $state('');
	let errorKey = $state<string | null>(null);
	let passkeyBusy = $state(false);
	const passkeyAvailable = webauthnSupported();
	let conditionalAbort: AbortController | null = null;

	// Authenticated → continue to the (validated) target; pending → matching step page.
	$effect(() => {
		if (!auth.initialized) return;
		if (auth.isAuthenticated) followNext(nextTarget(page.url), goto);
		else if (auth.pendingFlow === 'mfa_authenticate') goto(loginStep('/login/mfa', page.url));
		else if (auth.pendingFlow === 'login_by_code' || auth.pendingFlow === 'verify_email')
			goto(loginStep('/login/code', page.url));
	});

	async function passkeyLogin(conditional: boolean, signal?: AbortSignal) {
		const options = await allauth.webauthnLoginOptions();
		if (options.kind !== 'ok') throw new Error('options');
		const credential = await getAssertion(options.data.request_options, { conditional, signal });
		if (!credential) return;
		const result = await auth.loginWithPasskey(credential);
		errorKey = failureKey(result);
	}

	onMount(async () => {
		if (!(await conditionalUiSupported())) return;
		conditionalAbort = new AbortController();
		try {
			await passkeyLogin(true, conditionalAbort.signal);
		} catch {
			// conditional UI is best effort; the explicit button stays available
		}
	});

	onDestroy(() => conditionalAbort?.abort());

	async function handlePasskey() {
		errorKey = null;
		conditionalAbort?.abort();
		conditionalAbort = null;
		passkeyBusy = true;
		try {
			await passkeyLogin(false);
		} catch {
			errorKey = 'login.passkey_failed';
		} finally {
			passkeyBusy = false;
		}
	}

	async function handleCredentials(e: Event) {
		e.preventDefault();
		errorKey = null;
		try {
			const result = await auth.login(email, password);
			errorKey = failureKey(result);
			if (result.kind === 'unauthenticated') errorKey = 'auth_error.unexpected';
		} catch {
			errorKey = 'auth_error.unexpected';
		}
		password = '';
	}
</script>

<AuthCard title={$_('login.title')}>
	{#if page.url.searchParams.get('registered')}
		<Alert color="success" class="py-2 mb-3">{$_('login.registered')}</Alert>
	{/if}
	{#if passkeyAvailable}
		<Button
			type="button"
			color="primary"
			class="w-100 mb-3"
			disabled={auth.loading || passkeyBusy}
			onclick={handlePasskey}
		>
			{#if passkeyBusy}
				<Spinner size="sm" class="me-2" />{$_('login.loading')}
			{:else}
				<Icon name="key" class="me-2" />{$_('login.passkey')}
			{/if}
		</Button>
		<div class="d-flex align-items-center text-muted small mb-3">
			<hr class="flex-grow-1 m-0" />
			<span class="px-2">{$_('login.or')}</span>
			<hr class="flex-grow-1 m-0" />
		</div>
	{/if}
	<Form onsubmit={handleCredentials}>
		<FormField
			id="email"
			label={$_('login.email')}
			type="email"
			bind:value={email}
			placeholder={$_('register.email_placeholder')}
			required
			autocomplete="email webauthn"
			icon="envelope"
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
		<Button
			type="submit"
			color="primary"
			outline={passkeyAvailable}
			class="w-100 mt-1"
			disabled={auth.loading}
		>
			{#if auth.loading}
				<Spinner size="sm" class="me-2" />{$_('login.loading')}
			{:else}
				{$_('login.submit')}
			{/if}
		</Button>
	</Form>
	<p class="text-center small mt-3 mb-0">
		<a href="/reset-password" class="text-decoration-none">{$_('login.forgot_password')}</a>
	</p>
	{#if appConfig.allowRegistration}
		<p class="text-center text-muted small mt-2 mb-0">
			{$_('login.no_account')}
			<a href={withNext('/signup', page.url)} class="text-decoration-none">{$_('nav.register')}</a>
		</p>
	{/if}
</AuthCard>
