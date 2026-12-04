<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { theme, type ThemeChoice } from '#lib/stores/theme.svelte';
	import {
		Dropdown,
		DropdownToggle,
		DropdownMenu,
		DropdownItem,
		Icon
	} from '@sveltestrap/sveltestrap';

	let { onselect }: { onselect?: () => void } = $props();

	const options: { value: ThemeChoice; icon: string }[] = [
		{ value: 'light', icon: 'sun' },
		{ value: 'dark', icon: 'moon-stars' },
		{ value: 'system', icon: 'circle-half' }
	];
	const current = $derived(options.find((o) => o.value === theme.choice) ?? options[2]);
</script>

<Dropdown>
	<DropdownToggle color="outline-secondary" size="sm" caret aria-label={$_('theme.label')}>
		<Icon name={current.icon} />
	</DropdownToggle>
	<DropdownMenu end>
		{#each options as opt (opt.value)}
			<DropdownItem
				active={theme.choice === opt.value}
				onclick={() => {
					theme.set(opt.value);
					onselect?.();
				}}
			>
				<Icon name={opt.icon} class="me-2" />{$_(`theme.${opt.value}`)}
			</DropdownItem>
		{/each}
	</DropdownMenu>
</Dropdown>
