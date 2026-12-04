<script lang="ts">
	import { _, locale } from 'svelte-i18n';
	import { Table, Button, Icon } from '@sveltestrap/sveltestrap';
	import type { Grant } from '#lib/api/sessions';
	import { formatDateTime } from '#lib/utils/format';

	let { grants, onrevoke }: { grants: Grant[]; onrevoke: (g: Grant) => void } = $props();
</script>

<Table responsive hover class="align-middle">
	<thead>
		<tr>
			<th>{$_('grants.app')}</th>
			<th>{$_('grants.granted_at')}</th>
			<th>{$_('grants.last_used')}</th>
			<th></th>
		</tr>
	</thead>
	<tbody>
		{#each grants as g (g.client_id)}
			<tr>
				<td>
					{#if g.logo_url}
						<img src={g.logo_url} alt="" width="24" height="24" class="me-2 rounded" />
					{:else}
						<Icon name="app" class="me-2" />
					{/if}{g.name}
				</td>
				<td class="text-nowrap">{formatDateTime(g.granted_at, $locale)}</td>
				<td class="text-nowrap">{formatDateTime(g.last_used_at, $locale)}</td>
				<td class="text-end">
					<Button color="outline-danger" size="sm" onclick={() => onrevoke(g)}>
						{$_('grants.revoke')}
					</Button>
				</td>
			</tr>
		{/each}
	</tbody>
</Table>
