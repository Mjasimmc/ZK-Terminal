import { useEffect, useState } from 'react'
import { apiPath } from './http'

export function useEvents() {
  const [revision, setRevision] = useState(0)
  const [connected, setConnected] = useState(false)
  useEffect(() => {
    const events = new EventSource(apiPath('events'))
    let timer = 0
    const refresh = () => {
      if (!timer) timer = window.setTimeout(() => {
        timer = 0
        setRevision(v => v + 1)
      }, 450)
    }
    events.onopen = () => setConnected(true)
    let initial = true
    events.onmessage = () => {
      if (!initial) refresh()
      initial = false
    }
    events.onerror = () => { initial = false; setConnected(false) }
    const fallback = window.setInterval(refresh, 60000)
    return () => {
      events.close()
      clearTimeout(timer)
      clearInterval(fallback)
    }
  }, [])
  return { revision, connected, refresh: () => setRevision(v => v + 1) }
}
