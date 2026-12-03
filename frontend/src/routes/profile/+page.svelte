<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { authApi } from '#lib/api/auth';
	import { profileApi } from '#lib/api/profile';
	import { APIError } from '#lib/api/client';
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
		Badge
	} from '@sveltestrap/sveltestrap';
	import FormField from '#lib/components/FormField.svelte';
	import QRCode from 'qrcode';

	let email = $state(auth.user?.email ?? '');
	let emailSaving = $state(false);
	let emailSuccess = $state(false);
	let emailError = $state<string | null>(null);

	let currentPassword = $state('');
	let newPassword = $state('');
	let confirmPassword = $state('');
	let pwSaving = $state(false);
	let pwSuccess = $state(false);
	let pwErrorKey = $state<string | null>(null);

	// TOTP setup state
	let totpSecret = $state('');
	let totpUri = $state('');
	let totpQrDataUrl = $state('');
	let totpPin = $state('');
	let totpLoading = $state(false);
	let totpSuccess = $state<string | null>(null);
	let totpError = $state<string | null>(null);
	let showTotpSetup = $state(false);

	$effect(() => {
		if (auth.initialized && !auth.isAuthenticated) goto('/login');
	});

	$effect(() => {
		if (auth.user?.email) email = auth.user.email;
	});

	$effect(() => {
		if (totpUri) {
			QRCode.toDataURL(totpUri, { width: 200, margin: 2 }).then((url) => {
				totpQrDataUrl = url;
			});
		}
	});

	async function saveEmail(e: Event) {
		e.preventDefault();
		emailSaving = true;
		emailSuccess = false;
		emailError = null;
		try {
			const updated = await profileApi.update(auth.accessToken!, { email });
			auth.user = updated;
			emailSuccess = true;
		} catch (err) {
			emailError =
				err instanceof APIError
					? ((err.data as { detail?: string })?.detail ?? $_('profile.error_failed'))
					: $_('profile.error_failed');
		} finally {
			emailSaving = false;
		}
	}

	async function changePassword(e: Event) {
		e.preventDefault();
		pwSaving = true;
		pwSuccess = false;
		pwErrorKey = null;
		try {
			await profileApi.changePassword(auth.accessToken!, {
				current_password: currentPassword,
				new_password: newPassword,
				new_password_confirm: confirmPassword
			});
			pwSuccess = true;
			currentPassword = '';
			newPassword = '';
			confirmPassword = '';
		} catch (err) {
			if (err instanceof APIError && err.status === 400) {
				const detail = (err.data as { detail?: string })?.detail ?? '';
				pwErrorKey = detail.toLowerCase().includes('incorrect')
					? 'profile.error_wrong_password'
					: 'profile.error_failed';
			} else {
				pwErrorKey = 'profile.error_failed';
			}
		} finally {
			pwSaving = false;
		}
	}

	async function startTotpSetup() {
		totpLoading = true;
		totpError = null;
		totpSuccess = null;
		try {
			const result = await authApi.totpSetup(auth.accessToken!);
			totpSecret = result.secret;
			totpUri = result.uri;
			showTotpSetup = true;
		} catch {
			totpError = $_('totp.error_failed');
		} finally {
			totpLoading = false;
		}
	}

	async function confirmTotp(e: Event) {
		e.preventDefault();
		totpLoading = true;
		totpError = null;
		try {
			await authApi.totpConfirm(totpPin, auth.accessToken!);
			if (auth.user) auth.user = { ...auth.user, mfa_method: 'totp' };
			totpSuccess = $_('totp.enabled_ok');
			showTotpSetup = false;
			totpPin = '';
		} catch (err) {
			totpError =
				err instanceof APIError && err.status === 400
					? $_('totp.error_invalid')
					: $_('totp.error_failed');
		} finally {
			totpLoading = false;
		}
	}

	async function disableTotp() {
		if (!confirm($_('totp.confirm_disable'))) return;
		totpLoading = true;
		totpError = null;
		totpSuccess = null;
		try {
			await authApi.totpDisable(auth.accessToken!);
			if (auth.user) auth.user = { ...auth.user, mfa_method: 'email' };
			totpSuccess = $_('totp.disabled_ok');
			showTotpSetup = false;
		} catch {
			totpError = $_('totp.error_failed');
		} finally {
			totpLoading = false;
		}
	}
</script>

