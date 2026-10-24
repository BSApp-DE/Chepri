<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { auth } from '#lib/stores/auth.svelte';
	import { appConfig } from '#lib/stores/config.svelte';
	import { goto } from '$app/navigation';
	import { APIError } from '#lib/api/client';
	import { Alert, Button, Form, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';
	import FormField from '#lib/components/FormField.svelte';

	let username = $state('');
	let password = $state('');
	let pin = $state('');
	let errorKey = $state<string | null>(null);

	async function handleCredentials(e: Event) {
		e.preventDefault();
		errorKey = null;
		try {
			await auth.login(username, password);
			// auth.mfaPending is now true → UI switches to PIN step
		} catch (err) {
			errorKey =
				err instanceof APIError && err.status === 401
					? 'login.error_invalid'
					: 'login.error_unexpected';
		}
	}

	async function handleMfa(e: Event) {
		e.preventDefault();
		errorKey = null;
		try {
			await auth.verifyMfa(pin);
			goto('/');
		} catch (err) {
			if (err instanceof APIError && err.status === 401) {
				errorKey = 'mfa.error_invalid';
			} else {
				errorKey = 'mfa.error_unexpected';
			}
			pin = '';
		}
	}

	function cancelMfa() {
		auth.cancelMfa();
		pin = '';
		errorKey = null;
	}
</script>

{#if auth.mfaPending}
	<AuthCard title={$_('mfa.step_title')}>
		<p class="text-muted small mb-3">
			{auth.mfaMethod === 'totp' ? $_('mfa.totp_hint') : $_('mfa.email_hint')}
		</p>
		<Form onsubmit={handleMfa}>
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
			<button type="button" class="btn btn-link btn-sm p-0 text-muted" onclick={cancelMfa}>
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
