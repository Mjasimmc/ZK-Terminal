import { useEffect, useState } from 'react'
import { request } from './http'

export function useQuery<T>(path: string, revision: number, enabled = true) {
  const [result, setResult] = useState<{path: string; value: T}>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)
  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    setBusy(true)
    request<T>(path, undefined, controller.signal)
      .then(rows => {
        if (!controller.signal.aborted) { setResult({path, value: rows}); setError('') }
      })
      .catch(e => {
        if (!controller.signal.aborted) setError(e.message)
      })
      .finally(() => { if (!controller.signal.aborted) setBusy(false) })
    return () => controller.abort()
  }, [path, revision, enabled])
  return { value: result?.path === path ? result.value : undefined, error, busy }
}

export function useSearch(text: string) {
  const [term, setTerm] = useState(text)
  useEffect(() => {
    const timeout = window.setTimeout(() => setTerm(text), 300)
    return () => clearTimeout(timeout)
  }, [text])
  return term
}
