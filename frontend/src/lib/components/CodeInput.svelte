<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import { FormGroup } from '@sveltestrap/sveltestrap';

	interface Props {
		id: string;
		label: string;
		/** Number of boxes. */
		length: number;
		/** Visual separator after every `groupSize` boxes (0 = none). */
		groupSize?: number;
		/** `numeric` = digits only, `alpha` = letters only (shown uppercase). */
		mode?: 'numeric' | 'alpha';
		/** Concatenated code without separator. */
		value?: string;
		autofocus?: boolean;
	}

	let {
		id,
		label,
		length,
		groupSize = 0,
		mode = 'numeric',
		value = $bindable(''),
		autofocus = false
	}: Props = $props();

	let chars = $state<string[]>([]);
	let boxes: HTMLInputElement[] = [];

	function clean(text: string): string[] {
		const re = mode === 'numeric' ? /[0-9]/ : /[a-z]/i;
		return [...text].filter((c) => re.test(c)).map((c) => (mode === 'alpha' ? c.toUpperCase() : c));
	}

	// Keep the boxes in sync when the parent changes/clears `value`.
	$effect(() => {
		if (value !== chars.join('')) {
			const next = clean(value).slice(0, length);
			chars = Array.from({ length }, (_, i) => next[i] ?? '');
		}
	});

	onMount(() => {
		if (autofocus) boxes[0]?.focus();
	});

	function commit() {
		value = chars.join('');
	}

	function fill(from: number, text: string) {
		const incoming = clean(text);
		if (incoming.length === 0) return false;
		const next = [...chars];
		let i = from;
		for (const c of incoming) {
			if (i >= length) break;
			next[i++] = c;
		}
		chars = next;
		commit();
		boxes[Math.min(i, length - 1)]?.focus();
		return true;
	}

	function oninput(e: Event, i: number) {
		const el = e.target as HTMLInputElement;
		if (!fill(i, el.value)) {
			chars[i] = '';
			commit();
		}
		el.value = chars[i] ?? '';
	}

	function onkeydown(e: KeyboardEvent, i: number) {
		if (e.key === 'Backspace' && !chars[i] && i > 0) {
			e.preventDefault();
			chars[i - 1] = '';
			commit();
			boxes[i - 1]?.focus();
		} else if (e.key === 'ArrowLeft' && i > 0) {
			e.preventDefault();
			boxes[i - 1]?.focus();
		} else if (e.key === 'ArrowRight' && i < length - 1) {
			e.preventDefault();
			boxes[i + 1]?.focus();
		}
	}

	function onpaste(e: ClipboardEvent) {
		e.preventDefault();
		chars = Array(length).fill('');
		fill(0, e.clipboardData?.getData('text') ?? '');
	}
</script>

<FormGroup>
	<span id="{id}-label" class="form-label d-block">{label}</span>
	<div
		role="group"
		aria-labelledby="{id}-label"
		class="d-flex justify-content-center align-items-center gap-1"
	>
		{#each Array.from({ length }, (_, i) => i) as i (i)}
			{#if groupSize > 0 && i > 0 && i % groupSize === 0}
				<span class="text-muted px-1" aria-hidden="true">–</span>
			{/if}
			<input
				id={i === 0 ? id : `${id}-${i}`}
				bind:this={boxes[i]}
				type="text"
				inputmode={mode === 'numeric' ? 'numeric' : 'text'}
				autocomplete={i === 0 ? 'one-time-code' : 'off'}
				autocapitalize="characters"
				spellcheck="false"
				required
				class="form-control text-center px-0 fw-semibold code-box"
				aria-label={$_('code.box_label', { values: { index: i + 1, total: length } })}
				value={chars[i] ?? ''}
				oninput={(e) => oninput(e, i)}
				onkeydown={(e) => onkeydown(e, i)}
				{onpaste}
				onfocus={(e) => (e.target as HTMLInputElement).select()}
			/>
		{/each}
	</div>
</FormGroup>

<style>
	/* Class instead of a style attribute: the production CSP blocks inline styles. */
	.code-box {
		width: 2.4rem;
		max-width: 12%;
	}
</style>
