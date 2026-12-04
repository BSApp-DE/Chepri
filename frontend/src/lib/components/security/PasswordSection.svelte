<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { allauth } from '#lib/api/allauth';
	import { reauth } from '#lib/stores/reauth.svelte';
	import { failureKey } from '#lib/utils/authResult';
	import { Alert, Button, Card, CardBody, Form, Spinner } from '@sveltestrap/sveltestrap';
	import FormField from '../FormField.svelte';

	interface Props {
		hasPassword: boolean;
		onchange: () => Promise<void> | void;
	}

	let { hasPassword, onchange }: Props = $props();

	let current = $state('');
	let next = $state('');
	let confirmValue = $state('');
	let busy = $state(false);
	let success = $state(false);
	let errorKeyValue = $state<string | null>(null);

	async function submit(e: Event) {
		e.preventDefault();
		success = false;
		errorKeyValue = null;
		if (next !== confirmValue) {
			errorKeyValue = 'register.error_mismatch';
			return;
		}
		busy = true;
		try {
			const r = await reauth.guarded(() =>
				allauth.changePassword(hasPassword ? current : undefined, next)
			);
			if (r.kind === 'cancelled') return;
			const key = failureKey(r);
			if (key) {
				errorKeyValue = key;
				return;
			}
			success = true;
			current = next = confirmValue = '';
			await onchange();
		} catch {
			errorKeyValue = 'profile.error_failed';
		} finally {
			busy = false;
		}
	}
</script>

<Card class="shadow-sm mb-4">
	<CardBody class="p-4">
		<h6 class="text-muted text-uppercase small fw-semibold mb-3">
			{hasPassword ? $_('profile.section_password') : $_('profile.section_set_password')}
		</h6>
		{#if !hasPassword}
			<p class="text-muted small">{$_('profile.set_password_hint')}</p>
		{/if}
		<Form onsubmit={submit}>
			{#if hasPassword}
				<FormField
					id="current-password"
					label={$_('profile.current_password')}
					type="password"
					bind:value={current}
					placeholder={$_('profile.password_placeholder')}
					required
					autocomplete="current-password"
					icon="lock"
				/>
			{/if}
			<FormField
				id="new-password"
				label={$_('profile.new_password')}
				type="password"
				bind:value={next}
				placeholder={$_('profile.password_placeholder')}
				required
				autocomplete="new-password"
				icon="lock"
			/>
			<FormField
				id="confirm-password"
				label={$_('profile.confirm_password')}
				type="password"
				bind:value={confirmValue}
				placeholder={$_('profile.password_placeholder')}
				required
				autocomplete="new-password"
				icon="lock-fill"
			/>
			{#if success}<Alert color="success" class="py-2">{$_('profile.password_changed')}</Alert>{/if}
			{#if errorKeyValue}<Alert color="danger" class="py-2">{$_(errorKeyValue)}</Alert>{/if}
			<Button type="submit" color="primary" disabled={busy}>
				{#if busy}<Spinner size="sm" class="me-2" />{$_('profile.saving')}{:else}{$_(
						'profile.save'
					)}{/if}
			</Button>
		</Form>
	</CardBody>
</Card>
