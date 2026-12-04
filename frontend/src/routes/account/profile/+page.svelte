<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { reauth } from '#lib/stores/reauth.svelte';
	import { allauth } from '#lib/api/allauth';
	import { profileApi } from '#lib/api/profile';
	import { APIError } from '#lib/api/client';
	import { setLocale } from '#lib/i18n';
	import { failureKey } from '#lib/utils/authResult';
	import {
		Container,
		Row,
		Col,
		Card,
		CardBody,
		Form,
		Alert,
		Button,
		Spinner,
		Badge,
		Icon
	} from '@sveltestrap/sveltestrap';
	import FormField from '#lib/components/FormField.svelte';
	import ReauthModal from '#lib/components/ReauthModal.svelte';

	const MAX_AVATAR_BYTES = 2 * 1024 * 1024;
	const AVATAR_TYPES = ['image/jpeg', 'image/png', 'image/webp'];

	let firstName = $state('');
	let lastName = $state('');
	let displayName = $state('');
	let locale = $state<'de' | 'en'>('de');
	let infoSaving = $state(false);
	let infoSuccess = $state(false);
	let infoError = $state<string | null>(null);

	let email = $state('');
	let emailSaving = $state(false);
	let emailSuccess = $state(false);
	let emailErrorKey = $state<string | null>(null);

	let avatarFile = $state<File | null>(null);
	let avatarPreview = $state<string | null>(null);
	let avatarBusy = $state(false);
	let avatarError = $state<string | null>(null);
	let avatarHintWarning = $state(false);
	let fileInput: HTMLInputElement | undefined = $state();

	$effect(() => {
		if (auth.initialized && !auth.isAuthenticated) goto('/login');
	});

	let loadedFor: string | null = null;
	$effect(() => {
		const u = auth.user;
		if (u && loadedFor !== u.sub) {
			loadedFor = u.sub;
			firstName = u.first_name;
			lastName = u.last_name;
			displayName = u.display_name;
			locale = u.locale === 'en' ? 'en' : 'de';
		}
	});

	function apiMessage(e: unknown): string {
		if (e instanceof APIError) {
			const d = e.data as { detail?: unknown } | undefined;
			if (typeof d?.detail === 'string') return d.detail;
		}
		return $_('profile.error_failed');
	}

	async function saveInfo(e: Event) {
		e.preventDefault();
		infoSaving = true;
		infoSuccess = false;
		infoError = null;
		try {
			await profileApi.update({
				first_name: firstName,
				last_name: lastName,
				display_name: displayName,
				locale
			});
			await auth.refreshUser();
			setLocale(locale);
			infoSuccess = true;
		} catch (err) {
			infoError = apiMessage(err);
		} finally {
			infoSaving = false;
		}
	}

	async function saveEmail(e: Event) {
		e.preventDefault();
		emailSaving = true;
		emailSuccess = false;
		emailErrorKey = null;
		try {
			const r = await reauth.guarded(() => allauth.addEmail(email));
			if (r.kind === 'cancelled') return;
			const key = failureKey(r);
			if (key) emailErrorKey = key;
			else emailSuccess = true;
		} catch {
			emailErrorKey = 'profile.error_failed';
		} finally {
			emailSaving = false;
		}
	}

	function onFileChange() {
		const file = fileInput?.files?.[0] ?? null;
		avatarError = null;
		if (avatarPreview) URL.revokeObjectURL(avatarPreview);
		avatarFile = file;
		avatarPreview = file ? URL.createObjectURL(file) : null;
		// Only a hint: the server stays authoritative and its error is shown on upload.
		avatarHintWarning =
			!!file && (file.size > MAX_AVATAR_BYTES || !AVATAR_TYPES.includes(file.type));
	}

	function resetFile() {
		if (avatarPreview) URL.revokeObjectURL(avatarPreview);
		avatarFile = null;
		avatarPreview = null;
		avatarHintWarning = false;
		if (fileInput) fileInput.value = '';
	}

	async function uploadAvatar() {
		if (!avatarFile) return;
		avatarBusy = true;
		avatarError = null;
		try {
			await profileApi.uploadAvatar(avatarFile);
			await auth.refreshUser();
			resetFile();
		} catch (err) {
			avatarError = apiMessage(err);
		} finally {
			avatarBusy = false;
		}
	}

	async function deleteAvatar() {
		if (!confirm($_('profile.avatar_confirm_delete'))) return;
		avatarBusy = true;
		avatarError = null;
		try {
			await profileApi.deleteAvatar();
			await auth.refreshUser();
		} catch (err) {
			avatarError = apiMessage(err);
		} finally {
			avatarBusy = false;
		}
	}

	const shownAvatar = $derived(avatarPreview ?? auth.user?.avatar_url ?? null);
</script>

