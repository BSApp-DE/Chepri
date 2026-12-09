<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Button, Input, InputGroup } from '@sveltestrap/sveltestrap';

	let { id, value, label }: { id: string; value: string; label: string } = $props();
	let copied = $state(false);

	async function copy() {
		try {
			await navigator.clipboard.writeText(value);
			copied = true;
			setTimeout(() => (copied = false), 2000);
		} catch {
			// clipboard unavailable: the field stays selectable
		}
	}
</script>

<InputGroup>
	<Input {id} readonly {value} aria-label={label} class="font-monospace" />
	<Button
		color="outline-secondary"
		onclick={copy}
		aria-label={$_('apps.copy_aria', { values: { label } })}
	>
		<i class={copied ? 'bi bi-check2' : 'bi bi-clipboard'}></i>
		<span class="ms-1">{copied ? $_('apps.copied') : $_('apps.copy')}</span>
	</Button>
</InputGroup>
