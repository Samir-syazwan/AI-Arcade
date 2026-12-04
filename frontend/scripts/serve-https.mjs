// Serve the built Nuxt app over HTTPS, and redirect plain HTTP to it (brief 4.4, Nuxt HTTPS option).
//
//   node scripts/serve-https.mjs
//
// Settings (environment):
//   ARCADE_TLS_CERT   PEM file with the server certificate chain   (default ../runtime/certs/localhost.pem)
//   ARCADE_TLS_KEY    PEM file with its private key                (default ../runtime/certs/localhost-key.pem)
//   PORT / HOST       HTTPS listener                               (default 3100 on localhost)
//   ARCADE_HTTP_PORT  plain-HTTP listener that only redirects      (default 3180; 0 = off)
//
// Make the certificate first:  python scripts/make_dev_cert.py   (from the repository root)
import { readFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const certFile = process.env.ARCADE_TLS_CERT ?? resolve(here, '../../runtime/certs/localhost.pem')
const keyFile = process.env.ARCADE_TLS_KEY ?? resolve(here, '../../runtime/certs/localhost-key.pem')

let cert, key
try {
  cert = readFileSync(certFile, 'utf8')
  key = readFileSync(keyFile, 'utf8')
} catch {
  console.error(`No TLS certificate at ${certFile}. Run: python scripts/make_dev_cert.py (from the repository root).`)
  process.exit(1)
}

process.env.NITRO_SSL_CERT = cert
process.env.NITRO_SSL_KEY = key
process.env.PORT ??= '3100'
process.env.HOST ??= 'localhost'

// Plain HTTP: answer every request with a permanent redirect to the same path over HTTPS. Nothing else.
const httpPort = Number(process.env.ARCADE_HTTP_PORT ?? 3180)
if (httpPort > 0) {
  const httpsPort = process.env.PORT
  createServer((req, res) => {
    const host = (req.headers.host ?? 'localhost').replace(/:\d+$/, '')
    const safeHost = /^[a-z0-9.-]+$|^\[[0-9a-f:]+\]$/i.test(host) ? host : 'localhost'
    const path = (req.url ?? '/').startsWith('/') ? req.url : '/'
    res.writeHead(308, { Location: `https://${safeHost}:${httpsPort}${path}`, 'Cache-Control': 'no-store', 'Content-Length': '0' })
    res.end()
  }).listen(httpPort, process.env.HOST, () => {
    console.log(`Redirecting http://${process.env.HOST}:${httpPort} -> https://${process.env.HOST}:${httpsPort}`)
  })
}

await import(pathToFileURL(resolve(here, '../.output/server/index.mjs')).href)
