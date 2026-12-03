<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { allauth, errorKey as mapErrorKey, type AuthResult } from '#lib/api/allauth';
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
	let emailErrorKey = $state<string | null>(null);

	let currentPassword = $state('');
	let newPassword = $state('');
	let confirmPassword = $state('');
	let pwSaving = $state(false);
	let pwSuccess = $state(false);
	let pwErrorKey = $state<string | null>(null);

	// TOTP state
	let totpActive = $state(false);
	let totpSecret = $state('');
	let totpUri = $state('');
	let totpQrDataUrl = $state('');
	let totpPin = $state('');
	let totpLoading = $state(false);
	let totpSuccessKey = $state<string | null>(null);
	let totpErrorKey = $state<string | null>(null);
	let showTotpSetup = $state(false);
	let recoveryCodes = $state<string[]>([]);

	// Re-authentication (allauth asks for the password before sensitive changes)
	let reauthOpen = $state(false);
	let reauthPassword = $state('');
	let reauthErrorKey = $state<string | null>(null);
	let pendingAction: (() => Promise<void>) | null = null;

	$effect(() => {
		if (auth.initialized && !auth.isAuthenticated) goto('/login');
	});

	$effect(() => {
		if (auth.user?.email) email = auth.user.email;
	});

	$effect(() => {
		if (auth.isAuthenticated) loadTotp();
	});

	$effect(() => {
		if (totpUri) {
			QRCode.toDataURL(totpUri, { width: 200, margin: 2 }).then((url) => {
				totpQrDataUrl = url;
			});
		}
	});

	function failureKey(result: AuthResult): string | null {
		if (result.kind === 'invalid' || result.kind === 'forbidden') {
			return mapErrorKey(result.errors) ?? 'profile.error_failed';
		}
		if (result.kind === 'unauthenticated' || result.kind === 'gone') {
			goto('/login');
			return null;
		}
		return result.kind === 'error' || result.kind === 'not_found' ? 'profile.error_failed' : null;
	}

	/** Run an action; if allauth demands re-authentication, prompt for the password and retry. */
	async function guarded(action: () => Promise<AuthResult>, onDone: (r: AuthResult) => void) {
		const r = await action();
		if (r.kind === 'reauth_required') {
			pendingAction = async () => onDone(await action());
			reauthPassword = '';
			reauthErrorKey = null;
			reauthOpen = true;
			return;
		}
		onDone(r);
	}

	async function submitReauth(e: Event) {
		e.preventDefault();
		const r = await allauth.reauthenticate(reauthPassword);
		if (r.kind === 'invalid') {
			reauthErrorKey = mapErrorKey(r.errors) ?? 'auth_error.credentials';
			return;
		}
		reauthOpen = false;
		reauthPassword = '';
		const action = pendingAction;
		pendingAction = null;
		await action?.();
	}

	async function saveEmail(e: Event) {
		e.preventDefault();
		emailSaving = true;
		emailSuccess = false;
		emailErrorKey = null;
		try {
			await guarded(
				() => allauth.addEmail(email),
				(r) => {
					const key = failureKey(r);
					if (key) emailErrorKey = key;
					else emailSuccess = true;
				}
			);
		} catch {
			emailErrorKey = 'profile.error_failed';
		} finally {
			emailSaving = false;
		}
	}

	async function changePassword(e: Event) {
		e.preventDefault();
		pwSuccess = false;
		pwErrorKey = null;
		if (newPassword !== confirmPassword) {
			pwErrorKey = 'register.error_mismatch';
			return;
		}
		pwSaving = true;
		try {
			await guarded(
				() => allauth.changePassword(currentPassword, newPassword),
				(r) => {
					const key = failureKey(r);
					if (key) {
						pwErrorKey = key;
						return;
					}
					pwSuccess = true;
					currentPassword = '';
					newPassword = '';
					confirmPassword = '';
				}
			);
		} catch {
			pwErrorKey = 'profile.error_failed';
		} finally {
			pwSaving = false;
		}
	}

	async function loadTotp() {
		const r = await allauth.getTotp();
		totpActive = r.kind === 'ok';
		if (r.kind === 'not_found') {
			totpSecret = String(r.meta?.secret ?? '');
			totpUri = String(r.meta?.totp_url ?? '');
		}
	}

	async function startTotpSetup() {
		totpErrorKey = null;
		totpSuccessKey = null;
		recoveryCodes = [];
		await loadTotp();
		showTotpSetup = !!totpSecret;
		if (!showTotpSetup) totpErrorKey = 'totp.error_failed';
	}

	async function confirmTotp(e: Event) {
		e.preventDefault();
		totpLoading = true;
		totpErrorKey = null;
		try {
			await guarded(
				() => allauth.activateTotp(totpPin),
				async (r) => {
					if (r.kind === 'invalid') {
						totpErrorKey = 'totp.error_invalid';
						return;
					}
					const key = failureKey(r);
					if (key) {
						totpErrorKey = 'totp.error_failed';
						return;
					}
					totpActive = true;
					totpSuccessKey = 'totp.enabled_ok';
					showTotpSetup = false;
					totpPin = '';
					const codes = await allauth.getRecoveryCodes();
					if (codes.kind === 'ok') recoveryCodes = codes.data?.unused_codes ?? [];
					await auth.refreshUser();
				}
			);
		} catch {
			totpErrorKey = 'totp.error_failed';
		} finally {
			totpLoading = false;
		}
	}

	async function disableTotp() {
		if (!confirm($_('totp.confirm_disable'))) return;
		totpLoading = true;
		totpErrorKey = null;
		totpSuccessKey = null;
		try {
			await guarded(
				() => allauth.deactivateTotp(),
				async (r) => {
					if (failureKey(r)) {
						totpErrorKey = 'totp.error_failed';
						return;
					}
					totpActive = false;
					totpSuccessKey = 'totp.disabled_ok';
					showTotpSetup = false;
					recoveryCodes = [];
					await auth.refreshUser();
				}
			);
		} catch {
			totpErrorKey = 'totp.error_failed';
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
							<Alert color="success" class="py-2">{$_('profile.email_added')}</Alert>
						{/if}
						{#if emailErrorKey}
							<Alert color="danger" class="py-2">{$_(emailErrorKey)}</Alert>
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
						{#if totpActive}
							<Badge color="success"><span class="me-1">✓</span>{$_('totp.method_totp')}</Badge>
						{:else}
							<Badge color="secondary">{$_('totp.method_email')}</Badge>
						{/if}
					</div>

					{#if totpSuccessKey}
						<Alert color="success" class="py-2 mb-3">{$_(totpSuccessKey)}</Alert>
					{/if}
					{#if totpErrorKey}
						<Alert color="danger" class="py-2 mb-3">{$_(totpErrorKey)}</Alert>
					{/if}

					{#if recoveryCodes.length}
						<Alert color="warning" class="py-2 mb-3">
							<p class="small fw-semibold mb-1">{$_('totp.recovery_title')}</p>
							<p class="small mb-2">{$_('totp.recovery_hint')}</p>
							<code class="d-block user-select-all" style="white-space: pre-line">
								{recoveryCodes.join('\n')}
							</code>
						</Alert>
					{/if}

					{#if reauthOpen}
						<Form onsubmit={submitReauth} class="mb-3">
							<p class="small text-muted mb-2">{$_('mfa.reauth_hint')}</p>
							<FormField
								id="reauth-password"
								label={$_('profile.current_password')}
								type="password"
								bind:value={reauthPassword}
								placeholder={$_('profile.password_placeholder')}
								required
								autocomplete="current-password"
								icon="lock"
							/>
							{#if reauthErrorKey}
								<Alert color="danger" class="py-2">{$_(reauthErrorKey)}</Alert>
							{/if}
							<Button type="submit" color="primary">{$_('mfa.submit')}</Button>
						</Form>
					{/if}

					{#if showTotpSetup}
						<p class="small text-muted mb-2">{$_('totp.scan_hint')}</p>
						{#if totpQrDataUrl}
							<img src={totpQrDataUrl} alt={$_('totp.qr_alt')} class="mb-3 d-block" />
						{/if}
						<p class="small text-muted mb-1">{$_('totp.secret_label')}</p>
						<!-- prettier-ignore: no whitespace inside, the secret is copied via user-select-all -->
						<!-- prettier-ignore -->
						<code class="d-block mb-3 p-2 bg-body-secondary rounded small user-select-all">{totpSecret}</code>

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
					{:else if totpActive}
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
