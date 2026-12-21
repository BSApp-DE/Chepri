/// <reference lib="webworker" />
// Solves the signup proof of work off the main thread. Bundled by Vite as a separate file from
// our own origin: allowed by the CSP (`'self'`), no blob: workers, no inline code (Issue #42).
import { pbkdf2, solveChallenge, type Challenge } from 'altcha/lib';

const TIMEOUT_MS = 60_000;

self.onmessage = async (event: MessageEvent<Challenge>) => {
	try {
		const solution = await solveChallenge({
			challenge: event.data,
			deriveKey: pbkdf2.deriveKey,
			timeout: TIMEOUT_MS
		});
		self.postMessage({ solution });
	} catch {
		self.postMessage({ solution: null });
	}
};
