<script lang="ts">
	import type { Snippet } from 'svelte';
	import { _ } from 'svelte-i18n';
	import logo from '#lib/assets/chepri-logo.svg';
	import { Container } from '@sveltestrap/sveltestrap';

	let { children }: { children: Snippet } = $props();
</script>

<div class="auth-layout d-flex align-items-center bg-body-tertiary py-4">
	<Container class="auth-container">
		<div class="text-center mb-4">
			<img src={logo} alt={$_('brand.logo_alt')} width="96" height="96" class="chepri-logo" />
		</div>
		{@render children()}
	</Container>
</div>

<style>
	.auth-layout {
		min-height: calc(100vh - 56px);
	}
	:global(.auth-container) {
		max-width: 420px;
	}
</style>
