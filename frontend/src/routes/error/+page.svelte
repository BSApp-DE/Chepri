<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { page } from '$app/state';
	import { Alert } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';

	// Whitelist: only known codes select a (translated) message; query values are never rendered.
	const KNOWN = ['access_denied', 'invalid_client', 'invalid_redirect_uri', 'invalid_request'];
	const code = $derived.by(() => {
		const raw = page.url.searchParams.get('error') ?? '';
		return KNOWN.includes(raw) ? raw : 'unknown';
	});
</script>

<AuthCard title={$_('oidc.error_title')}>
	<Alert color="danger" class="py-2 mb-3">{$_(`oidc.error.${code}`)}</Alert>
	<a href="/" class="text-decoration-none">{$_('oidc.back_home')}</a>
</AuthCard>
