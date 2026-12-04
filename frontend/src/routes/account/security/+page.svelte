<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { goto } from '$app/navigation';
	import { auth } from '#lib/stores/auth.svelte';
	import { allauth, type Authenticator } from '#lib/api/allauth';
	import { Container, Row, Col, Button, Icon } from '@sveltestrap/sveltestrap';
	import ReauthModal from '#lib/components/ReauthModal.svelte';
	import PasskeySection from '#lib/components/security/PasskeySection.svelte';
	import TotpSection from '#lib/components/security/TotpSection.svelte';
	import RecoverySection from '#lib/components/security/RecoverySection.svelte';
	import PasswordSection from '#lib/components/security/PasswordSection.svelte';

	let authenticators = $state<Authenticator[]>([]);
	let codes = $state<string[]>([]);

	const passkeys = $derived(authenticators.filter((a) => a.type === 'webauthn'));
	const totpActive = $derived(authenticators.some((a) => a.type === 'totp'));
	const recovery = $derived(authenticators.find((a) => a.type === 'recovery_codes') ?? null);
	const hasPassword = $derived(auth.user?.has_usable_password ?? true);

	$effect(() => {
		if (auth.initialized && !auth.isAuthenticated) goto('/login');
	});

	let loaded = false;
	$effect(() => {
		if (auth.isAuthenticated && !loaded) {
			loaded = true;
			reload();
		}
	});

	async function reload() {
		const r = await allauth.listAuthenticators();
		if (r.kind === 'ok') authenticators = r.data ?? [];
		await auth.refreshUser();
	}

	/** Fetch the freshly generated codes (allauth shows them once) and display them. */
	async function showGeneratedCodes() {
		const r = await allauth.getRecoveryCodes();
		if (r.kind === 'ok') codes = r.data?.unused_codes ?? [];
	}
</script>

<Container class="py-4">
	<div class="d-flex justify-content-between align-items-center mb-4 flex-wrap gap-2">
		<h4 class="mb-0">{$_('security.title')}</h4>
		<Button color="primary" outline href="/account/profile">
			<Icon name="person-gear" class="me-1" />{$_('security.go_profile')}
		</Button>
	</div>
	<Row>
		<Col lg={6}>
			<PasskeySection
				{passkeys}
				{hasPassword}
				onchange={reload}
				oncodes={async () => {
					await showGeneratedCodes();
				}}
			/>
			<PasswordSection {hasPassword} onchange={reload} />
		</Col>
		<Col lg={6}>
			<TotpSection active={totpActive} onchange={reload} oncodes={showGeneratedCodes} />
			<RecoverySection
				status={recovery}
				{codes}
				onchange={reload}
				onshow={(c) => (codes = c)}
				ondismiss={() => (codes = [])}
			/>
		</Col>
	</Row>
</Container>

<ReauthModal />
