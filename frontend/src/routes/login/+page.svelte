<script lang="ts">
	import { auth } from '$lib/stores/auth.svelte';
	import { appConfig } from '$lib/stores/config.svelte';
	import { goto } from '$app/navigation';
	import { APIError } from '$lib/api/client';

	let username = $state('');
	let password = $state('');
	let error = $state<string | null>(null);

	async function handleSubmit(e: Event) {
		e.preventDefault();
		error = null;
		try {
			await auth.login(username, password);
			goto('/');
		} catch (err) {
			if (err instanceof APIError) {
				error = err.status === 401 ? 'Invalid credentials' : 'Login failed. Please try again.';
			} else {
				error = 'An unexpected error occurred.';
			}
		}
	}
</script>

<div class="page">
	<div class="card">
		<h1>Login</h1>
		<form onsubmit={handleSubmit}>
			<div class="field">
				<label for="username">Username</label>
				<input
					id="username"
					type="text"
					bind:value={username}
					required
					autocomplete="username"
					placeholder="your_username"
				/>
			</div>
			<div class="field">
				<label for="password">Password</label>
				<input
					id="password"
					type="password"
					bind:value={password}
					required
					autocomplete="current-password"
					placeholder="••••••••"
				/>
			</div>
			{#if error}
				<p class="error">{error}</p>
			{/if}
			<button type="submit" disabled={auth.loading}>
				{auth.loading ? 'Logging in…' : 'Login'}
			</button>
		</form>
		{#if appConfig.allowRegistration}
			<p class="hint">No account yet? <a href="/register">Register</a></p>
		{/if}
	</div>
</div>

<style>
	.page {
		display: flex;
		justify-content: center;
		align-items: center;
		min-height: calc(100vh - 57px);
		padding: 1rem;
		background: #f8fafc;
	}
	.card {
		background: #fff;
		border: 1px solid #e2e8f0;
		border-radius: 8px;
		padding: 2rem;
		width: 100%;
		max-width: 400px;
	}
	h1 {
		margin: 0 0 1.5rem;
		font-size: 1.5rem;
		color: #1e293b;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 0.25rem;
		margin-bottom: 1rem;
	}
	label {
		font-size: 0.875rem;
		font-weight: 500;
		color: #374151;
	}
	input {
		border: 1px solid #cbd5e1;
		border-radius: 4px;
		padding: 0.5rem 0.75rem;
		font-size: 1rem;
		outline: none;
		transition: border-color 0.15s;
	}
	input:focus {
		border-color: #6366f1;
		box-shadow: 0 0 0 2px #6366f133;
	}
	button {
		width: 100%;
		background: #6366f1;
		color: #fff;
		border: none;
		border-radius: 4px;
		padding: 0.625rem;
		font-size: 1rem;
		cursor: pointer;
		margin-top: 0.5rem;
		transition: background 0.15s;
	}
	button:hover:not(:disabled) {
		background: #4f46e5;
	}
	button:disabled {
		opacity: 0.6;
		cursor: not-allowed;
	}
	.error {
		color: #ef4444;
		font-size: 0.875rem;
		margin: 0.25rem 0 0.5rem;
	}
	.hint {
		text-align: center;
		font-size: 0.875rem;
		color: #64748b;
		margin-top: 1.25rem;
	}
	a {
		color: #6366f1;
		text-decoration: none;
	}
	a:hover {
		text-decoration: underline;
	}
</style>