<Container class="py-4">
	<div class="d-flex justify-content-between align-items-center mb-4 flex-wrap gap-2">
		<h4 class="mb-0">{$_('profile.title')}</h4>
		<Button color="primary" outline href="/account/security">
			<Icon name="shield-lock" class="me-1" />{$_('profile.go_security')}
		</Button>
	</div>
	<Row>
		<Col lg={4} class="mb-4">
			<Card class="h-100 shadow-sm">
				<CardBody class="p-4">
					<h6 class="text-muted text-uppercase small fw-semibold mb-3">
						{$_('profile.section_avatar')}
					</h6>
					<div class="text-center mb-3">
						{#if shownAvatar}
							<img
								src={shownAvatar}
								alt={$_('profile.avatar_alt')}
								width="128"
								height="128"
								class="rounded-circle border"
							/>
						{:else}
							<Icon name="person-circle" class="text-secondary" style="font-size: 8rem" />
						{/if}
					</div>
					<label for="avatar-file" class="form-label small">{$_('profile.avatar_choose')}</label>
					<input
						id="avatar-file"
						type="file"
						class="form-control mb-2"
						accept="image/jpeg,image/png,image/webp"
						bind:this={fileInput}
						onchange={onFileChange}
					/>
					<p class="text-muted small">{$_('profile.avatar_hint')}</p>
					{#if avatarHintWarning}
						<Alert color="warning" class="py-2 small">{$_('profile.avatar_warning')}</Alert>
					{/if}
					{#if avatarError}
						<Alert color="danger" class="py-2 small">{avatarError}</Alert>
					{/if}
					<div class="d-flex gap-2 flex-wrap">
						<Button color="primary" disabled={!avatarFile || avatarBusy} onclick={uploadAvatar}>
							{#if avatarBusy}<Spinner size="sm" class="me-2" />{/if}{$_('profile.avatar_upload')}
						</Button>
						{#if avatarFile}
							<Button color="secondary" outline onclick={resetFile}>{$_('admin.cancel')}</Button>
						{:else if auth.user?.avatar_url}
							<Button color="danger" outline disabled={avatarBusy} onclick={deleteAvatar}>
								{$_('profile.avatar_delete')}
							</Button>
						{/if}
					</div>
				</CardBody>
			</Card>
		</Col>

		<Col lg={8} class="mb-4">
			<Card class="shadow-sm mb-4">
				<CardBody class="p-4">
					<h6 class="text-muted text-uppercase small fw-semibold mb-3">
						{$_('profile.section_info')}
					</h6>
					<Form onsubmit={saveInfo}>
						<Row>
							<Col md={6}>
								<FormField
									id="first-name"
									label={$_('profile.first_name')}
									bind:value={firstName}
									autocomplete="given-name"
									icon="person"
								/>
							</Col>
							<Col md={6}>
								<FormField
									id="last-name"
									label={$_('profile.last_name')}
									bind:value={lastName}
									autocomplete="family-name"
									icon="person"
								/>
							</Col>
						</Row>
						<FormField
							id="display-name"
							label={$_('profile.display_name')}
							bind:value={displayName}
							autocomplete="nickname"
							icon="person-badge"
						/>
						<div class="mb-3">
							<label for="locale" class="form-label">{$_('profile.language')}</label>
							<select id="locale" class="form-select" bind:value={locale}>
								<option value="de">{$_('profile.language_de')}</option>
								<option value="en">{$_('profile.language_en')}</option>
							</select>
						</div>
						<div class="mb-3">
							<p class="small fw-medium text-secondary mb-1">{$_('profile.groups')}</p>
							<div class="d-flex flex-wrap gap-1">
								{#if auth.user?.groups.length}
									{#each auth.user.groups as group (group)}
										<Badge color="secondary">{group}</Badge>
									{/each}
								{:else}
									<span class="text-muted small">{$_('profile.no_groups')}</span>
								{/if}
							</div>
						</div>
						{#if infoSuccess}
							<Alert color="success" class="py-2">{$_('profile.info_saved')}</Alert>
						{/if}
						{#if infoError}
							<Alert color="danger" class="py-2">{infoError}</Alert>
						{/if}
						<Button type="submit" color="primary" disabled={infoSaving}>
							{#if infoSaving}
								<Spinner size="sm" class="me-2" />{$_('profile.saving')}
							{:else}
								{$_('profile.save')}
							{/if}
						</Button>
					</Form>
				</CardBody>
			</Card>

			<Card class="shadow-sm">
				<CardBody class="p-4">
					<h6 class="text-muted text-uppercase small fw-semibold mb-3">
						{$_('profile.section_email')}
					</h6>
					<p class="small fw-medium text-secondary mb-1">{$_('profile.email_current')}</p>
					<p class="fw-semibold">{auth.user?.email}</p>
					<Form onsubmit={saveEmail}>
						<FormField
							id="email"
							label={$_('profile.email_new')}
							type="email"
							bind:value={email}
							placeholder={$_('profile.email_placeholder')}
							required
							autocomplete="email"
							icon="envelope"
						/>
						<p class="text-muted small">{$_('profile.email_hint')}</p>
						{#if emailSuccess}
							<Alert color="success" class="py-2">{$_('profile.email_added')}</Alert>
						{/if}
						{#if emailErrorKey}
							<Alert color="danger" class="py-2">{$_(emailErrorKey)}</Alert>
						{/if}
						<Button type="submit" color="primary" disabled={emailSaving}>
							{#if emailSaving}
								<Spinner size="sm" class="me-2" />{$_('profile.saving')}
							{:else}
								{$_('profile.email_change')}
							{/if}
						</Button>
					</Form>
				</CardBody>
			</Card>
		</Col>
	</Row>
</Container>

<ReauthModal />
