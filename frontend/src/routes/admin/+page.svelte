<script lang="ts">
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { can } from '#lib/utils/adminAccess';

	$effect(() => {
		if (!auth.initialized) return;
		if (can('users.view_user')) goto('/admin/users', { replaceState: true });
		else if (can('auth.view_group')) goto('/admin/groups', { replaceState: true });
		else goto('/', { replaceState: true });
	});
</script>
