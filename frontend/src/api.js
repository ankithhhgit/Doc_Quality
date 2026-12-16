/**
 * All HTTP calls to the FastAPI backend live here, so components never build URLs.
 * In development, Vite proxies /api to http://127.0.0.1:8000 (see vite.config.js).
 * For a separately hosted backend, set VITE_API_URL at build time.
 */
import axios from 'axios'

const BASE = import.meta.env.VITE_API_URL || ''

const http = axios.create({ baseURL: BASE, timeout: 120_000 })

export const imageUrl = (path) => (path ? `${BASE}${path}` : null)

export async function getHealth() {
  return (await http.get('/api/health')).data
}

export async function getResults() {
  return (await http.get('/api/results')).data
}

/** Upload one image. onUploadProgress reports 0-100 while bytes are sent. */
export async function inspectImage(file, onUploadProgress) {
  const form = new FormData()
  form.append('file', file)
  const res = await http.post('/api/inspect', form, {
    onUploadProgress: (e) => e.total && onUploadProgress?.(Math.round((100 * e.loaded) / e.total)),
  })
  return res.data
}

export async function getEvaluation(refresh = false) {
  // The first run processes the whole dataset (~20 s); later calls are cached server-side.
  return (await http.get('/api/evaluate', { params: { refresh }, timeout: 300_000 })).data
}

/** Turn any axios error into one human-readable sentence. */
export function errorMessage(err) {
  if (err?.code === 'ECONNABORTED') return 'The server took too long to respond. Please try again.'
  if (!err?.response) return 'Cannot reach the inspection server. Is the backend running?'
  const data = err.response.data
  return data?.error?.message || (typeof data?.detail === 'string' ? data.detail : null)
    || `Request failed (HTTP ${err.response.status}).`
}
