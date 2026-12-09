import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

export default defineConfig({
	plugins: [
		sveltekit({
			compilerOptions: {
				runes: ({ filename }) =>
					filename.split(/[/\\]/).includes('node_modules') ? undefined : true
			},
			adapter: adapter({
				fallback: 'index.html'
			})
		})
	],
	server: {
		host: true,
		proxy: {
			'/api': 'http://localhost:8000',
			// OIDC-Provider: Discovery/JWKS und Authorize/Token/Userinfo/Logout (für Test-Apps im DEV)
			// changeOrigin: false → Django sieht Host localhost:5173 und leitet den Issuer daraus ab
			'/.well-known': { target: 'http://localhost:8000', changeOrigin: false },
			'/identity': { target: 'http://localhost:8000', changeOrigin: false },
			// CSS der server-gerenderten Consent-/Logout-/Fehlerseiten (oidc/static/oidc/idp.css)
			'/static': { target: 'http://localhost:8000', changeOrigin: false }
		}
	}
});
