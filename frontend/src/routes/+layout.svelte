<script lang="ts">
	import 'bootstrap/dist/css/bootstrap.min.css';
	import 'bootstrap-icons/font/bootstrap-icons.css';
	import { _, locale } from 'svelte-i18n';
	import { setLocale, languages } from '#lib/i18n';
	import favicon from '#lib/assets/favicon.svg';
	import { auth } from '#lib/stores/auth.svelte';
	import { appConfig } from '#lib/stores/config.svelte';
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';
	import {
		Navbar,
		NavbarBrand,
		NavbarToggler,
		Nav,
		NavItem,
		NavLink,
		Dropdown,
		DropdownToggle,
		DropdownMenu,
		DropdownItem,
		Icon
	} from '@sveltestrap/sveltestrap';

	let { children } = $props();
	let isNavOpen = $state(false);

	const showAdminLink = $derived(
		!!(
			auth.user?.is_staff ||
			auth.hasPermission('auth.view_user') ||
			auth.hasPermission('auth.view_group')
		)
	);

	onMount(() => {
		auth.init();
		appConfig.load();
	});

	async function logout() {
		isNavOpen = false;
		await auth.logout();
		goto('/login');
	}

	function closeNav() {
		isNavOpen = false;
	}
</script>

<svelte:head>
	<link rel="icon" href={favicon} />
	<title>Chepri</title>
</svelte:head>

<Navbar color="white" light expand="md" class="border-bottom px-3 px-md-4">
	<NavbarBrand href="/">Chepri</NavbarBrand>
	<NavbarToggler onclick={() => (isNavOpen = !isNavOpen)} />
	<div class="collapse navbar-collapse" class:show={isNavOpen}>
		<Nav class="ms-md-auto align-items-md-center gap-md-2 py-2 py-md-0" navbar>
			{#if auth.isAuthenticated}
				<NavItem>
					<Dropdown>
						<DropdownToggle color="outline-secondary" size="sm" caret>
							<Icon name="person-circle" class="me-1" />{auth.user?.username ?? '…'}
						</DropdownToggle>
						<DropdownMenu end>
							<DropdownItem href="/profile" onclick={closeNav}>
								<Icon name="person-gear" class="me-2" />{$_('nav.profile')}
							</DropdownItem>
							{#if showAdminLink}
								<DropdownItem href="/admin" onclick={closeNav}>
									<Icon name="shield-lock" class="me-2" />{$_('nav.admin')}
								</DropdownItem>
							{/if}
							<li><hr class="dropdown-divider" /></li>
							<DropdownItem onclick={logout}>
								<Icon name="box-arrow-right" class="me-2" />{$_('nav.logout')}
							</DropdownItem>
						</DropdownMenu>
					</Dropdown>
				</NavItem>
			{:else}
				<NavItem>
					<NavLink href="/login" onclick={closeNav}>{$_('nav.login')}</NavLink>
				</NavItem>
				{#if appConfig.allowRegistration}
					<NavItem class="mb-1 mb-md-0">
						<NavLink
							href="/register"
							class="btn btn-primary btn-sm text-white w-100 w-md-auto"
							onclick={closeNav}
						>
							{$_('nav.register')}
						</NavLink>
					</NavItem>
				{/if}
			{/if}
			<hr class="d-md-none my-2" />
			<NavItem>
				<Dropdown>
					<DropdownToggle color="outline-secondary" size="sm" caret>
						<Icon name="globe2" class="me-1" />{($locale ?? 'en').toUpperCase().slice(0, 2)}
					</DropdownToggle>
					<DropdownMenu end>
						{#each languages as lang (lang.code)}
							<DropdownItem
								active={$locale === lang.code}
								onclick={() => {
									setLocale(lang.code);
									closeNav();
								}}
							>
								<Icon
									name="check2"
									class="me-2 {$locale === lang.code ? '' : 'invisible'}"
								/>{lang.label}
							</DropdownItem>
						{/each}
					</DropdownMenu>
				</Dropdown>
			</NavItem>
		</Nav>
	</div>
</Navbar>

<main>
	{@render children()}
</main>
