<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onDestroy } from 'svelte';
	import QRCode from 'qrcode';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { auth } from '#lib/stores/auth.svelte';
	import { appConfig } from '#lib/stores/config.svelte';
	import { allauth, errorKey as mapErrorKey, type AuthResult } from '#lib/api/allauth';
	import { Alert, Button, Form, Icon, Spinner } from '@sveltestrap/sveltestrap';
	import AuthCard from '#lib/components/AuthCard.svelte';
	import FormField from '#lib/components/FormField.svelte';
	import CodeInput from '#lib/components/CodeInput.svelte';
	import RecoveryCodes from '#lib/components/RecoveryCodes.svelte';
	import { failureKey } from '#lib/utils/authResult';
	import { createCredential, webauthnSupported } from '#lib/utils/webauthn';
	import { signupProtection } from '#lib/utils/pow';
	import { followNext, loginHintFromNext, nextTarget, withNext } from '#lib/utils/next';
	import { APIError } from '#lib/api/client';

	const RESEND_COOLDOWN = 30;
	const MIN_PASSWORD = 12;
	const passkeyAvailable = webauthnSupported();

	type Phase = 'choose' | 'form' | 'onboarding' | 'recovery';
	let phase = $state<Phase>('choose');
	let method = $state<'passkey' | 'password'>('password');

	// Prefilled from the app's OIDC `login_hint` (only an editable suggestion, Issue #40).
	let email = $state(loginHintFromNext(nextTarget(page.url)));
	let password = $state('');
	let passwordConfirm = $state('');
	let pin = $state('');
	let busy = $state(false);
	// Bot protection (Issue #42): proof of work runs right before the signup request.
	let checking = $state(false);
	let honeypot = $state('');
	let errorKey = $state<string | null>(null);
	let errorMessages = $state<string[]>([]);
	let infoKey = $state<string | null>(null);
	let recoveryCodes = $state<string[]>([]);

	// TOTP setup
	let totpUri = $state('');
	let totpSecret = $state('');
	let totpQr = $state('');

	let cooldown = $state(RESEND_COOLDOWN);
	let timer: ReturnType<typeof setInterval> | undefined;

	/** Which wizard screen is visible: pending allauth flows win over local phase. */
	const step = $derived.by(() => {
		if (phase === 'recovery') return 'recovery';
		if (auth.pendingFlow === 'verify_email') return 'code';
		if (auth.pendingFlow === 'mfa_signup_webauthn') return 'passkey';
		if (phase === 'onboarding' && auth.isAuthenticated) return 'totp';
		return phase;
	});

	const passwordLongEnough = $derived(password.length >= MIN_PASSWORD);

	// Registration disabled (kill switch) → login; already signed in outside the wizard → target.
	// A validated `next` (e.g. the OIDC authorize request of an app) is kept on every path.
	$effect(() => {
		if (appConfig.loaded && !appConfig.allowRegistration && phase === 'choose') {
			goto(withNext('/login', page.url), { replaceState: true });
		}
	});
	$effect(() => {
		if (auth.initialized && auth.isAuthenticated && (phase === 'choose' || phase === 'form')) {
			followNext(nextTarget(page.url), goto);
		}
	});

	// A pending flow restored after reload continues inside the wizard.
	$effect(() => {
		if (auth.initialized && phase === 'choose' && auth.pendingFlow) phase = 'onboarding';
	});

	$effect(() => {
		if (step === 'code') startCooldown();
	});
	onDestroy(() => clearInterval(timer));

	$effect(() => {
		if (step === 'totp' && !totpUri) loadTotp();
	});
	$effect(() => {
		if (totpUri) QRCode.toDataURL(totpUri, { width: 200, margin: 2 }).then((u) => (totpQr = u));
	});

	function startCooldown() {
		cooldown = RESEND_COOLDOWN;
		clearInterval(timer);
		timer = setInterval(() => {
			cooldown -= 1;
			if (cooldown <= 0) clearInterval(timer);
		}, 1000);
	}

	function resetErrors() {
		errorKey = null;
		errorMessages = [];
		infoKey = null;
	}

	function showFailure(result: AuthResult) {
		if (result.kind === 'invalid' || result.kind === 'forbidden') {
			errorKey = mapErrorKey(result.errors);
			// Server validation messages (e.g. password rules) are shown as delivered.
			if (!errorKey) errorMessages = result.errors.map((e) => e.message).filter(Boolean);
			if (!errorKey && errorMessages.length === 0) errorKey = 'register.error_failed';
		} else {
			errorKey = failureKey(result) ?? 'register.error_failed';
		}
	}

	function choose(m: 'passkey' | 'password') {
		method = m;
		resetErrors();
		phase = 'form';
	}

	async function handleSubmit(e: Event) {
		e.preventDefault();
		resetErrors();
		if (method === 'password' && password !== passwordConfirm) {
			errorKey = 'register.error_mismatch';
			return;
		}
		busy = true;
		try {
			checking = true;
			let protection;
			try {
				protection = await signupProtection(honeypot);
			} catch (err) {
				errorKey =
					err instanceof APIError && err.status === 429
						? 'auth_error.rate_limit'
						: 'auth_error.bot_check_unavailable';
				return;
			} finally {
				checking = false;
			}
			const result =
				method === 'passkey'
					? await auth.signupWithPasskey(email, protection)
					: await auth.signup(email, password, protection);
			if (result.kind === 'pending' || result.kind === 'authenticated') {
				phase = 'onboarding';
				password = passwordConfirm = '';
			} else {
				showFailure(result);
			}
		} catch {
			errorKey = 'register.error_unexpected';
		} finally {
			busy = false;
		}
	}

	async function handleCode(e: Event) {
		e.preventDefault();
		resetErrors();
		try {
			const result = await auth.submitCode(pin.trim());
			showFailure(result);
			if (result.kind === 'authenticated' && method === 'passkey') await showRecovery();
		} catch {
			errorKey = 'auth_error.unexpected';
		}
		pin = '';
	}

	async function resend() {
		resetErrors();
		try {
			const result = await auth.resendCode();
			showFailure(result);
			if (!errorKey) infoKey = 'mfa.resent';
			startCooldown();
		} catch {
			errorKey = 'auth_error.unexpected';
		}
	}

	async function createPasskey() {
		resetErrors();
		busy = true;
		try {
			const options = await allauth.webauthnSignupOptions();
			if (options.kind !== 'ok') throw new Error('options');
			const credential = await createCredential(options.data.creation_options);
			if (!credential) {
				errorKey = 'signup.passkey_cancelled';
				return;
			}
			const result = await auth.finishPasskeySignup($_('signup.passkey_name'), credential);
			if (result.kind === 'authenticated') await showRecovery();
			else showFailure(result);
		} catch {
			errorKey = 'login.passkey_failed';
		} finally {
			busy = false;
		}
	}

	async function loadTotp() {
		const r = await allauth.getTotp();
		if (r.kind === 'not_found') {
			totpSecret = String(r.meta?.secret ?? '');
			totpUri = String(r.meta?.totp_url ?? '');
		} else if (r.kind !== 'ok') {
			errorKey = 'totp.error_failed';
		}
	}

	async function confirmTotp(e: Event) {
		e.preventDefault();
		resetErrors();
		busy = true;
		try {
			const r = await allauth.activateTotp(pin);
			if (r.kind === 'invalid') errorKey = 'totp.error_invalid';
			else if (r.kind === 'ok' || r.kind === 'authenticated') {
				pin = '';
				await auth.refreshUser();
				await showRecovery();
			} else errorKey = 'totp.error_failed';
		} catch {
			errorKey = 'totp.error_failed';
		} finally {
			busy = false;
		}
	}

	/** Recovery codes are fetched once and kept only in this component's memory. */
	async function showRecovery() {
		const codes = await allauth.getRecoveryCodes();
		const list = codes.kind === 'ok' ? (codes.data?.unused_codes ?? []) : [];
		if (list.length > 0) {
			recoveryCodes = list;
			phase = 'recovery';
		} else {
			finish();
		}
	}

	function finish() {
		recoveryCodes = [];
		followNext(nextTarget(page.url), goto);
	}

	/** Without an authenticator app the e-mail code is the 2nd factor: sign in again. */
	async function skipTotp() {
		await auth.logout();
		goto(withNext('/login', page.url, { registered: '1' }), { replaceState: true });
	}

	async function cancel() {
		await auth.logout();
		phase = 'choose';
		resetErrors();
	}

	const title = $derived(
		step === 'code'
			? $_('signup.step_code')
			: step === 'passkey'
				? $_('signup.step_passkey')
				: step === 'totp'
					? $_('signup.step_totp')
					: step === 'recovery'
						? $_('signup.step_recovery')
						: $_('register.title')
	);
