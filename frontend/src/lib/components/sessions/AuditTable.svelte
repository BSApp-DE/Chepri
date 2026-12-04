<script lang="ts">
	import { _, locale } from 'svelte-i18n';
	import { Table, Button } from '@sveltestrap/sveltestrap';
	import type { AuditEvent } from '#lib/api/sessions';
	import { formatDateTime } from '#lib/utils/format';

	let {
		items,
		total,
		page,
		pageSize,
		showUsers = false,
		onpage
	}: {
		items: AuditEvent[];
		total: number;
		page: number;
		pageSize: number;
		showUsers?: boolean;
		onpage: (p: number) => void;
	} = $props();

	const pages = $derived(Math.max(1, Math.ceil(total / pageSize)));

	function name(u: AuditEvent['actor']): string {
		return u ? (u.email ?? u.display_name ?? u.sub) : '—';
	}
	function eventLabel(type: string): string {
		const key = `events.${type}`;
		return $_(key, { default: type });
	}
</script>

<Table responsive hover size="sm" class="align-middle">
	<thead>
		<tr>
			<th>{$_('activity.time')}</th>
			<th>{$_('activity.event')}</th>
			{#if showUsers}<th>{$_('activity.subject')}</th><th>{$_('activity.actor')}</th>{/if}
			<th>{$_('activity.app')}</th>
			<th>{$_('activity.ip')}</th>
		</tr>
	</thead>
	<tbody>
		{#each items as e (e.id)}
			<tr>
				<td class="text-nowrap">{formatDateTime(e.timestamp, $locale)}</td>
				<td>{eventLabel(e.event_type)}</td>
				{#if showUsers}<td>{name(e.subject)}</td><td>{name(e.actor)}</td>{/if}
				<td>{e.client?.name ?? '—'}</td>
				<td class="text-nowrap">{e.ip ?? '—'}</td>
			</tr>
		{/each}
	</tbody>
</Table>

{#if pages > 1}
	<div class="d-flex justify-content-center align-items-center gap-2">
		<Button
			size="sm"
			color="outline-secondary"
			disabled={page <= 1}
			onclick={() => onpage(page - 1)}
			aria-label={$_('admin.prev')}
		>
			<i class="bi bi-chevron-left"></i>
		</Button>
		<span class="small">{$_('admin.page_of', { values: { page, pages } })}</span>
		<Button
			size="sm"
			color="outline-secondary"
			disabled={page >= pages}
			onclick={() => onpage(page + 1)}
			aria-label={$_('admin.next')}
		>
			<i class="bi bi-chevron-right"></i>
		</Button>
	</div>
{/if}
