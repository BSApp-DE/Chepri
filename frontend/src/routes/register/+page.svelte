<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { auth } from '#lib/stores/auth.svelte';
	import { appConfig } from '#lib/stores/config.svelte';
	import { goto } from '$app/navigation';
	import { errorKey as mapErrorKey } from '#lib/api/allauth';
	import { Alert, Button, Form, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';
	import FormField from '#lib/components/FormField.svelte';

	let username = $state('');
	let email = $state('');
	let password = $state('');
	let passwordConfirm = $state('');
	let errorKey = $state<string | null>(null);
	let errorDirect = $state<string | null>(null);

	$effect(() => {
		if (appConfig.loaded && !appConfig.allowRegistration) {
			goto('/login');
		}
	});

	async function handleSubmit(e: Event) {
		e.preventDefault();
		errorKey = null;
		errorDirect = null;

		if (password !== passwordConfirm) {
			errorKey = 'register.error_mismatch';
			return;
		}

		try {
			const result = await auth.signup(username, email, password);
			if (result.kind === 'invalid' || result.kind === 'forbidden') {
				const first = result.errors[0]?.message;
				const key = mapErrorKey(result.errors);
				if (key) errorKey = key;
				else if (first) errorDirect = first;
				else errorKey = 'register.error_failed';
			} else if (result.kind === 'error' || result.kind === 'not_found') {
				errorKey = 'register.error_failed';
			} else if (result.kind === 'authenticated') {
				goto('/profile');
			} else {
				// pending verify_email (or similar): the login page renders the next step
				goto('/login');
			}
		} catch {
			errorKey = 'register.error_unexpected';
		}
	}
</script>

<AuthCard title={$_('register.title')}>
	<Form onsubmit={handleSubmit}>
		<FormField
			id="username"
			label={$_('register.username')}
			bind:value={username}
			placeholder={$_('register.username_placeholder')}
			required
			autocomplete="username"
			icon="person"
		/>
		<FormField
			id="email"
			label={$_('register.email')}
			type="email"
			bind:value={email}
			placeholder={$_('register.email_placeholder')}
			required
			autocomplete="email"
			icon="envelope"
		/>
		<FormField
			id="password"
			label={$_('register.password')}
			type="password"
			bind:value={password}
			placeholder={$_('register.password_placeholder')}
			required
			autocomplete="new-password"
			icon="lock"
		/>
		<FormField
			id="password-confirm"
			label={$_('register.password_confirm')}
			type="password"
			bind:value={passwordConfirm}
			placeholder={$_('register.password_placeholder')}
			required
			autocomplete="new-password"
			icon="lock"
		/>
		{#if errorKey}
			<Alert color="danger" class="py-2 mb-3">{$_(errorKey)}</Alert>
		{:else if errorDirect}
			<Alert color="danger" class="py-2 mb-3">{errorDirect}</Alert>
		{/if}
		<Button type="submit" color="primary" class="w-100 mt-1" disabled={auth.loading}>
			{#if auth.loading}
				<Spinner size="sm" class="me-2" />{$_('register.loading')}
			{:else}
				{$_('register.submit')}
			{/if}
		</Button>
	</Form>
	<p class="text-center text-muted small mt-3 mb-0">
		{$_('register.have_account')}
		<a href="/login" class="text-decoration-none">{$_('nav.login')}</a>
	</p>
</AuthCard>
