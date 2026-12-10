import axios from 'axios'

const base = import.meta.env.VITE_API_URL?.replace(/\/$/, '') ?? ''
export const api = axios.create({ baseURL: `${base}/api`, withCredentials: true, timeout: 15000 })

export function errorMessage(error) {
  const detail = error.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail[0]?.msg ?? 'Check the information you entered.'
  if (error.code === 'ERR_NETWORK') return 'The Nova API is currently unreachable.'
  return error.message || 'Something went wrong. Try again.'
}

export async function streamChat(id, data, signal, onEvent) {
  const response = await fetch(`${base}/api/conversations/${encodeURIComponent(id)}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/x-ndjson' },
    credentials: 'include',
    body: JSON.stringify(data),
    signal,
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    throw new Error(typeof payload.detail === 'string' ? payload.detail : `Chat failed (${response.status}).`)
  }
  if (!response.body) throw new Error('This browser could not read the response stream.')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  let completed = false
  function parse(line) {
    if (!line.trim()) return
    const event = JSON.parse(line)
    if (event.type === 'error') throw new Error(event.detail || 'Generation was interrupted.')
    if (event.type === 'done') completed = true
    onEvent(event)
  }
  try {
    for (;;) {
      const { value, done } = await reader.read()
      pending += decoder.decode(value, { stream: !done })
      const lines = pending.split('\n')
      pending = lines.pop()
      lines.forEach(parse)
      if (done) break
    }
    parse(pending)
    if (!completed) throw new Error('The response ended before it was saved.')
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
