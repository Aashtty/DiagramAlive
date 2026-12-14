/// <reference types="vite/client" />
import type { Graph } from './model'

export const stages = ['Reading text', 'Finding shapes', 'Tracing arrows', 'Building paths']
export type Job = { id: string; filename?: string; stage: number; status: 'pending' | 'running' | 'done' | 'error'; error?: string; graph?: Graph; source?: string; width?: number; height?: number }
const cloudUploads = import.meta.env.VITE_BLOB_UPLOADS === '1'
const directRequestLimit = 4_000_000
type Upload = { uploadUrl: string; contentType: string }

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response
  try { response = await fetch(url, init) }
  catch (error) {
    if ((error as Error).name === 'AbortError') throw error
    throw new Error('The recognition service is unavailable. You can retry or add steps manually.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) throw new Error(data?.error || 'The recognition service is unavailable. You can retry or add steps manually.')
  return data as T
}
function prepareUpload<T extends Upload>(details: object, signal?: AbortSignal) {
  return request<T>('/api/upload', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(details), signal,
  })
}

async function sendUpload(ticket: Upload, body: Blob, signal?: AbortSignal) {
  try {
    const response = await fetch(ticket.uploadUrl, { method: 'PUT', headers: { 'Content-Type': ticket.contentType }, body, signal })
    if (response.ok) return
  } catch (error) {
    if ((error as Error).name === 'AbortError') throw error
  }
  throw new Error('The file could not be uploaded. Try again in a moment.')
}

export async function createJob(file: File, signal?: AbortSignal) {
  if (!cloudUploads) return request<Job>('/api/jobs?name=' + encodeURIComponent(file.name), {
    method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file, signal,
  })
  const ticket = await prepareUpload<Upload & { job: Job }>({ name: file.name, size: file.size }, signal)
  await sendUpload(ticket, file, signal)
  return ticket.job
}

export const startJob = (id: string, signal?: AbortSignal) => cloudUploads
  ? request('/api/jobs/' + id + '/run', { method: 'POST', signal })
  : Promise.resolve()

export const getJob = (id: string, signal?: AbortSignal) => request<Job>('/api/jobs/' + id, { signal })

async function writeProject<T>(id: string, action: string, method: string, body: Blob) {
  const url = '/api/jobs/' + id + '/' + action
  if (!cloudUploads || body.size <= directRequestLimit) return request<T>(url, { method, body })
  const ticket = await prepareUpload<Upload & { key: string }>({ project: id, size: body.size })
  await sendUpload(ticket, body)
  return request<T>(url, { method, headers: { 'X-DiagramAlive-Upload': ticket.key } })
}

const graphFile = (graph: Graph) => new Blob([JSON.stringify(graph)], { type: 'application/json' })
export const saveGraph = (id: string, graph: Graph) => writeProject(id, 'graph', 'PUT', graphFile(graph))
export const keepProject = (id: string, graph: Graph) => writeProject<{ url: string }>(id, 'save', 'POST', graphFile(graph))
export const storeArtifact = (id: string, format: string, blob: Blob) => writeProject(id, 'exports/' + format, 'PUT', blob)