<Container class="py-4">
	<h4 class="mb-4">{$_('profile.title')}</h4>
	<Row>
		<Col lg={6} class="mb-4">
			<Card class="h-100 shadow-sm">
				<CardBody class="p-4">
					<h6 class="text-muted text-uppercase small fw-semibold mb-3">
						{$_('profile.section_info')}
					</h6>

					<div class="mb-3">
						<p class="small fw-medium text-secondary mb-1">{$_('profile.username')}</p>
						<p class="mb-0 fw-semibold">{auth.user?.username}</p>
					</div>

					<div class="mb-4">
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

					<hr />

					<Form onsubmit={saveEmail}>
						<FormField
							id="email"
							label={$_('profile.email')}
							type="email"
							bind:value={email}
							placeholder={$_('profile.email_placeholder')}
							required
							autocomplete="email"
							icon="envelope"
						/>
						{#if emailSuccess}
							<Alert color="success" class="py-2">{$_('profile.email_updated')}</Alert>
						{/if}
						{#if emailError}
							<Alert color="danger" class="py-2">{emailError}</Alert>
						{/if}
						<Button type="submit" color="primary" disabled={emailSaving}>
							{#if emailSaving}
								<Spinner size="sm" class="me-2" />{$_('profile.saving')}
							{:else}
								{$_('profile.save')}
							{/if}
						</Button>
					</Form>
				</CardBody>
			</Card>
		</Col>

		<Col lg={6} class="mb-4">
			<Card class="h-100 shadow-sm">
				<CardBody class="p-4">
					<h6 class="text-muted text-uppercase small fw-semibold mb-3">
						{$_('profile.section_password')}
					</h6>
					<Form onsubmit={changePassword}>
						<FormField
							id="current-password"
							label={$_('profile.current_password')}
							type="password"
							bind:value={currentPassword}
							placeholder={$_('profile.password_placeholder')}
							required
							autocomplete="current-password"
							icon="lock"
						/>
						<FormField
							id="new-password"
							label={$_('profile.new_password')}
							type="password"
							bind:value={newPassword}
							placeholder={$_('profile.password_placeholder')}
							required
							autocomplete="new-password"
							icon="lock"
						/>
						<FormField
							id="confirm-password"
							label={$_('profile.confirm_password')}
							type="password"
							bind:value={confirmPassword}
							placeholder={$_('profile.password_placeholder')}
							required
							autocomplete="new-password"
							icon="lock-fill"
						/>
						{#if pwSuccess}
							<Alert color="success" class="py-2">{$_('profile.password_changed')}</Alert>
						{/if}
						{#if pwErrorKey}
							<Alert color="danger" class="py-2">{$_(pwErrorKey)}</Alert>
						{/if}
						<Button type="submit" color="primary" disabled={pwSaving}>
							{#if pwSaving}
								<Spinner size="sm" class="me-2" />{$_('profile.saving')}
							{:else}
								{$_('profile.save')}
							{/if}
						</Button>
					</Form>
				</CardBody>
			</Card>
		</Col>

		<Col lg={12} class="mb-4">
			<Card class="shadow-sm">
				<CardBody class="p-4">
					<h6 class="text-muted text-uppercase small fw-semibold mb-3">
						{$_('totp.section')}
					</h6>

					<div class="d-flex align-items-center gap-2 mb-3">
						<span class="small text-secondary">{$_('profile.mfa_active')}:</span>
						{#if auth.user?.mfa_method === 'totp'}
							<Badge color="success"><span class="me-1">✓</span>{$_('totp.method_totp')}</Badge>
						{:else}
							<Badge color="secondary">{$_('totp.method_email')}</Badge>
						{/if}
					</div>

					{#if totpSuccess}
						<Alert color="success" class="py-2 mb-3">{totpSuccess}</Alert>
					{/if}
					{#if totpError}
						<Alert color="danger" class="py-2 mb-3">{totpError}</Alert>
					{/if}

					{#if showTotpSetup}
						<p class="small text-muted mb-2">{$_('totp.scan_hint')}</p>
						{#if totpQrDataUrl}
							<img src={totpQrDataUrl} alt={$_('totp.qr_alt')} class="mb-3 d-block" />
						{/if}
						<p class="small text-muted mb-1">{$_('totp.secret_label')}</p>
						<!-- prettier-ignore: no whitespace inside, the secret is copied via user-select-all -->
						<!-- prettier-ignore -->
						<code class="d-block mb-3 p-2 bg-light rounded small user-select-all">{totpSecret}</code>

						<Form onsubmit={confirmTotp}>
							<FormField
								id="totp-pin"
								label={$_('totp.confirm_label')}
								bind:value={totpPin}
								placeholder={$_('mfa.pin_placeholder')}
								required
								autocomplete="one-time-code"
								icon="shield-check"
							/>
							<div class="d-flex gap-2">
								<Button type="submit" color="primary" disabled={totpLoading}>
									{#if totpLoading}
										<Spinner size="sm" class="me-2" />{$_('totp.confirming')}
									{:else}
										{$_('totp.confirm_btn')}
									{/if}
								</Button>
								<Button
									type="button"
									color="secondary"
									outline
									onclick={() => {
										showTotpSetup = false;
									}}
								>
									{$_('admin.cancel')}
								</Button>
							</div>
						</Form>
					{:else if auth.user?.mfa_method === 'totp'}
						<Button color="danger" outline onclick={disableTotp} disabled={totpLoading}>
							{#if totpLoading}
								<Spinner size="sm" class="me-2" />
							{/if}
							{$_('totp.disable_btn')}
						</Button>
					{:else}
						<Button color="primary" outline onclick={startTotpSetup} disabled={totpLoading}>
							{#if totpLoading}
								<Spinner size="sm" class="me-2" />
							{/if}
							{$_('totp.setup_btn')}
						</Button>
					{/if}
				</CardBody>
			</Card>
		</Col>
	</Row>
</Container>
