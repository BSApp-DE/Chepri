<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Alert, Button, Icon, Input } from '@sveltestrap/sveltestrap';

	interface Props {
		codes: string[];
		/** Called once the user confirmed having stored the codes. */
		oncontinue: () => void;
	}

	let { codes, oncontinue }: Props = $props();

	let confirmed = $state(false);
	let copied = $state(false);

	const text = $derived(codes.join('\n'));

	async function copy() {
		try {
			await navigator.clipboard.writeText(text);
			copied = true;
		} catch {
			copied = false;
		}
	}

	function download() {
		const url = URL.createObjectURL(new Blob([text + '\n'], { type: 'text/plain' }));
		const a = document.createElement('a');
		a.href = url;
		a.download = 'chepri-recovery-codes.txt';
		a.click();
		URL.revokeObjectURL(url);
	}
</script>

<p class="text-muted small">{$_('signup.recovery_hint')}</p>
<Alert color="warning" class="py-2 small">{$_('signup.recovery_once')}</Alert>
<ul class="list-unstyled font-monospace text-center border rounded p-3 mb-3 bg-body-tertiary">
	{#each codes as code (code)}
		<li>{code}</li>
	{/each}
</ul>
<div class="d-flex gap-2 mb-3">
	<Button type="button" outline class="flex-fill" onclick={copy}>
		<Icon name={copied ? 'check2' : 'clipboard'} class="me-1" />
		{copied ? $_('signup.copied') : $_('signup.copy')}
	</Button>
	<Button type="button" outline class="flex-fill" onclick={download}>
		<Icon name="download" class="me-1" />{$_('signup.download')}
	</Button>
</div>
<Input
	type="checkbox"
	id="recovery-confirm"
	label={$_('signup.recovery_confirm')}
	bind:checked={confirmed}
	class="mb-3"
/>
<Button type="button" color="primary" class="w-100" disabled={!confirmed} onclick={oncontinue}>
	{$_('signup.continue')}
</Button>
