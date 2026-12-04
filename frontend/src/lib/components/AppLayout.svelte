<script lang="ts">
	import type { Snippet } from 'svelte';
	import { _, locale } from 'svelte-i18n';
	import { setLocale, languages } from '#lib/i18n';
	import mark from '#lib/assets/chepri-mark.svg';
	import { auth } from '#lib/stores/auth.svelte';
	import { appConfig } from '#lib/stores/config.svelte';
	import ThemeSwitcher from './ThemeSwitcher.svelte';
	import { goto } from '$app/navigation';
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
		Button,
		Icon
	} from '@sveltestrap/sveltestrap';

	import { can } from '#lib/utils/adminAccess';

	let { children }: { children: Snippet } = $props();
	let isNavOpen = $state(false);

	const showAppsLink = $derived(auth.user?.manages_apps === true);
	const showAdminLink = $derived(can('users.view_user') || can('auth.view_group'));

	async function logout() {
		isNavOpen = false;
		await auth.logout();
		goto('/login');
	}

	function closeNav() {
		isNavOpen = false;
	}
</script>

<Navbar expand="md" class="border-bottom bg-body px-3 px-md-4">
	<NavbarBrand href="/" class="d-flex align-items-center gap-2">
		<img src={mark} alt={$_('brand.mark_alt')} width="32" height="32" class="chepri-logo" />
		<span class="d-none d-sm-inline">BSApp - Chepri</span>
		<span class="d-sm-none">Chepri</span>
	</NavbarBrand>
	<NavbarToggler onclick={() => (isNavOpen = !isNavOpen)} aria-label={$_('nav.toggle')} />
	<div class="collapse navbar-collapse" class:show={isNavOpen}>
		{#if auth.isAuthenticated}
			<Nav class="me-auto py-2 py-md-0" navbar>
				<NavItem>
					<NavLink href="/" onclick={closeNav}>
						<Icon name="grid" class="me-1" />{$_('nav.portal')}
					</NavLink>
				</NavItem>
				<NavItem>
					<NavLink href="/account/security" onclick={closeNav}>
						<Icon name="shield-check" class="me-1" />{$_('nav.security')}
					</NavLink>
				</NavItem>
				{#if showAppsLink}
					<NavItem>
						<NavLink href="/apps/manage" onclick={closeNav}>
							<Icon name="grid-3x3-gap" class="me-1" />{$_('nav.apps')}
						</NavLink>
					</NavItem>
				{/if}
				{#if showAdminLink}
					<NavItem>
						<NavLink href="/admin" onclick={closeNav}>
							<Icon name="shield-lock" class="me-1" />{$_('nav.admin')}
						</NavLink>
					</NavItem>
				{/if}
			</Nav>
		{/if}
		<Nav class="ms-md-auto align-items-md-center gap-md-2 py-2 py-md-0" navbar>
			{#if auth.isAuthenticated}
				<NavItem>
					<Dropdown>
						<DropdownToggle color="outline-secondary" size="sm" caret>
							{#if auth.user?.avatar_url}
								<img
									src={auth.user.avatar_url}
									alt=""
									width="20"
									height="20"
									class="rounded-circle me-1"
								/>
							{:else}
								<Icon name="person-circle" class="me-1" />
							{/if}{auth.user?.display_name || auth.user?.email || '…'}
						</DropdownToggle>
						<DropdownMenu end>
							<DropdownItem href="/account/profile" onclick={closeNav}>
								<Icon name="person-gear" class="me-2" />{$_('nav.profile')}
							</DropdownItem>
							<DropdownItem href="/account/security" onclick={closeNav}>
								<Icon name="shield-lock" class="me-2" />{$_('nav.security_page')}
							</DropdownItem>
							<DropdownItem href="/account/sessions" onclick={closeNav}>
								<Icon name="laptop" class="me-2" />{$_('sessions.tab')}
							</DropdownItem>
							<DropdownItem href="/account/apps" onclick={closeNav}>
								<Icon name="grid" class="me-2" />{$_('grants.tab')}
							</DropdownItem>
							<DropdownItem href="/account/activity" onclick={closeNav}>
								<Icon name="clock-history" class="me-2" />{$_('activity.tab')}
							</DropdownItem>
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
						<Button
							href="/signup"
							color="primary"
							size="sm"
							class="w-100 w-md-auto"
							onclick={closeNav}
						>
							{$_('nav.register')}
						</Button>
					</NavItem>
				{/if}
			{/if}
			<hr class="d-md-none my-2" />
			<NavItem>
				<ThemeSwitcher onselect={closeNav} />
			</NavItem>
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

<img src={mark} alt="" aria-hidden="true" class="chepri-bg-logo" />

<main>
	{@render children()}
</main>
