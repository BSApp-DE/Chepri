<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount } from 'svelte';

	// Legacy URL: the signup wizard lives at /signup (query, e.g. `next`, is kept).
	onMount(() => goto(`/signup${page.url.search}`, { replaceState: true }));
</script>
