<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { Badge, Input, ListGroup, ListGroupItem } from '@sveltestrap/sveltestrap';
	import { appsApi, type UserRef } from '#lib/api/apps';

	let {
		selected = $bindable(),
		disabled = false,
		id = 'user-picker'
	}: { selected: UserRef[]; disabled?: boolean; id?: string } = $props();

	let query = $state('');
	let results = $state<UserRef[]>([]);
	let timer: ReturnType<typeof setTimeout> | undefined;

	const label = (u: UserRef) => u.display_name || u.email;

	function onInput() {
		clearTimeout(timer);
		const q = query.trim();
		if (q.length < 2) {
			results = [];
			return;
		}
		timer = setTimeout(async () => {
			try {
				const found = await appsApi.lookupUsers(q);
				results = found.filter((u) => !selected.some((s) => s.sub === u.sub));
			} catch {
				results = [];
			}
		}, 250);
	}

	function add(u: UserRef) {
		selected = [...selected, u];
		results = [];
		query = '';
	}

	function remove(sub: string) {
		selected = selected.filter((u) => u.sub !== sub);
	}
</script>

<div class="d-flex flex-wrap gap-2 mb-2">
	{#each selected as u (u.sub)}
		<Badge color="secondary" class="d-inline-flex align-items-center gap-2 fs-6 fw-normal">
			<span>{label(u)}</span>
			{#if !disabled}
				<button
					type="button"
					class="btn-close btn-close-white btn-sm"
					aria-label={$_('apps.picker.remove', { values: { name: label(u) } })}
					onclick={() => remove(u.sub)}
				></button>
			{/if}
		</Badge>
	{:else}
		<span class="text-muted small">{$_('apps.picker.none')}</span>
	{/each}
</div>

{#if !disabled}
	<Input
		{id}
		type="search"
		bind:value={query}
		oninput={onInput}
		autocomplete="off"
		placeholder={$_('apps.picker.search_placeholder')}
		aria-label={$_('apps.picker.search_label')}
	/>
	{#if results.length}
		<ListGroup class="mt-1">
			{#each results as u (u.sub)}
				<ListGroupItem tag="button" action type="button" onclick={() => add(u)}>
					<span class="fw-semibold">{u.display_name || u.email}</span>
					{#if u.display_name}<span class="text-muted ms-2 small">{u.email}</span>{/if}
				</ListGroupItem>
			{/each}
		</ListGroup>
	{:else if query.trim().length >= 2}
		<div class="form-text">{$_('apps.picker.no_results')}</div>
	{:else}
		<div class="form-text">{$_('apps.picker.min_chars')}</div>
	{/if}
{/if}
