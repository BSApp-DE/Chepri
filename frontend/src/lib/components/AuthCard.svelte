<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Card, CardBody } from '@sveltestrap/sveltestrap';
	import AuthLayout from './AuthLayout.svelte';
	import OidcAppBanner from './OidcAppBanner.svelte';

	let { title, children }: { title: string; children: Snippet } = $props();
</script>

<AuthLayout>
	<Card class="shadow-sm">
		<CardBody class="p-4">
			<OidcAppBanner />
			<h4 class="mb-4">{title}</h4>
			{@render children()}
		</CardBody>
	</Card>
</AuthLayout>
