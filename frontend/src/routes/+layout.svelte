<script lang="ts">
	import 'bootstrap/dist/css/bootstrap.min.css';
	import 'bootstrap-icons/font/bootstrap-icons.css';
	import '#lib/styles/chepri.css';
	import { auth } from '#lib/stores/auth.svelte';
	import { appConfig } from '#lib/stores/config.svelte';
	import { theme } from '#lib/stores/theme.svelte';
	import AppLayout from '#lib/components/AppLayout.svelte';
	import { onMount } from 'svelte';

	let { children } = $props();

	onMount(() => {
		theme.init();
		auth.init();
		appConfig.load();
	});
</script>

<svelte:head>
	<title>BSApp - Chepri</title>
</svelte:head>

<AppLayout>
	{@render children()}
</AppLayout>
