/** Date/time for display. Accepts ISO strings or Unix seconds (allauth). */
export function formatDateTime(value: string | number | null | undefined, loc?: string | null) {
	if (value === null || value === undefined || value === '') return '—';
	const date = typeof value === 'number' ? new Date(value * 1000) : new Date(value);
	if (Number.isNaN(date.getTime())) return '—';
	return date.toLocaleString(loc ?? undefined, { dateStyle: 'medium', timeStyle: 'short' });
}
