<script lang="ts">
	import { _ } from 'svelte-i18n';
	import { onMount } from 'svelte';
	import { Alert, Button, Spinner } from '@sveltestrap/sveltestrap';

	interface Props {
		file: File;
		busy?: boolean;
		/** Called with the cropped square image (WebP/PNG, metadata-free). */
		onconfirm: (blob: Blob) => void;
		oncancel: () => void;
	}

	let { file, busy = false, onconfirm, oncancel }: Props = $props();

	const VIEW = 256; // viewport edge in CSS px
	const OUT = 512; // exported edge in px
	const MAX_ZOOM = 4;

	let canvas: HTMLCanvasElement | undefined = $state();
	let img = $state.raw<ImageBitmap | null>(null);
	let loadError = $state(false);
	let zoom = $state(1);
	let ox = $state(0);
	let oy = $state(0);
	let drag: { x: number; y: number; ox: number; oy: number } | null = null;

	const cover = $derived(img ? Math.max(VIEW / img.width, VIEW / img.height) : 1);
	const scale = $derived(cover * zoom);

	function clamp() {
		if (!img) return;
		ox = Math.min(0, Math.max(VIEW - img.width * scale, ox));
		oy = Math.min(0, Math.max(VIEW - img.height * scale, oy));
	}

	function setZoom(next: number) {
		if (!img) return;
		const z = Math.min(MAX_ZOOM, Math.max(1, next));
		// keep the viewport centre fixed while zooming
		const cx = (VIEW / 2 - ox) / scale;
		const cy = (VIEW / 2 - oy) / scale;
		zoom = z;
		const s = cover * z;
		ox = VIEW / 2 - cx * s;
		oy = VIEW / 2 - cy * s;
		clamp();
	}

	onMount(() => {
		let disposed = false;
		// No blob: URL: the production CSP (img-src 'self' data:) would block it.
		createImageBitmap(file).then(
			(bitmap) => {
				if (disposed) return bitmap.close();
				// centre the image, covering the whole viewport (no empty border)
				const s = Math.max(VIEW / bitmap.width, VIEW / bitmap.height);
				ox = (VIEW - bitmap.width * s) / 2;
				oy = (VIEW - bitmap.height * s) / 2;
				img = bitmap;
			},
			() => (loadError = true)
		);
		return () => {
			disposed = true;
			img?.close();
		};
	});

	function draw(target: HTMLCanvasElement, factor: number) {
		const ctx = target.getContext('2d');
		if (!ctx || !img) return;
		ctx.clearRect(0, 0, target.width, target.height);
		ctx.imageSmoothingQuality = 'high';
		ctx.drawImage(
			img,
			ox * factor,
			oy * factor,
			img.width * scale * factor,
			img.height * scale * factor
		);
	}

	$effect(() => {
		if (canvas && img) draw(canvas, 1);
	});

	function onPointerDown(e: PointerEvent) {
		drag = { x: e.clientX, y: e.clientY, ox, oy };
		(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
	}

	function onPointerMove(e: PointerEvent) {
		if (!drag) return;
		ox = drag.ox + e.clientX - drag.x;
		oy = drag.oy + e.clientY - drag.y;
		clamp();
	}

	function onWheel(e: WheelEvent) {
		e.preventDefault();
		setZoom(zoom * (e.deltaY < 0 ? 1.08 : 1 / 1.08));
	}

	function onKey(e: KeyboardEvent) {
		const step = 8;
		const moves: Record<string, [number, number]> = {
			ArrowLeft: [step, 0],
			ArrowRight: [-step, 0],
			ArrowUp: [0, step],
			ArrowDown: [0, -step]
		};
		const m = moves[e.key];
		if (!m) return;
		e.preventDefault();
		ox += m[0];
		oy += m[1];
		clamp();
	}

	function confirm() {
		const out = document.createElement('canvas');
		out.width = out.height = OUT;
		draw(out, OUT / VIEW);
		out.toBlob(
			(blob) => {
				if (blob) onconfirm(blob);
				else loadError = true;
			},
			'image/webp',
			0.92
		);
	}
</script>

{#if loadError}
	<Alert color="danger" class="py-2 small">{$_('profile.crop_error')}</Alert>
	<Button color="secondary" outline onclick={oncancel}>{$_('admin.cancel')}</Button>
{:else}
	<p class="text-muted small mb-2">{$_('profile.crop_hint')}</p>
	<div class="avatar-crop mx-auto mb-3" style="width: {VIEW}px; height: {VIEW}px">
		<canvas
			bind:this={canvas}
			width={VIEW}
			height={VIEW}
			tabindex="0"
			aria-label={$_('profile.crop_canvas_label')}
			onpointerdown={onPointerDown}
			onpointermove={onPointerMove}
			onpointerup={() => (drag = null)}
			onpointercancel={() => (drag = null)}
			onwheel={onWheel}
			onkeydown={onKey}
		></canvas>
		<div class="avatar-crop-mask"></div>
	</div>
	<label for="avatar-zoom" class="form-label small">{$_('profile.crop_zoom')}</label>
	<input
		id="avatar-zoom"
		type="range"
		class="form-range mb-3"
		min="1"
		max={MAX_ZOOM}
		step="0.01"
		value={zoom}
		oninput={(e) => setZoom(Number((e.currentTarget as HTMLInputElement).value))}
	/>
	<div class="d-flex gap-2 flex-wrap">
		<Button color="primary" disabled={!img || busy} onclick={confirm}>
			{#if busy}<Spinner size="sm" class="me-2" />{/if}{$_('profile.crop_apply')}
		</Button>
		<Button color="secondary" outline disabled={busy} onclick={oncancel}>
			{$_('admin.cancel')}
		</Button>
	</div>
{/if}

<style>
	/* Pointer-driven canvas + circular mask cannot be expressed with Bootstrap utilities. */
	.avatar-crop {
		position: relative;
		overflow: hidden;
		border-radius: var(--bs-border-radius);
		background: var(--bs-secondary-bg);
	}
	.avatar-crop canvas {
		display: block;
		touch-action: none;
		cursor: grab;
	}
	.avatar-crop-mask {
		position: absolute;
		inset: 0;
		border-radius: 50%;
		box-shadow: 0 0 0 999px rgb(0 0 0 / 55%);
		border: 2px solid rgb(255 255 255 / 80%);
		pointer-events: none;
	}
</style>
