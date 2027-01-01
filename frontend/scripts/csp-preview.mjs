// Serve the production build (dist/) with production's Content-Security-Policy, to check a
// policy change before it ships. `npm run dev` can't: Vite injects inline scripts there.
//
//   npm run build && node scripts/csp-preview.mjs
//   open http://<slug>.tessera.localhost:4173 (backend on :8000), then watch the console
//   or http://tessera.localhost:4173 for the public site's prerendered pages
//
// The policy is read from infra/prod/edge.tf, so this always tests what CloudFront sends. Like
// CloudFront's functions there, the public site gets its prerendered pages and every other host
// gets the app shell with X-Robots-Tag: noindex.
import { readFileSync, existsSync, statSync } from 'node:fs'
import { createServer, request } from 'node:http'
import { extname, join, normalize } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('.', import.meta.url))
const dist = join(here, '..', 'dist')
const edge = readFileSync(join(here, '..', '..', 'infra', 'prod', 'edge.tf'), 'utf8')
const block = edge.match(/content_security_policy = join\("; ", \[([\s\S]*?)\]\)/)
if (!block) throw new Error('No content_security_policy local found in infra/prod/edge.tf')
const csp = [...block[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]).join('; ')

const PORT = Number(process.env.PORT ?? 4173)
const BASE = process.env.VITE_BASE_DOMAIN ?? 'tessera.localhost'
const PAGES = JSON.parse(readFileSync(join(here, '..', 'src', 'lib', 'seoPages.json'), 'utf8')).map((p) => p.path)
const API = new URL(process.env.TESSERA_API_URL ?? 'http://localhost:8000')
const TYPES = {
  '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2', '.json': 'application/json', '.png': 'image/png',
}

createServer((req, res) => {
  if (req.url.startsWith('/api')) {
    // Like CloudFront → ALB: keep the Host header, which is how the backend picks the company.
    const upstream = request(
      { hostname: API.hostname, port: API.port, path: req.url, method: req.method, headers: req.headers },
      (r) => { res.writeHead(r.statusCode, r.headers); r.pipe(res) },
    )
    upstream.on('error', () => { res.writeHead(502); res.end('backend not running') })
    req.pipe(upstream)
    return
  }
  const host = (req.headers.host ?? '').split(':')[0].toLowerCase()
  let path = normalize(decodeURIComponent(req.url.split('?')[0])).replace(/^(\.\.[/\\])+/, '')
  if (path.length > 1 && path.endsWith('/')) path = path.slice(0, -1)
  if (host === BASE && PAGES.includes(path)) path = join('prerendered', path, 'index.html')
  let file = join(dist, path)
  if (!file.startsWith(dist) || !existsSync(file) || statSync(file).isDirectory()) file = join(dist, 'index.html')
  const headers = { 'Content-Type': TYPES[extname(file)] ?? 'application/octet-stream', 'Content-Security-Policy': csp }
  if (host !== BASE) headers['X-Robots-Tag'] = 'noindex, nofollow'
  res.writeHead(200, headers)
  res.end(readFileSync(file))
}).listen(PORT, () => console.log(`CSP preview on :${PORT}\n${csp}`))
