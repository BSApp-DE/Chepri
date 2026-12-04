<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { allauth } from '#lib/api/allauth';
	import { auth } from '#lib/stores/auth.svelte';
	import { Alert, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';

	const key = $derived(page.params.key ?? '');
	let failed = $state(false);

	onMount(async () => {
		try {
			const result = await auth.apply(await allauth.verifyEmail(key));
			if (result.kind === 'authenticated') goto('/', { replaceState: true });
			else if (result.kind === 'pending' || result.kind === 'unauthenticated')
				goto('/login', { replaceState: true });
			else if (result.kind === 'ok') goto('/login', { replaceState: true });
			else failed = true;
		} catch {
			failed = true;
		}
	});
</script>

<AuthCard title={$_('verify_email.title')}>
	{#if failed}
		<Alert color="danger" class="py-2 mb-3">{$_('verify_email.invalid')}</Alert>
		<a href="/login" class="text-decoration-none">{$_('mfa.back')}</a>
	{:else}
		<div class="text-center text-muted">
			<Spinner size="sm" class="me-2" />{$_('verify_email.checking')}
		</div>
	{/if}
</AuthCard>
