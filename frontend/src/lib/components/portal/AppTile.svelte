<script lang="ts">
	import { Card, CardBody, Icon } from '@sveltestrap/sveltestrap';
	import type { PortalApp } from '#lib/api/portal';

	let { app }: { app: PortalApp } = $props();
</script>

<a
	href={app.launch_url}
	rel="noopener noreferrer"
	class="text-decoration-none text-reset d-block h-100"
>
	<Card class="h-100 shadow-sm app-tile">
		<CardBody class="d-flex align-items-start gap-3">
			{#if app.logo_url}
				<img src={app.logo_url} alt="" width="48" height="48" class="rounded flex-shrink-0" />
			{:else}
				<span
					class="logo-fallback d-inline-flex align-items-center justify-content-center rounded bg-body-secondary flex-shrink-0 text-body-secondary"
					style="width: 48px; height: 48px"
				>
					<Icon name="app-indicator" />
				</span>
			{/if}
			<div class="min-w-0">
				<h2 class="h6 mb-1 text-break">{app.display_name}</h2>
				{#if app.description}
					<p class="small text-body-secondary mb-0 text-break">{app.description}</p>
				{/if}
			</div>
		</CardBody>
	</Card>
</a>

<style>
	.logo-fallback {
		width: 48px;
		height: 48px;
	}
	:global(.app-tile) {
		transition:
			transform 0.1s ease,
			box-shadow 0.1s ease;
	}
	a:hover :global(.app-tile),
	a:focus-visible :global(.app-tile) {
		transform: translateY(-2px);
		box-shadow: var(--bs-box-shadow) !important;
	}
</style>
