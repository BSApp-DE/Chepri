<script lang="ts">
	import { auth } from '$lib/stores/auth.svelte';
	import { appConfig } from '$lib/stores/config.svelte';
	import { goto } from '$app/navigation';
	import { APIError } from '$lib/api/client';

	let username = $state('');
	let email = $state('');
	let password = $state('');
	let passwordConfirm = $state('');
	let error = $state<string | null>(null);
	let success = $state(false);

	$effect(() => {
		if (appConfig.loaded && !appConfig.allowRegistration) {
			goto('/login');
		}
	});

	async function handleSubmit(e: Event) {
		e.preventDefault();
		error = null;

		if (password !== passwordConfirm) {
			error = 'Passwords do not match.';
			return;
		}

		try {
			await auth.register(username, email, password, passwordConfirm);
			success = true;
			setTimeout(() => goto('/login'), 2000);
		} catch (err) {
			if (err instanceof APIError) {
				const msg = (err.data as { detail?: string })?.detail;
				error = msg ?? 'Registration failed. Please try again.';
			} else {
				error = 'An unexpected error occurred.';
			}
		}
	}
</script>

<div class="page">
	<div class="card">
		<h1>Register</h1>
		{#if success}
			<p class="success">Account created! Redirecting to login…</p>
		{:else}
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
					<label for="email">Email</label>
					<input
						id="email"
						type="email"
						bind:value={email}
						required
						autocomplete="email"
						placeholder="you@example.com"
					/>
				</div>
				<div class="field">
					<label for="password">Password</label>
					<input
						id="password"
						type="password"
						bind:value={password}
						required
						autocomplete="new-password"
						placeholder="••••••••"
					/>
				</div>
				<div class="field">
					<label for="password-confirm">Confirm Password</label>
					<input
						id="password-confirm"
						type="password"
						bind:value={passwordConfirm}
						required
						autocomplete="new-password"
						placeholder="••••••••"
					/>
				</div>
				{#if error}
					<p class="error">{error}</p>
				{/if}
				<button type="submit" disabled={auth.loading}>
					{auth.loading ? 'Creating account…' : 'Register'}
				</button>
			</form>
			<p class="hint">Already have an account? <a href="/login">Login</a></p>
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
	.success {
		color: #16a34a;
		text-align: center;
		padding: 1rem 0;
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
