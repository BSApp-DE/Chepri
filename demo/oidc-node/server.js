// Minimale OIDC-Demo-App für Chepri (nur Testzwecke, kein Produktionscode).
// Zeigt: Authorization Code + PKCE S256, ID-Token-Claims, Userinfo, Refresh,
// RP-Initiated Logout und Back-Channel Logout.
import http from 'node:http';
import crypto from 'node:crypto';
import * as client from 'openid-client';
import { createRemoteJWKSet, jwtVerify, decodeProtectedHeader } from 'jose';

const ISSUER = process.env.OIDC_ISSUER ?? 'http://localhost:8000';
const CLIENT_ID = process.env.OIDC_CLIENT_ID;
const CLIENT_SECRET = process.env.OIDC_CLIENT_SECRET || undefined;
const PORT = Number(process.env.PORT ?? 3000);
const BASE_URL = (process.env.BASE_URL ?? `http://localhost:${PORT}`).replace(/\/$/, '');
const SCOPE = process.env.OIDC_SCOPE ?? 'openid profile email groups roles offline_access';
const REDIRECT_URI = `${BASE_URL}/callback`;
const POST_LOGOUT_URI = `${BASE_URL}/`;
const INSECURE = new URL(ISSUER).protocol === 'http:';

if (!CLIENT_ID) {
	console.error('OIDC_CLIENT_ID fehlt (siehe .env.example).');
	process.exit(1);
}

let config; // openid-client Configuration (lazy, mit Retry)
async function getConfig() {
	config ??= await client.discovery(
		new URL(ISSUER),
		CLIENT_ID,
		CLIENT_SECRET,
		undefined,
		INSECURE ? { execute: [client.allowInsecureRequests] } : undefined
	);
	return config;
}

// ---- Sessions (nur im Speicher) -------------------------------------------
const sessions = new Map(); // demoSid -> { pending?, tokens?, claims?, idpSid?, sub? }
const COOKIE = 'demo_sid';

function parseCookies(req) {
	return Object.fromEntries(
		(req.headers.cookie ?? '')
			.split(';')
			.map((c) => c.trim().split('='))
			.filter(([k]) => k)
			.map(([k, ...v]) => [k, decodeURIComponent(v.join('='))])
	);
}
function getSession(req, res, create = false) {
	let id = parseCookies(req)[COOKIE];
	if ((!id || !sessions.has(id)) && create) {
		id = crypto.randomBytes(24).toString('hex');
		sessions.set(id, {});
		res.setHeader('Set-Cookie', `${COOKIE}=${id}; HttpOnly; SameSite=Lax; Path=/`);
	}
	return id && sessions.has(id) ? { id, data: sessions.get(id) } : null;
}

// ---- HTML ------------------------------------------------------------------
const esc = (s) =>
	String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const json = (o) => `<pre>${esc(JSON.stringify(o, null, 2))}</pre>`;
function page(res, body, status = 200) {
	res.writeHead(status, { 'Content-Type': 'text/html; charset=utf-8' });
	res.end(`<!doctype html><meta charset="utf-8"><title>Chepri OIDC Demo</title>
<style>body{font:15px system-ui;max-width:860px;margin:2rem auto;padding:0 1rem}
pre{background:#f4f4f5;padding:.8rem;border-radius:6px;overflow:auto}
a.b,button{display:inline-block;padding:.4rem .9rem;margin:0 .4rem .4rem 0;border:1px solid #888;border-radius:6px;background:#fff;color:#000;text-decoration:none;cursor:pointer;font:inherit}
.err{color:#b00020}</style>
<h1>Chepri OIDC Demo</h1>${body}`);
}
const redirect = (res, url) => (res.writeHead(302, { Location: url }), res.end());

