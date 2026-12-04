<script lang="ts">
	import { _, locale } from 'svelte-i18n';
	import { Table, Badge, Button, Icon } from '@sveltestrap/sveltestrap';
	import type { SessionInfo } from '#lib/api/sessions';
	import { parseUserAgent } from '#lib/utils/userAgent';
	import { formatDateTime } from '#lib/utils/format';

	let {
		sessions,
		onrevoke,
		showCurrent = true
	}: {
		sessions: SessionInfo[];
		onrevoke: (s: SessionInfo) => void;
		showCurrent?: boolean;
	} = $props();

	function device(ua: string): string {
		const { browser, os } = parseUserAgent(ua);
		if (!browser && !os) return $_('sessions.unknown_device');
		return [browser, os].filter(Boolean).join(' · ');
	}
</script>

<Table responsive hover class="align-middle">
	<thead>
		<tr>
			<th>{$_('sessions.device')}</th>
			<th>{$_('sessions.ip')}</th>
			<th>{$_('sessions.last_activity')}</th>
			<th></th>
		</tr>
	</thead>
	<tbody>
		{#each sessions as s (s.id)}
			<tr>
				<td>
					<Icon name="laptop" class="me-2" />{device(s.user_agent)}
					{#if showCurrent && s.is_current}<Badge color="success" class="ms-2">
							{$_('sessions.this_device')}
						</Badge>{/if}
				</td>
				<td class="text-nowrap">{s.ip}</td>
				<td class="text-nowrap">{formatDateTime(s.last_seen_at ?? s.created_at, $locale)}</td>
				<td class="text-end">
					{#if !showCurrent || !s.is_current}
						<Button color="outline-danger" size="sm" onclick={() => onrevoke(s)}>
							{$_('sessions.revoke')}
						</Button>
					{/if}
				</td>
			</tr>
		{/each}
	</tbody>
</Table>
