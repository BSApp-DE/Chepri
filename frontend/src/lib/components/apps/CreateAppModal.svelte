<script lang="ts">
	import { _ } from 'svelte-i18n';
	import {
		Alert,
		Button,
		FormGroup,
		Input,
		Label,
		Modal,
		ModalBody,
		ModalFooter,
		ModalHeader,
		Spinner
	} from '@sveltestrap/sveltestrap';
	import { appsApi, appErrorDetail } from '#lib/api/apps';
	import { firstUriError, parseUriLines } from '#lib/utils/appValidation';

	let {
		isOpen,
		onclose,
		oncreated
	}: {
		isOpen: boolean;
		onclose: () => void;
		oncreated: (id: string, secret: string | null) => void;
	} = $props();

	let name = $state('');
	let type = $state<'confidential' | 'public'>('confidential');
	let redirects = $state('');
	let busy = $state(false);
	let error = $state('');

	$effect(() => {
		if (isOpen) {
			name = '';
			type = 'confidential';
			redirects = '';
			error = '';
		}
	});

	async function submit(e: Event) {
		e.preventDefault();
		const uris = parseUriLines(redirects);
		const bad = firstUriError(uris, import.meta.env.DEV);
		if (bad) {
			error = $_(`apps.oidc.err.${bad.error}`, { values: { uri: bad.uri } });
			return;
		}
		busy = true;
		error = '';
		try {
			const app = await appsApi.create({ display_name: name.trim(), type, redirect_uris: uris });
			oncreated(app.id, app.client_secret);
		} catch (err) {
			error = appErrorDetail(err) ?? $_('apps.error_save');
		} finally {
			busy = false;
		}
	}
</script>

<Modal {isOpen} toggle={onclose}>
	<form onsubmit={submit}>
		<ModalHeader toggle={onclose}>{$_('apps.new')}</ModalHeader>
		<ModalBody>
			{#if error}<Alert color="danger" class="py-2">{error}</Alert>{/if}
			<FormGroup>
				<Label for="new-app-name">{$_('apps.general.name')}</Label>
				<Input id="new-app-name" bind:value={name} required maxlength={100} />
			</FormGroup>
			<FormGroup>
				<Label for="new-app-type">{$_('apps.oidc.client_type')}</Label>
				<Input id="new-app-type" type="select" bind:value={type}>
					<option value="confidential">{$_('apps.type.confidential')}</option>
					<option value="public">{$_('apps.type.public')}</option>
				</Input>
				<div class="form-text">{$_(`apps.type_hint.${type}`)}</div>
			</FormGroup>
			<FormGroup>
				<Label for="new-app-redirects">{$_('apps.oidc.redirect_uris')}</Label>
				<Input
					id="new-app-redirects"
					type="textarea"
					rows={3}
					bind:value={redirects}
					class="font-monospace"
					spellcheck={false}
					placeholder={$_('apps.oidc.uri_placeholder')}
				/>
				<div class="form-text">{$_('apps.oidc.redirect_hint_create')}</div>
			</FormGroup>
		</ModalBody>
		<ModalFooter>
			<Button type="button" color="secondary" outline onclick={onclose}>{$_('apps.cancel')}</Button>
			<Button type="submit" color="primary" disabled={busy}>
				{#if busy}<Spinner size="sm" class="me-1" />{/if}{$_('apps.create')}
			</Button>
		</ModalFooter>
	</form>
</Modal>
