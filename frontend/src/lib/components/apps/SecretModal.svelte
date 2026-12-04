<script lang="ts">
	import { _ } from 'svelte-i18n';
	import {
		Alert,
		Button,
		Modal,
		ModalBody,
		ModalFooter,
		ModalHeader
	} from '@sveltestrap/sveltestrap';
	import CopyField from './CopyField.svelte';

	let { secret, onclose }: { secret: string | null; onclose: () => void } = $props();
</script>

<Modal isOpen={secret !== null} toggle={onclose} backdrop="static" keyboard={false}>
	<ModalHeader>{$_('apps.secret.title')}</ModalHeader>
	<ModalBody>
		<Alert color="warning">{$_('apps.secret.warning')}</Alert>
		{#if secret}
			<CopyField id="client-secret-once" value={secret} label={$_('apps.secret.label')} />
		{/if}
	</ModalBody>
	<ModalFooter>
		<Button color="primary" onclick={onclose}>{$_('apps.secret.done')}</Button>
	</ModalFooter>
</Modal>
