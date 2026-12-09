import { browser } from '$app/env';

export type ThemeChoice = 'light' | 'dark' | 'system';

const KEY = 'theme';

function readChoice(): ThemeChoice {
	if (!browser) return 'system';
	const v = localStorage.getItem(KEY);
	return v === 'light' || v === 'dark' ? v : 'system';
}

class ThemeStore {
	choice = $state<ThemeChoice>('system');
	private media: MediaQueryList | null = null;

	init() {
		if (!browser || this.media) return;
		this.choice = readChoice();
		this.media = matchMedia('(prefers-color-scheme: dark)');
		this.media.addEventListener('change', () => this.apply());
		this.apply();
	}

	set(choice: ThemeChoice) {
		this.choice = choice;
		if (browser) {
			if (choice === 'system') localStorage.removeItem(KEY);
			else localStorage.setItem(KEY, choice);
		}
		this.apply();
	}

	private apply() {
		if (!browser) return;
		const dark =
			this.choice === 'dark' ||
			(this.choice === 'system' && matchMedia('(prefers-color-scheme: dark)').matches);
		document.documentElement.setAttribute('data-bs-theme', dark ? 'dark' : 'light');
	}
}

export const theme = new ThemeStore();
