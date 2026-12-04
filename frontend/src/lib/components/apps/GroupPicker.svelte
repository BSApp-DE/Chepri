<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Input } from '@sveltestrap/sveltestrap';
	import type { GroupRef } from '#lib/api/apps';

	let {
		groups,
		selected = $bindable(),
		disabled = false,
		idPrefix = 'grp'
	}: { groups: GroupRef[]; selected: number[]; disabled?: boolean; idPrefix?: string } = $props();

	function toggle(id: number, on: boolean) {
		selected = on ? [...selected, id] : selected.filter((x) => x !== id);
	}
</script>

{#if groups.length === 0}
	<p class="text-muted small mb-0">{$_('apps.picker.no_groups')}</p>
{:else}
	<div class="d-flex flex-column gap-1">
		{#each groups as g (g.id)}
			<Input
				type="checkbox"
				id={`${idPrefix}-${g.id}`}
				label={g.name}
				{disabled}
				checked={selected.includes(g.id)}
				onchange={(e: Event) => toggle(g.id, (e.currentTarget as HTMLInputElement).checked)}
			/>
		{/each}
	</div>
{/if}