// ---- Back-Channel Logout (OIDC Back-Channel Logout 1.0) --------------------
async function handleBackchannel(req, res) {
	const body = await new Promise((resolve) => {
		let b = '';
		req.on('data', (c) => (b += c));
		req.on('end', () => resolve(b));
	});
	const token = new URLSearchParams(body).get('logout_token');
	const fail = (msg) => {
		console.warn('[backchannel] abgelehnt:', msg);
		res.writeHead(400, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
		res.end(JSON.stringify({ error: 'invalid_request', error_description: msg }));
	};
	if (!token) return fail('logout_token fehlt');
	try {
		const cfg = await getConfig();
		const meta = cfg.serverMetadata();
		const header = decodeProtectedHeader(token);
		if (header.typ?.toLowerCase() !== 'logout+jwt') return fail(`typ=${header.typ}`);
		const jwks = createRemoteJWKSet(new URL(meta.jwks_uri));
		const { payload } = await jwtVerify(token, jwks, {
			issuer: meta.issuer,
			audience: CLIENT_ID,
			algorithms: ['RS256'],
			maxTokenAge: '5m'
		});
		if (!payload.events?.['http://schemas.openid.net/event/backchannel-logout'])
			return fail('events-Claim fehlt');
		if ('nonce' in payload) return fail('nonce darf nicht enthalten sein');
		if (!payload.sub && !payload.sid) return fail('weder sub noch sid');
		if (!payload.jti) return fail('jti fehlt');

		let ended = 0;
		for (const [id, s] of sessions) {
			const matches = payload.sid ? s.idpSid === payload.sid : s.sub === payload.sub;
			if (matches) (sessions.delete(id), ended++);
		}
		console.log(`[backchannel] OK sub=${payload.sub} sid=${payload.sid ?? '-'} → ${ended} Sitzung(en) beendet`);
		res.writeHead(204, { 'Cache-Control': 'no-store' });
		res.end();
	} catch (e) {
		fail(e.message);
	}
}

// ---- Routen ----------------------------------------------------------------
async function route(req, res) {
	const url = new URL(req.url, BASE_URL);

	if (req.method === 'POST' && url.pathname === '/backchannel-logout')
		return handleBackchannel(req, res);

	if (url.pathname === '/login') {
		const cfg = await getConfig();
		const s = getSession(req, res, true);
		const codeVerifier = client.randomPKCECodeVerifier();
		const state = client.randomState();
		const nonce = client.randomNonce();
		s.data.pending = { codeVerifier, state, nonce };
		const params = {
			redirect_uri: REDIRECT_URI,
			scope: SCOPE,
			code_challenge: await client.calculatePKCECodeChallenge(codeVerifier),
			code_challenge_method: 'S256',
			state,
			nonce
		};
		if (url.searchParams.get('prompt')) params.prompt = url.searchParams.get('prompt');
		return redirect(res, client.buildAuthorizationUrl(cfg, params).href);
	}

	if (url.pathname === '/callback') {
		const cfg = await getConfig();
		const s = getSession(req, res);
		if (!s?.data.pending) return page(res, '<p class="err">Keine laufende Anmeldung (Cookie/Session fehlt).</p><a class="b" href="/">Zurück</a>', 400);
		const { codeVerifier, state, nonce } = s.data.pending;
		delete s.data.pending;
		try {
			const tokens = await client.authorizationCodeGrant(cfg, new URL(req.url, BASE_URL), {
				pkceCodeVerifier: codeVerifier,
				expectedState: state,
				expectedNonce: nonce,
				idTokenExpected: true
			});
			const claims = tokens.claims();
			Object.assign(s.data, { tokens, claims, idpSid: claims.sid, sub: claims.sub });
			return redirect(res, '/');
		} catch (e) {
			return page(res, `<p class="err">Callback-Fehler: ${esc(e.message)}</p>${e.error ? json({ error: e.error, error_description: e.error_description }) : ''}<a class="b" href="/">Zurück</a>`, 400);
		}
	}

	if (url.pathname === '/userinfo') {
		const cfg = await getConfig();
		const s = getSession(req, res);
		if (!s?.data.tokens) return redirect(res, '/');
		try {
			const info = await client.fetchUserInfo(cfg, s.data.tokens.access_token, s.data.sub);
			return page(res, `<h2>Userinfo</h2>${json(info)}<a class="b" href="/">Zurück</a>`);
		} catch (e) {
			return page(res, `<p class="err">${esc(e.message)}</p><a class="b" href="/">Zurück</a>`, 502);
		}
	}

	if (url.pathname === '/refresh') {
		const cfg = await getConfig();
		const s = getSession(req, res);
		if (!s?.data.tokens?.refresh_token)
			return page(res, '<p class="err">Kein Refresh-Token (Scope offline_access?).</p><a class="b" href="/">Zurück</a>', 400);
		try {
			const t = await client.refreshTokenGrant(cfg, s.data.tokens.refresh_token);
			// Refresh-Tokens rotieren: den neuen merken (der alte ist nach dem Grace-Window ungültig)
			s.data.tokens = { ...s.data.tokens, ...t, refresh_token: t.refresh_token ?? s.data.tokens.refresh_token };
			return redirect(res, '/');
		} catch (e) {
			return page(res, `<p class="err">Refresh fehlgeschlagen: ${esc(e.message)}</p>${json({ error: e.error, error_description: e.error_description })}<a class="b" href="/">Zurück</a>`, 400);
		}
	}

	if (url.pathname === '/logout') {
		const cfg = await getConfig();
		const s = getSession(req, res);
		const idToken = s?.data.tokens?.id_token;
		if (s) sessions.delete(s.id);
		res.setHeader('Set-Cookie', `${COOKIE}=; Max-Age=0; Path=/`);
		if (!cfg.serverMetadata().end_session_endpoint) return redirect(res, '/');
		const end = client.buildEndSessionUrl(cfg, {
			post_logout_redirect_uri: POST_LOGOUT_URI,
			...(idToken ? { id_token_hint: idToken } : {})
		});
		return redirect(res, end.href);
	}

	if (url.pathname === '/') {
		const s = getSession(req, res);
		if (!s?.data.claims) {
			return page(res, `<p>Nicht angemeldet.</p>
<a class="b" href="/login">Mit Chepri anmelden</a><a class="b" href="/login?prompt=login">Neu anmelden (prompt=login)</a>
<p>Issuer: <code>${esc(ISSUER)}</code> · Client: <code>${esc(CLIENT_ID)}</code> · Redirect-URI: <code>${esc(REDIRECT_URI)}</code></p>
<p>Back-Channel-Logout-URI: <code>${esc(BASE_URL)}/backchannel-logout</code></p>`);
		}
		const t = s.data.tokens;
		const exp = t.expiresIn?.();
		return page(res, `<p>Angemeldet als <b>${esc(s.data.claims.name ?? s.data.claims.email ?? s.data.sub)}</b>
(sub <code>${esc(s.data.sub)}</code>, sid <code>${esc(s.data.idpSid ?? '-')}</code>)</p>
<a class="b" href="/userinfo">Userinfo</a><a class="b" href="/refresh">Token erneuern</a><a class="b" href="/logout">Abmelden (RP-Initiated)</a>
<h2>ID-Token-Claims</h2>${json(s.data.claims)}
<h2>Token-Antwort</h2>${json({ token_type: t.token_type, scope: t.scope, expires_in: exp, has_refresh_token: !!t.refresh_token, access_token_header: decodeProtectedHeader(t.access_token) })}`);
	}

	page(res, '<p>Nicht gefunden.</p>', 404);
}

http
	.createServer((req, res) =>
		route(req, res).catch((e) => {
			console.error(e);
			page(res, `<p class="err">${esc(e.message)}</p><p>Läuft Chepri unter <code>${esc(ISSUER)}</code>?</p>`, 500);
		})
	)
	.listen(PORT, () => {
		console.log(`Demo läuft auf ${BASE_URL}`);
		console.log(`Redirect-URI: ${REDIRECT_URI}`);
		console.log(`Back-Channel-Logout-URI: ${BASE_URL}/backchannel-logout`);
	});
