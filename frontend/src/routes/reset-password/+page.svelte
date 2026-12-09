<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { allauth } from '#lib/api/allauth';
	import { failureKey } from '#lib/utils/authResult';
	import { Alert, Button, Form, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';
	import FormField from '#lib/components/FormField.svelte';

	let email = $state('');
	let busy = $state(false);
	let sent = $state(false);
	let errorKey = $state<string | null>(null);

	async function handleSubmit(e: Event) {
		e.preventDefault();
		errorKey = null;
		busy = true;
		try {
			const result = await allauth.requestPasswordReset(email.trim());
			// Generic outcome: never reveal whether the address belongs to an account.
			if (
				result.kind === 'invalid' &&
				result.errors.some((x) => x.code === 'rate_limit_exceeded')
			) {
				errorKey = failureKey(result);
			} else if (result.kind === 'error') {
				errorKey = 'auth_error.unexpected';
			} else {
				sent = true;
			}
		} catch {
			errorKey = 'auth_error.unexpected';
		} finally {
			busy = false;
		}
	}
</script>

<AuthCard title={$_('reset.title')}>
	{#if sent}
		<Alert color="success" class="py-2">{$_('reset.sent')}</Alert>
	{:else}
		<p class="text-muted small mb-3">{$_('reset.hint')}</p>
		<Form onsubmit={handleSubmit}>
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
			{#if errorKey}
				<Alert color="danger" class="py-2 mb-3">{$_(errorKey)}</Alert>
			{/if}
			<Button type="submit" color="primary" class="w-100 mt-1" disabled={busy}>
				{#if busy}
					<Spinner size="sm" class="me-2" />{$_('login.loading')}
				{:else}
					{$_('reset.submit')}
				{/if}
			</Button>
		</Form>
	{/if}
	<p class="text-center small mt-3 mb-0">
		<a href="/login" class="text-decoration-none">{$_('reset.back_to_login')}</a>
	</p>
</AuthCard>
