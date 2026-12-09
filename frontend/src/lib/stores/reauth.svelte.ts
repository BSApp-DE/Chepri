import type { AuthResult, Flow } from '#lib/api/allauth';

/**
 * Re-authentication coordinator. `guarded(action)` runs an allauth call; if allauth answers
 * "reauthentication required" it opens the modal (`ReauthModal.svelte`), waits for the user
 * and retries the action once.
 */
class ReauthStore {
	open = $state(false);
	flows = $state<Flow[]>([]);
	private resolver: ((ok: boolean) => void) | null = null;

	get canPassword() {
		return this.flows.some((f) => f.id === 'reauthenticate');
	}

	/** Authenticator types usable for re-authentication (totp, recovery_codes, webauthn). */
	get mfaTypes(): string[] {
		return this.flows.find((f) => f.id === 'mfa_reauthenticate')?.types ?? [];
	}

	async guarded<D>(action: () => Promise<AuthResult<D>>): Promise<AuthResult<D>> {
		const first = await action();
		if (first.kind !== 'reauth_required') return first;
		this.flows = first.flows;
		this.open = true;
		const ok = await new Promise<boolean>((resolve) => (this.resolver = resolve));
		return ok ? action() : { kind: 'cancelled' };
	}

	finish(ok: boolean) {
		this.open = false;
		this.resolver?.(ok);
		this.resolver = null;
	}
}

export const reauth = new ReauthStore();
