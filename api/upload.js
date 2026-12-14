import { randomUUID } from 'node:crypto'
import { get, issueSignedToken, presignUrl, put } from '@vercel/blob'

const prefix = 'diagramalive/jobs/'
const megabyte = 1024 * 1024
const guestLifetime = 24 * 60 * 60
const idPattern = /^[a-f0-9]{32}$/
const diagramTypes = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp', pdf: 'application/pdf' }

async function signUpload(pathname, contentType, size) {
  const constraints = { maximumSizeInBytes: size, allowedContentTypes: [contentType] }
  const token = await issueSignedToken({ pathname, operations: ['put'], ...constraints, validUntil: Date.now() + 10 * 60_000 })
  const { presignedUrl } = await presignUrl(token, {
    pathname, operation: 'put', access: 'private', allowOverwrite: false, addRandomSuffix: false, ...constraints,
  })
  return { uploadUrl: presignedUrl, contentType }
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store')
  if (req.method !== 'POST') return res.status(405).json({ error: 'Use POST to prepare an upload.' })
  if (req.headers['sec-fetch-site'] === 'cross-site') return res.status(403).json({ error: 'Open DiagramAlive to upload a file.' })
  const { size, name, project } = req.body ?? {}
  if (!Number.isSafeInteger(size) || size < 1 || size > (project ? 5 : 30) * megabyte) {
    return res.status(400).json({ error: `Choose a non-empty file up to ${project ? 5 : 30} MB.` })
  }

  try {
    if (project) {
      if (typeof project !== 'string' || !idPattern.test(project)) return res.status(404).json({ error: 'This project could not be found.' })
      const root = `${prefix}${project}/`
      const [job, saved] = await Promise.all([
        get(root + 'job.json', { access: 'private', useCache: false }),
        get(root + 'saved.json', { access: 'private', useCache: false }),
      ])
      const [meta, retention] = await Promise.all([job, saved].map(blob => blob?.stream && new Response(blob.stream).json()))
      if (!meta || (retention?.expires ?? meta.expires) <= Date.now() / 1000) {
        return res.status(404).json({ error: 'This project could not be found or has expired.' })
      }
      const key = randomUUID().replaceAll('-', '')
      const upload = await signUpload(`${root}staged/${key}`, 'application/octet-stream', size)
      return res.status(201).json({ key, ...upload })
    }

    const filename = typeof name === 'string' ? name.slice(0, 240).replace(/[\p{C}]/gu, '').split(/[/\\]/).pop() : ''
    const extension = filename?.match(/\.(png|jpe?g|webp|pdf)$/i)?.[1].toLowerCase()
    if (!extension) return res.status(400).json({ error: 'Choose a PNG, JPG, WebP, or single-page PDF.' })
    const id = randomUUID().replaceAll('-', '')
    const root = `${prefix}${id}/`
    const upload = await signUpload(`${root}original.${extension}`, diagramTypes[extension], size)
    const job = { id, filename, status: 'pending', stage: 0 }
    const metadata = { ...job, extension, size, expires: Date.now() / 1000 + guestLifetime }
    await put(root + 'job.json', JSON.stringify(metadata), { access: 'private', addRandomSuffix: false, contentType: 'application/json' })
    return res.status(201).json({ job, ...upload })
  } catch (error) {
    console.error('Could not prepare Blob upload', error.name)
    return res.status(503).json({ error: 'Storage could not prepare the upload. Try again in a moment.' })
  }
}
