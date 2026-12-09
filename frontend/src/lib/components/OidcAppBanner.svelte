<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { page } from '$app/state';
	import { oidcApi, type ClientInfo } from '#lib/api/oidc';
	import { oidcClientFromNext } from '#lib/utils/next';
	import { safeNext } from '#lib/utils/redirect';

	// Shows which app the user is signing in to (only for a registered client + redirect URI).
	const client = $derived(oidcClientFromNext(safeNext(page.url.searchParams.get('next'), '')));
	let info = $state<ClientInfo | null>(null);

	$effect(() => {
		const c = client;
		info = null;
		if (!c) return;
		let cancelled = false;
		oidcApi
			.clientInfo(c.clientId, c.redirectUri)
			.then((i) => {
				if (!cancelled) info = i;
			})
			.catch(() => {
				// unknown client / unregistered redirect → no branding (authorize shows the error)
			});
		return () => (cancelled = true);
	});
</script>

{#if info}
	<div class="text-center mb-4">
		{#if info.logo_url}
			<img
				src={info.logo_url}
				alt={$_('oidc.app_logo_alt', { values: { name: info.display_name } })}
				width="72"
				height="72"
				class="rounded-4 border bg-body-tertiary object-fit-contain"
			/>
		{:else}
			<span
				class="d-inline-flex align-items-center justify-content-center rounded-4 bg-primary text-white fs-2 fw-semibold app-initial"
				aria-hidden="true"
			>
				{info.display_name.charAt(0).toUpperCase()}
			</span>
		{/if}
		<p class="fw-semibold mt-2 mb-0">
			{$_('oidc.sign_in_to', { values: { name: info.display_name } })}
		</p>
	</div>
{/if}

<style>
	/* external stylesheet (CSP forbids inline style attributes) */
	.app-initial {
		width: 72px;
		height: 72px;
	}
</style>
