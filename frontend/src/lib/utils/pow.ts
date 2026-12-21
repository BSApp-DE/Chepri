import type { Challenge, Solution } from 'altcha/lib';
import { signupApi } from '#lib/api/signup';

/**
 * Bot protection fields for an allauth signup request (Issue #42): a solved proof-of-work
 * payload (`altcha`) and the honeypot (`website`, must stay empty for humans).
 */
export interface SignupProtection {
	altcha: string;
	website: string;
}

/**
 * ALTCHA v2 payload as the server expects it: base64(JSON `{challenge, solution}`). The challenge
 * is sent back unchanged (its parameters are HMAC-signed); `codeChallenge` is not part of it.
 */
export function encodePayload(challenge: Challenge, solution: Solution): string {
	// eslint-disable-next-line @typescript-eslint/no-unused-vars
	const { codeChallenge, ...signed } = challenge;
	return btoa(JSON.stringify({ challenge: signed, solution }));
}

async function solveInWorker(challenge: Challenge): Promise<Solution | null> {
	const worker = new Worker(new URL('./pow.worker.ts', import.meta.url), { type: 'module' });
	try {
		return await new Promise<Solution | null>((resolve, reject) => {
			worker.onmessage = (e: MessageEvent<{ solution: Solution | null }>) =>
				resolve(e.data.solution);
			worker.onerror = () => reject(new Error('pow_worker'));
			worker.postMessage(challenge);
		});
	} finally {
		worker.terminate();
	}
}

async function solveInline(challenge: Challenge): Promise<Solution | null> {
	const { pbkdf2, solveChallenge } = await import('altcha/lib');
	return solveChallenge({ challenge, deriveKey: pbkdf2.deriveKey, timeout: 60_000 });
}

/** Fetch a challenge and solve it (web worker, main thread as fallback). Throws on failure. */
export async function solveSignupChallenge(): Promise<string> {
	const challenge = await signupApi.challenge();
	let solution: Solution | null;
	try {
		solution =
			typeof Worker === 'undefined' ? await solveInline(challenge) : await solveInWorker(challenge);
	} catch {
		solution = await solveInline(challenge);
	}
	if (!solution) throw new Error('pow_failed');
	return encodePayload(challenge, solution);
}

/** Protection fields for the signup body; `honeypot` is the value of the hidden field. */
export async function signupProtection(honeypot: string): Promise<SignupProtection> {
	return { altcha: await solveSignupChallenge(), website: honeypot };
}