</script>

{#snippet errors()}
	{#if errorKey}
		<Alert color="danger" class="py-2 mb-3">{$_(errorKey)}</Alert>
	{/if}
	{#each errorMessages as message (message)}
		<Alert color="danger" class="py-2 mb-3">{message}</Alert>
	{/each}
	{#if infoKey}
		<Alert color="success" class="py-2 mb-3">{$_(infoKey)}</Alert>
	{/if}
{/snippet}

<AuthCard {title}>
	{#if step === 'choose'}
		<p class="text-muted small mb-3">{$_('signup.choose_hint')}</p>
		<Button
			type="button"
			color="primary"
			class="w-100 mb-1"
			disabled={!passkeyAvailable}
			onclick={() => choose('passkey')}
		>
			<Icon name="key" class="me-2" />{$_('signup.with_passkey')}
		</Button>
		<p class="text-center text-muted small mb-3">
			{passkeyAvailable ? $_('signup.recommended') : $_('signup.passkey_unsupported')}
		</p>
		<Button type="button" color="primary" outline class="w-100" onclick={() => choose('password')}>
			<Icon name="lock" class="me-2" />{$_('signup.with_password')}
		</Button>
		<p class="text-center text-muted small mt-3 mb-0">
			{$_('register.have_account')}
			<a href={withNext('/login', page.url)} class="text-decoration-none">{$_('nav.login')}</a>
		</p>
	{:else if step === 'form'}
		<Form onsubmit={handleSubmit}>
			<FormField
				id="email"
				label={$_('register.email')}
				type="email"
				bind:value={email}
				placeholder={$_('register.email_placeholder')}
				required
				autocomplete="email"
				icon="envelope"
			/>
			{#if method === 'password'}
				<FormField
					id="password"
					label={$_('register.password')}
					type="password"
					bind:value={password}
					placeholder={$_('register.password_placeholder')}
					required
					autocomplete="new-password"
					icon="lock"
				/>
				<p class="small mb-3 {passwordLongEnough ? 'text-success' : 'text-muted'}">
					<Icon name={passwordLongEnough ? 'check-circle' : 'info-circle'} class="me-1" />
					{$_('signup.password_hint', { values: { min: MIN_PASSWORD } })}
				</p>
				<FormField
					id="password-confirm"
					label={$_('register.password_confirm')}
					type="password"
					bind:value={passwordConfirm}
					placeholder={$_('register.password_placeholder')}
					required
					autocomplete="new-password"
					icon="lock"
				/>
			{/if}
			<!-- Honeypot (Issue #42): invisible for humans and screen readers, bots fill it in. -->
			<div class="visually-hidden" aria-hidden="true">
				<label for="website">{$_('signup.honeypot_label')}</label>
				<input
					id="website"
					name="website"
					type="text"
					tabindex="-1"
					autocomplete="off"
					bind:value={honeypot}
				/>
			</div>
			{@render errors()}
			<Button type="submit" color="primary" class="w-100 mt-1" disabled={busy || auth.loading}>
				{#if checking}
					<Spinner size="sm" class="me-2" />{$_('signup.checking_browser')}
				{:else if busy || auth.loading}
					<Spinner size="sm" class="me-2" />{$_('register.loading')}
				{:else}
					{$_('signup.continue')}
				{/if}
			</Button>
		</Form>
		<button
			type="button"
			class="btn btn-link btn-sm p-0 text-muted mt-3"
			onclick={() => (phase = 'choose')}
		>
			{$_('signup.back')}
		</button>
	{:else if step === 'code'}
		<p class="text-muted small mb-3">{$_('signup.code_hint')}</p>
		<Form onsubmit={handleCode}>
			<CodeInput
				autofocus
				id="pin"
				label={$_('mfa.email_code_label')}
				bind:value={pin}
				length={8}
				groupSize={4}
				mode="alpha"
			/>
			{@render errors()}
			<Button
				type="submit"
				color="primary"
				class="w-100 mt-1"
				disabled={auth.loading || pin.length < 8}
			>
				{#if auth.loading}
					<Spinner size="sm" class="me-2" />{$_('login.loading')}
				{:else}
					{$_('mfa.submit')}
				{/if}
			</Button>
		</Form>
		<div class="d-flex justify-content-between mt-3 small">
			<button type="button" class="btn btn-link btn-sm p-0 text-muted" onclick={cancel}>
				{$_('signup.back')}
			</button>
			<button
				type="button"
				class="btn btn-link btn-sm p-0"
				disabled={cooldown > 0 || auth.loading}
				onclick={resend}
			>
				{cooldown > 0 ? $_('mfa.resend_in', { values: { seconds: cooldown } }) : $_('mfa.resend')}
			</button>
		</div>
	{:else if step === 'passkey'}
		<p class="text-muted small mb-3">{$_('signup.passkey_hint')}</p>
		{@render errors()}
		<Button type="button" color="primary" class="w-100" disabled={busy} onclick={createPasskey}>
			{#if busy}
				<Spinner size="sm" class="me-2" />{$_('login.loading')}
			{:else}
				<Icon name="key" class="me-2" />{$_('signup.create_passkey')}
			{/if}
		</Button>
		<button type="button" class="btn btn-link btn-sm p-0 text-muted mt-3" onclick={cancel}>
			{$_('signup.back')}
		</button>
	{:else if step === 'totp'}
		<p class="text-muted small mb-3">{$_('signup.totp_hint')}</p>
		{#if totpQr}
			<div class="text-center mb-3">
				<img src={totpQr} alt={$_('totp.qr_alt')} width="200" height="200" />
				<p class="small text-muted mt-2 mb-0">{$_('totp.secret_label')}</p>
				<code class="user-select-all">{totpSecret}</code>
			</div>
		{/if}
		<Form onsubmit={confirmTotp}>
			<CodeInput
				id="totp-pin"
				label={$_('mfa.totp_label')}
				bind:value={pin}
				length={6}
				mode="numeric"
			/>
			{@render errors()}
			<Button type="submit" color="primary" class="w-100 mt-1" disabled={busy || pin.length < 6}>
				{#if busy}
					<Spinner size="sm" class="me-2" />{$_('totp.confirming')}
				{:else}
					{$_('totp.confirm_btn')}
				{/if}
			</Button>
		</Form>
		<Button type="button" color="secondary" outline class="w-100 mt-2" onclick={skipTotp}>
			{$_('signup.skip_totp')}
		</Button>
		<p class="text-muted small mt-2 mb-0">{$_('signup.skip_totp_hint')}</p>
	{:else if step === 'recovery'}
		<RecoveryCodes codes={recoveryCodes} oncontinue={finish} />
	{/if}
</AuthCard>
