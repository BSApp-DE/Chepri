/**
 * Minimal WebAuthn helper on top of the native `navigator.credentials` API.
 * allauth headless exchanges the WebAuthn JSON format (base64url-encoded binaries),
 * so no extra dependency is needed; the browser's own JSON helpers are used when
 * available, with a small base64url fallback for older browsers.
 */

export function webauthnSupported(): boolean {
	return typeof window !== 'undefined' && !!window.PublicKeyCredential && !!navigator.credentials;
}

export async function conditionalUiSupported(): Promise<boolean> {
	if (!webauthnSupported()) return false;
	try {
		return (await PublicKeyCredential.isConditionalMediationAvailable?.()) === true;
	} catch {
		return false;
	}
}

function b64urlToBuf(s: string): ArrayBuffer {
	const pad = '='.repeat((4 - (s.length % 4)) % 4);
	const bin = atob(s.replace(/-/g, '+').replace(/_/g, '/') + pad);
	const out = new Uint8Array(bin.length);
	for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
	return out.buffer;
}

function bufToB64url(buf: ArrayBuffer | null): string | undefined {
	if (!buf) return undefined;
	let bin = '';
	for (const b of new Uint8Array(buf)) bin += String.fromCharCode(b);
	return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

interface RequestOptionsJSON {
	challenge: string;
	allowCredentials?: { id: string; type: string; transports?: string[] }[];
	[key: string]: unknown;
}

function parseRequestOptions(json: RequestOptionsJSON): PublicKeyCredentialRequestOptions {
	if (typeof PublicKeyCredential.parseRequestOptionsFromJSON === 'function') {
		return PublicKeyCredential.parseRequestOptionsFromJSON(
			json as unknown as PublicKeyCredentialRequestOptionsJSON
		);
	}
	return {
		...(json as object),
		challenge: b64urlToBuf(json.challenge),
		allowCredentials: json.allowCredentials?.map((c) => ({
			...c,
			id: b64urlToBuf(c.id)
		}))
	} as PublicKeyCredentialRequestOptions;
}

function credentialToJSON(cred: PublicKeyCredential): unknown {
	if (typeof cred.toJSON === 'function') return cred.toJSON();
	const r = cred.response as AuthenticatorAssertionResponse;
	return {
		type: cred.type,
		id: cred.id,
		rawId: bufToB64url(cred.rawId),
		authenticatorAttachment: cred.authenticatorAttachment,
		clientExtensionResults: cred.getClientExtensionResults(),
		response: {
			clientDataJSON: bufToB64url(r.clientDataJSON),
			authenticatorData: bufToB64url(r.authenticatorData),
			signature: bufToB64url(r.signature),
			userHandle: bufToB64url(r.userHandle)
		}
	};
}

/**
 * Run a WebAuthn assertion with options as delivered by allauth
 * (`data.request_options`, i.e. `{ publicKey: {...} }`).
 * Returns the credential JSON, or `null` if the user cancelled / the request was aborted.
 */
export async function getAssertion(
	requestOptions: unknown,
	opts: { conditional?: boolean; signal?: AbortSignal } = {}
): Promise<unknown | null> {
	const json = (requestOptions as { publicKey?: RequestOptionsJSON })?.publicKey;
	if (!json) throw new Error('Invalid WebAuthn options');
	try {
		const cred = (await navigator.credentials.get({
			publicKey: parseRequestOptions(json),
			mediation: opts.conditional ? 'conditional' : undefined,
			signal: opts.signal
		})) as PublicKeyCredential | null;
		return cred ? credentialToJSON(cred) : null;
	} catch (e) {
		if (e instanceof DOMException && (e.name === 'NotAllowedError' || e.name === 'AbortError')) {
			return null;
		}
		throw e;
	}
}

interface CreationOptionsJSON {
	challenge: string;
	user: { id: string; [key: string]: unknown };
	excludeCredentials?: { id: string; type: string; transports?: string[] }[];
	[key: string]: unknown;
}

function parseCreationOptions(json: CreationOptionsJSON): PublicKeyCredentialCreationOptions {
	if (typeof PublicKeyCredential.parseCreationOptionsFromJSON === 'function') {
		return PublicKeyCredential.parseCreationOptionsFromJSON(
			json as unknown as PublicKeyCredentialCreationOptionsJSON
		);
	}
	return {
		...(json as object),
		challenge: b64urlToBuf(json.challenge),
		user: { ...json.user, id: b64urlToBuf(json.user.id) },
		excludeCredentials: json.excludeCredentials?.map((c) => ({ ...c, id: b64urlToBuf(c.id) }))
	} as PublicKeyCredentialCreationOptions;
}

function attestationToJSON(cred: PublicKeyCredential): unknown {
	if (typeof cred.toJSON === 'function') return cred.toJSON();
	const r = cred.response as AuthenticatorAttestationResponse;
	return {
		type: cred.type,
		id: cred.id,
		rawId: bufToB64url(cred.rawId),
		authenticatorAttachment: cred.authenticatorAttachment,
		clientExtensionResults: cred.getClientExtensionResults(),
		response: {
			clientDataJSON: bufToB64url(r.clientDataJSON),
			attestationObject: bufToB64url(r.attestationObject),
			transports: r.getTransports?.() ?? []
		}
	};
}

/**
 * Create a new passkey with options as delivered by allauth
 * (`data.creation_options`, i.e. `{ publicKey: {...} }`).
 * Returns the credential JSON, or `null` if the user cancelled.
 */
export async function createCredential(creationOptions: unknown): Promise<unknown | null> {
	const json = (creationOptions as { publicKey?: CreationOptionsJSON })?.publicKey;
	if (!json) throw new Error('Invalid WebAuthn options');
	try {
		const cred = (await navigator.credentials.create({
			publicKey: parseCreationOptions(json)
		})) as PublicKeyCredential | null;
		return cred ? attestationToJSON(cred) : null;
	} catch (e) {
		if (e instanceof DOMException && (e.name === 'NotAllowedError' || e.name === 'AbortError')) {
			return null;
		}
		throw e;
	}
}
