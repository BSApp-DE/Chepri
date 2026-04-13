<script lang="ts">
	import { auth } from '$lib/stores/auth.svelte';
</script>

<div class="page">
	{#if auth.isAuthenticated}
		<h1>Welcome, {auth.user?.username}!</h1>
		<p>You are logged in.</p>
	{:else}
		<h1>Welcome to WebApp</h1>
		<p>Please <a href="/login">login</a> to continue.</p>
	{/if}
</div>

<style>
	.page {
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		min-height: calc(100vh - 57px);
		text-align: center;
		background: #f8fafc;
	}
	h1 {
		font-size: 2rem;
		color: #1e293b;
		margin: 0 0 0.5rem;
	}
	p {
		color: #64748b;
		font-size: 1.125rem;
	}
	a {
		color: #6366f1;
		text-decoration: none;
	}
	a:hover {
		text-decoration: underline;
	}
</style>
