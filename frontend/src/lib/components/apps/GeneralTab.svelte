<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Alert, Button, FormGroup, Input, Label, Spinner } from '@sveltestrap/sveltestrap';
	import { appsApi, appErrorDetail, type ManagedApp } from '#lib/api/apps';

	let { app, onsaved }: { app: ManagedApp; onsaved: (a: ManagedApp) => void } = $props();

	let name = $state(app.display_name);
	let description = $state(app.description);
	let launchUrl = $state(app.launch_url);
	let showInPortal = $state(app.show_in_portal);
	let graceHours = $state(app.offline_grace_hours);
	let busy = $state(false);
	let error = $state('');
	let saved = $state(false);

	let logoBusy = $state(false);
	let logoError = $state('');

	async function save(e: Event) {
		e.preventDefault();
		busy = true;
		error = '';
		saved = false;
		try {
			const updated = await appsApi.update(app.id, {
				display_name: name.trim(),
				description: description.trim(),
				launch_url: launchUrl.trim(),
				show_in_portal: showInPortal,
				offline_grace_hours: Number(graceHours)
			});
			onsaved(updated);
			saved = true;
		} catch (err) {
			error = appErrorDetail(err) ?? $_('apps.error_save');
		} finally {
			busy = false;
		}
	}

	async function upload(e: Event) {
		const input = e.currentTarget as HTMLInputElement;
		const file = input.files?.[0];
		input.value = '';
		if (!file) return;
		logoBusy = true;
		logoError = '';
		try {
			const r = await appsApi.uploadLogo(app.id, file);
			// cache-bust: the logo URL stays the same after a replacement
			onsaved({ ...app, logo_url: r.logo_url ? `${r.logo_url}?v=${Date.now()}` : null });
		} catch (err) {
			logoError = appErrorDetail(err) ?? $_('apps.general.logo_error');
		} finally {
			logoBusy = false;
		}
	}

	async function removeLogo() {
		logoBusy = true;
		logoError = '';
		try {
			await appsApi.deleteLogo(app.id);
			onsaved({ ...app, logo_url: null });
		} catch (err) {
			logoError = appErrorDetail(err) ?? $_('apps.general.logo_error');
		} finally {
			logoBusy = false;
		}
	}
</script>

<div class="mb-4">
	<Label>{$_('apps.general.logo')}</Label>
	<div class="d-flex align-items-center gap-3">
		{#if app.logo_url}
			<img
				src={app.logo_url}
				alt={$_('apps.logo_alt', { values: { name: app.display_name } })}
				width="64"
				height="64"
				class="rounded border object-fit-contain"
			/>
		{:else}
			<div class="rounded border d-flex align-items-center justify-content-center text-muted p-3">
				<i class="bi bi-app fs-3"></i>
			</div>
		{/if}
		<div>
			<Input
				type="file"
				accept="image/png,image/jpeg,image/webp"
				onchange={upload}
				disabled={logoBusy}
				aria-label={$_('apps.general.logo_upload')}
			/>
			<div class="form-text">{$_('apps.general.logo_hint')}</div>
			{#if app.logo_url}
				<Button color="link" size="sm" class="p-0" onclick={removeLogo} disabled={logoBusy}>
					{$_('apps.general.logo_remove')}
				</Button>
			{/if}
		</div>
	</div>
	{#if logoError}<Alert color="danger" class="py-2 mt-2">{logoError}</Alert>{/if}
</div>

<form onsubmit={save}>
	{#if error}<Alert color="danger" class="py-2">{error}</Alert>{/if}
	{#if saved}<Alert color="success" class="py-2">{$_('apps.saved')}</Alert>{/if}
	<FormGroup>
		<Label for="app-name">{$_('apps.general.name')}</Label>
		<Input id="app-name" bind:value={name} required maxlength={100} />
	</FormGroup>
	<FormGroup>
		<Label for="app-desc">{$_('apps.general.description')}</Label>
		<Input id="app-desc" type="textarea" rows={3} bind:value={description} maxlength={500} />
	</FormGroup>
	<FormGroup>
		<Label for="app-launch">{$_('apps.general.launch_url')}</Label>
		<Input
			id="app-launch"
			type="url"
			bind:value={launchUrl}
			placeholder={$_('apps.general.launch_url_placeholder')}
		/>
	</FormGroup>
	<FormGroup>
		<Input
			id="app-portal"
			type="switch"
			label={$_('apps.general.show_in_portal')}
			bind:checked={showInPortal}
		/>
	</FormGroup>
	<FormGroup>
		<Label for="app-grace">{$_('apps.general.grace_hours')}</Label>
		<Input id="app-grace" type="number" min={0} max={8760} bind:value={graceHours} />
		<div class="form-text">{$_('apps.general.grace_hint')}</div>
	</FormGroup>
	<Button type="submit" color="primary" disabled={busy}>
		{#if busy}<Spinner size="sm" class="me-1" />{/if}{$_('apps.save')}
	</Button>
</form>
