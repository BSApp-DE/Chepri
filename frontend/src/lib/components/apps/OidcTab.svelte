<script lang="ts">
	import { _ } from 'svelte-i18n';
	import {
		Alert,
		Badge,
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
	import { appsApi, appErrorDetail, type ManagedApp } from '#lib/api/apps';
	import {
		MAX_URIS,
		OPTIONAL_SCOPES,
		firstUriError,
		normalizeRequiredScopes,
		parseUriLines,
		validateUri
	} from '#lib/utils/appValidation';
	import CopyField from './CopyField.svelte';
	import SecretModal from './SecretModal.svelte';

	let { app, onsaved }: { app: ManagedApp; onsaved: (a: ManagedApp) => void } = $props();

	const allowLocal = import.meta.env.DEV;
	const discoveryUrl = `${typeof location === 'undefined' ? '' : location.origin}/.well-known/openid-configuration`;

	let redirectText = $state(app.redirect_uris.join('\n'));
	let logoutText = $state(app.post_logout_redirect_uris.join('\n'));
	let backchannel = $state(app.backchannel_logout_uri);
	let sidRequired = $state(app.backchannel_logout_session_required);
	let requireConsent = $state(app.require_consent);
	let requiredScopes = $state<string[]>([...app.required_scopes]);
	let busy = $state(false);
	let error = $state('');
	let saved = $state(false);

	function uriMessage(list: string[]): string | null {
		if (list.length > MAX_URIS) return $_('apps.oidc.err.too_many', { values: { max: MAX_URIS } });
		const bad = firstUriError(list, allowLocal);
		return bad ? $_(`apps.oidc.err.${bad.error}`, { values: { uri: bad.uri } }) : null;
	}

	async function save(e: Event) {
		e.preventDefault();
		const redirects = parseUriLines(redirectText);
		const logouts = parseUriLines(logoutText);
		const bc = backchannel.trim();
		const problem =
			uriMessage(redirects) ??
			uriMessage(logouts) ??
			(bc && validateUri(bc, allowLocal) ? $_('apps.oidc.err.backchannel') : null);
		saved = false;
		if (problem) {
			error = problem;
			return;
		}
		busy = true;
		error = '';
		try {
			const r = await appsApi.setRedirectUris(app.id, redirects);
			const l = await appsApi.setPostLogoutUris(app.id, logouts);
			const updated = await appsApi.update(app.id, {
				backchannel_logout_uri: bc,
				backchannel_logout_session_required: sidRequired,
				required_scopes: normalizeRequiredScopes(requiredScopes),
				// Owners may not switch consent off; only send it when it can be changed.
				...(app.can_manage_all || requireConsent ? { require_consent: requireConsent } : {})
			});
			redirectText = r.uris.join('\n');
			logoutText = l.uris.join('\n');
			onsaved(updated);
			saved = true;
		} catch (err) {
			error = appErrorDetail(err) ?? $_('apps.error_save');
		} finally {
			busy = false;
		}
	}

	// ── secret rotation ──
	let confirmOpen = $state(false);
	let rotating = $state(false);
	let rotateError = $state('');
	let newSecret = $state<string | null>(null);

	async function rotate() {
		rotating = true;
		rotateError = '';
		try {
			newSecret = (await appsApi.rotateSecret(app.id)).client_secret;
			confirmOpen = false;
		} catch (err) {
			rotateError = appErrorDetail(err) ?? $_('apps.oidc.rotate_error');
		} finally {
			rotating = false;
		}
	}
</script>

<FormGroup>
	<Label for="oidc-client-id">{$_('apps.oidc.client_id')}</Label>
	<CopyField id="oidc-client-id" value={app.id} label={$_('apps.oidc.client_id')} />
</FormGroup>
<FormGroup>
	<Label for="oidc-discovery">{$_('apps.oidc.discovery')}</Label>
	<CopyField id="oidc-discovery" value={discoveryUrl} label={$_('apps.oidc.discovery')} />
</FormGroup>
<FormGroup>
	<Label>{$_('apps.oidc.client_type')}</Label>
	<div>
		<Badge color={app.type === 'confidential' ? 'primary' : 'secondary'}>
			{$_(`apps.type.${app.type}`)}
		</Badge>
		<span class="text-muted small ms-2">{$_(`apps.type_hint.${app.type}`)}</span>
	</div>
</FormGroup>

{#if app.type === 'confidential'}
	<FormGroup class="mb-4">
		<Label>{$_('apps.oidc.secret')}</Label>
		<div class="d-flex align-items-center gap-3">
			<span class="font-monospace text-muted">••••••••••••</span>
			<Button
				color="outline-danger"
				size="sm"
				onclick={() => {
					rotateError = '';
					confirmOpen = true;
				}}
			>
				<i class="bi bi-arrow-repeat me-1"></i>{$_('apps.oidc.rotate')}
			</Button>
		</div>
		<div class="form-text">{$_('apps.oidc.secret_hint')}</div>
	</FormGroup>
{/if}

<form onsubmit={save}>
	{#if error}<Alert color="danger" class="py-2">{error}</Alert>{/if}
	{#if saved}<Alert color="success" class="py-2">{$_('apps.saved')}</Alert>{/if}
	<FormGroup>
		<Label for="oidc-redirects">{$_('apps.oidc.redirect_uris')}</Label>
		<Input
			id="oidc-redirects"
			type="textarea"
			rows={4}
			bind:value={redirectText}
			class="font-monospace"
			spellcheck={false}
			placeholder={$_('apps.oidc.uri_placeholder')}
		/>
		<div class="form-text">{$_('apps.oidc.redirect_hint', { values: { max: MAX_URIS } })}</div>
	</FormGroup>
	<FormGroup>
		<Label for="oidc-logout-uris">{$_('apps.oidc.post_logout_uris')}</Label>
		<Input
			id="oidc-logout-uris"
			type="textarea"
			rows={3}
			bind:value={logoutText}
			class="font-monospace"
			spellcheck={false}
			placeholder={$_('apps.oidc.uri_placeholder')}
		/>
	</FormGroup>
	<FormGroup>
		<Label for="oidc-backchannel">{$_('apps.oidc.backchannel')}</Label>
		<Input
			id="oidc-backchannel"
			type="url"
			bind:value={backchannel}
			placeholder={$_('apps.oidc.uri_placeholder')}
		/>
		<div class="form-text">{$_('apps.oidc.backchannel_hint')}</div>
	</FormGroup>
	<FormGroup>
		<Input
			type="switch"
			id="oidc-backchannel-sid"
			bind:checked={sidRequired}
			label={$_('apps.oidc.backchannel_sid')}
		/>
		<div class="form-text">{$_('apps.oidc.backchannel_sid_hint')}</div>
	</FormGroup>
	<FormGroup>
		<Input
			type="switch"
			id="oidc-consent"
			bind:checked={requireConsent}
			disabled={!app.can_manage_all}
			label={$_('apps.oidc.consent_required')}
		/>
		<div class="form-text">
			{$_('apps.oidc.consent_required_hint')}
			{#if !app.can_manage_all}{$_('apps.oidc.consent_admin_only')}{/if}
		</div>
	</FormGroup>
	<FormGroup tag="fieldset">
		<legend class="form-label fs-6">{$_('apps.oidc.required_scopes')}</legend>
		<Input
			type="checkbox"
			id="oidc-scope-openid"
			checked
			disabled
			label={$_('apps.oidc.scope.openid')}
		/>
		{#each OPTIONAL_SCOPES as scope (scope)}
			<Input
				type="checkbox"
				id={`oidc-scope-${scope}`}
				label={$_(`apps.oidc.scope.${scope}`)}
				checked={requiredScopes.includes(scope)}
				onchange={(e: Event) => {
					const on = (e.currentTarget as HTMLInputElement).checked;
					requiredScopes = on
						? [...requiredScopes, scope]
						: requiredScopes.filter((s) => s !== scope);
				}}
			/>
		{/each}
		<div class="form-text">{$_('apps.oidc.required_scopes_hint')}</div>
	</FormGroup>
	<Button type="submit" color="primary" disabled={busy}>
		{#if busy}<Spinner size="sm" class="me-1" />{/if}{$_('apps.save')}
	</Button>
</form>

<Modal isOpen={confirmOpen} toggle={() => (confirmOpen = false)}>
	<ModalHeader toggle={() => (confirmOpen = false)}>{$_('apps.oidc.rotate_title')}</ModalHeader>
	<ModalBody>
		{#if rotateError}<Alert color="danger" class="py-2">{rotateError}</Alert>{/if}
		<p class="mb-0">{$_('apps.oidc.rotate_confirm', { values: { name: app.display_name } })}</p>
	</ModalBody>
	<ModalFooter>
		<Button color="secondary" outline onclick={() => (confirmOpen = false)}>
			{$_('apps.cancel')}
		</Button>
		<Button color="danger" onclick={rotate} disabled={rotating}>
			{#if rotating}<Spinner size="sm" class="me-1" />{/if}{$_('apps.oidc.rotate')}
		</Button>
	</ModalFooter>
</Modal>

<SecretModal secret={newSecret} onclose={() => (newSecret = null)} />
