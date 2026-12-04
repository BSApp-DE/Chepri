<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Nav, NavItem, NavLink } from '@sveltestrap/sveltestrap';

	let { active }: { active: 'sessions' | 'apps' | 'activity' } = $props();
</script>

<Nav tabs class="mb-4">
	<NavItem><NavLink href="/account/security">{$_('nav.security_page')}</NavLink></NavItem>
	<NavItem>
		<NavLink href="/account/sessions" active={active === 'sessions'}>
			<i class="bi bi-laptop me-2"></i>{$_('sessions.tab')}
		</NavLink>
	</NavItem>
	<NavItem>
		<NavLink href="/account/apps" active={active === 'apps'}>
			<i class="bi bi-grid me-2"></i>{$_('grants.tab')}
		</NavLink>
	</NavItem>
	<NavItem>
		<NavLink href="/account/activity" active={active === 'activity'}>
			<i class="bi bi-clock-history me-2"></i>{$_('activity.tab')}
		</NavLink>
	</NavItem>
</Nav>
