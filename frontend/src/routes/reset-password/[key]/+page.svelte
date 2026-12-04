<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { allauth } from '#lib/api/allauth';
	import { auth } from '#lib/stores/auth.svelte';
	import { failureKey } from '#lib/utils/authResult';
	import { Alert, Button, Form, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';
	import FormField from '#lib/components/FormField.svelte';

	const key = $derived(page.params.key ?? '');

	let state_ = $state<'checking' | 'invalid' | 'form' | 'done'>('checking');
	let password = $state('');
	let confirm = $state('');
	let busy = $state(false);
	let errorKey = $state<string | null>(null);

	onMount(async () => {
		try {
			const result = await allauth.validateResetKey(key);
			state_ = result.kind === 'ok' ? 'form' : 'invalid';
		} catch {
			state_ = 'invalid';
		}
	});

	async function handleSubmit(e: Event) {
		e.preventDefault();
		errorKey = null;
		if (password !== confirm) {
			errorKey = 'register.error_mismatch';
			return;
		}
		busy = true;
		try {
			const result = await allauth.resetPassword(key, password);
			if (result.kind === 'invalid' || result.kind === 'forbidden') {
				errorKey = failureKey(result);
			} else if (result.kind === 'gone' || result.kind === 'not_found') {
				state_ = 'invalid';
			} else {
				// A reset must never skip the second factor: drop any session it might have created.
				if (result.kind === 'authenticated') await auth.logout();
				state_ = 'done';
				setTimeout(() => goto('/login'), 2500);
			}
		} catch {
			errorKey = 'auth_error.unexpected';
		} finally {
			password = confirm = '';
			busy = false;
		}
	}
</script>

<AuthCard title={$_('reset.new_title')}>
	{#if state_ === 'checking'}
		<div class="text-center"><Spinner size="sm" /></div>
	{:else if state_ === 'invalid'}
		<Alert color="danger" class="py-2">{$_('auth_error.key')}</Alert>
		<p class="text-center small mb-0">
			<a href="/reset-password" class="text-decoration-none">{$_('reset.request_new')}</a>
		</p>
	{:else if state_ === 'done'}
		<Alert color="success" class="py-2 mb-0">{$_('reset.done')}</Alert>
	{:else}
		<Form onsubmit={handleSubmit}>
			<FormField
				id="password"
				label={$_('reset.new_password')}
				type="password"
				bind:value={password}
				placeholder={$_('login.password_placeholder')}
				required
				autocomplete="new-password"
				icon="lock"
			/>
			<FormField
				id="confirm"
				label={$_('register.password_confirm')}
				type="password"
				bind:value={confirm}
				placeholder={$_('login.password_placeholder')}
				required
				autocomplete="new-password"
				icon="lock"
			/>
			{#if errorKey}
				<Alert color="danger" class="py-2 mb-3">{$_(errorKey)}</Alert>
			{/if}
			<Button type="submit" color="primary" class="w-100 mt-1" disabled={busy}>
				{#if busy}
					<Spinner size="sm" class="me-2" />{$_('login.loading')}
				{:else}
					{$_('reset.save')}
				{/if}
			</Button>
		</Form>
	{/if}
</AuthCard>
