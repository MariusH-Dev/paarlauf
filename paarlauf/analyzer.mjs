// Private transport for the pinned agent-proxy audit functions supplied by analyzer.py.
import http from 'node:http'
import https from 'node:https'
import fs from 'node:fs'
import { randomBytes, randomUUID } from 'node:crypto'

const key = '/' + randomBytes(24).toString('hex')
const limit = 16 * 1024 * 1024
const server = http.createServer((req, res) => {
  const end = (status) => {
    res.writeHead(status)
    res.end()
  }
  const route = req.url.slice(key.length)
  if (
    req.method !== 'POST' ||
    !req.url.startsWith(key) ||
    req.headers.origin ||
    req.headers.host !== '127.0.0.1:' + server.address().port ||
    !/^\/v1\/messages(?:\/count_tokens)?(?:\?[^#]*)?$/.test(route)
  )
    return end(404)
  if (req.headers['content-encoding'] && req.headers['content-encoding'] !== 'identity') return end(415)
  const chunks = []
  let size = 0
  req.on('data', (chunk) => {
    size += chunk.length
    if (size <= limit) chunks.push(chunk)
  })
  req.on('end', () => {
    if (size > limit) return end(413)
    const body = Buffer.concat(chunks)
    try {
      const audit = renderAudit(auditRequest(JSON.parse(body.toString('utf8')), null))
      const id = Date.now() + '-' + randomUUID()
      const options = { flag: 'wx', mode: 0o600 }
      fs.writeFileSync(id + '.request.json', body, options)
      fs.writeFileSync(id + '.md', audit, options)
    } catch {
      return end(500)
    }

    const headers = { ...req.headers }
    for (const name of [
      'host',
      'connection',
      'transfer-encoding',
      'upgrade',
      'proxy-authorization',
      'proxy-connection',
      'keep-alive',
      'te',
      'trailer',
      'expect',
    ])
      delete headers[name]
    headers['content-length'] = String(body.length)
    const upstream = https.request(
      { hostname: 'api.anthropic.com', method: 'POST', path: route, headers },
      (reply) => {
        res.writeHead(reply.statusCode, reply.headers)
        reply.on('error', () => res.destroy())
        reply.pipe(res)
      }
    )
    upstream.on('error', () => (res.headersSent ? res.destroy() : end(502)))
    res.on('close', () => upstream.destroy?.())
    upstream.end(body)
  })
})
process.stdin.resume()
process.stdin.on('end', () => process.exit(0))
server.listen(0, '127.0.0.1', () => console.log('http://127.0.0.1:' + server.address().port + key))
