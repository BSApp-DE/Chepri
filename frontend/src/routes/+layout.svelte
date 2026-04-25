<script lang="ts">
	import favicon from '$lib/assets/favicon.svg';
	import { auth } from '$lib/stores/auth.svelte';
	import { appConfig } from '$lib/stores/config.svelte';
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';

	let { children } = $props();

	onMount(() => {
		auth.init();
		appConfig.load();
	});

	function logout() {
		auth.logout();
		goto('/login');
	}
</script>

<svelte:head>
	<link rel="icon" href={favicon} />
</svelte:head>

<nav>
	<a href="/" class="brand">WebApp</a>
	<div class="nav-links">
		{#if auth.isAuthenticated}
			<span class="user">{auth.user?.username ?? '…'}</span>
			<button onclick={logout}>Logout</button>
		{:else}
			<a href="/login">Login</a>
			{#if appConfig.allowRegistration}
				<a href="/register" class="btn-primary">Register</a>
			{/if}
		{/if}
	</div>
</nav>

<main>
	{@render children()}
</main>

<style>
	nav {
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 0.75rem 1.5rem;
		border-bottom: 1px solid #e2e8f0;
		background: #fff;
	}
	.brand {
		font-weight: 700;
		font-size: 1.125rem;
		text-decoration: none;
		color: #1e293b;
	}
	.nav-links {
		display: flex;
		align-items: center;
		gap: 1rem;
	}
	.nav-links a {
		color: #475569;
		text-decoration: none;
		font-size: 0.875rem;
	}
	.nav-links a:hover {
		color: #1e293b;
	}
	.btn-primary {
		background: #6366f1;
		color: #fff !important;
		padding: 0.375rem 0.875rem;
		border-radius: 4px;
	}
	.btn-primary:hover {
		background: #4f46e5;
	}
	.user {
		font-size: 0.875rem;
		color: #475569;
	}
	button {
		background: none;
		border: 1px solid #e2e8f0;
		color: #475569;
		padding: 0.375rem 0.875rem;
		border-radius: 4px;
		cursor: pointer;
		font-size: 0.875rem;
	}
	button:hover {
		background: #f8fafc;
	}
	main {
		min-height: calc(100vh - 57px);
	}
</style>
