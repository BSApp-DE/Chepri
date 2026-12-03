<script lang="ts">
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';

	// Legacy URL: the signup wizard lives at /signup.
	onMount(() => goto('/signup', { replaceState: true }));
</script>
