import type { Graph } from './model'

export const stages = ['Reading text', 'Finding shapes', 'Tracing arrows', 'Building paths']
export type Job = { id: string; filename?: string; stage: number; status: 'pending' | 'running' | 'done' | 'error'; error?: string; graph?: Graph; source?: string; width?: number; height?: number }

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
export const createJob = (file: File, signal?: AbortSignal) => request<Job>('/api/jobs?name=' + encodeURIComponent(file.name), {
  method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file, signal,
})
export const getJob = (id: string, signal?: AbortSignal) => request<Job>('/api/jobs/' + id, { signal })
export const saveGraph = (id: string, graph: Graph) => request('/api/jobs/' + id + '/graph', {
  method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(graph),
})
export const keepProject = (id: string, graph: Graph) => request<{ url: string }>('/api/jobs/' + id + '/save', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(graph),
})
export const storeArtifact = (id: string, format: string, blob: Blob) => request('/api/jobs/' + id + '/exports/' + format, {
  method: 'PUT', body: blob,
})
