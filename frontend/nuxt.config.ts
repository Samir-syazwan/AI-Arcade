// AI Arcade: one Nuxt 4 app for the three games.
// The browser talks only to this app. server/api/[...path].ts forwards approved paths to the gateway.
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {}

export default defineNuxtConfig({
  compatibilityDate: '2026-12-01',
  // Single-page app: every page needs the player's session, which lives in an HttpOnly cookie
  // the browser sends to /api. Nothing private is rendered on the server.
  ssr: false,
  devtools: { enabled: false },
  // Optional: build somewhere else (e.g. while a launcher is serving .output). Unset = the usual .nuxt and .output.
  ...(env.ARCADE_BUILD_DIR ? { buildDir: env.ARCADE_BUILD_DIR } : {}),
  ...(env.ARCADE_OUTPUT_DIR ? { nitro: { output: { dir: env.ARCADE_OUTPUT_DIR } } } : {}),
  telemetry: false,
  css: ['~/assets/css/main.css'],
  devServer: { host: 'localhost', port: 3100 },
  runtimeConfig: {
    // Server-only (NUXT_GATEWAY_URL). Never sent to the browser.
    gatewayUrl: 'http://127.0.0.1:8300',
    gatewayTimeoutMs: 90000,
    // NUXT_TRUSTED_PROXIES: comma-separated IPs of our own HTTPS proxy (Caddy). Empty = trust no one.
    trustedProxies: '',
    public: {},
  },
  app: {
    head: {
      title: 'AI Arcade',
      htmlAttrs: { lang: 'en' },
      meta: [
        { name: 'viewport', content: 'width=device-width, initial-scale=1' },
        { name: 'description', content: 'Three AI games behind one sign-in.' },
        { name: 'referrer', content: 'no-referrer' },
      ],
    },
  },
  routeRules: {
    '/**': {
      headers: {
        'X-Content-Type-Options': 'nosniff',
        'X-Frame-Options': 'DENY',
        'Referrer-Policy': 'no-referrer',
        'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
        'Content-Security-Policy': "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'",
      },
    },
    '/api/**': { headers: { 'Cache-Control': 'no-store' } },
  },
})
