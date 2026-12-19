import { useEffect, useRef, useState } from 'react'
import { ArrowRight, Clock3, Fingerprint, Pause, Play, Radio, Wifi, WifiOff } from 'lucide-react'
import { useQuery } from '../../services/useQuery'
import type { Filter, Punch, System } from '../../shared/contracts'
import { stamp } from '../../shared/time'

type Props = {
  system: System
  revision: number
  connected: boolean
  timeline: (filter: Filter) => void
}

type LivePage = { rows: Punch[]; more: boolean }

export function LiveMonitorPage({ system, revision, connected, timeline }: Props) {
  const [paused, setPaused] = useState<LivePage>()
  const { value, busy, error } = useQuery<LivePage>('history?live=true&limit=50', revision, !paused)
  const data = paused ?? value
  const activeDevices = system.devices.filter(d => !d.retired && d.enabled)
  const seen = useRef<Set<string> | null>(null)
  const [arrivalId, setArrivalId] = useState<string | null>(null)

  useEffect(() => {
    if (paused || !value?.rows.length) return
    const current = new Set(value.rows.map(row => row.id))
    if (seen.current) {
      const latest = value.rows.find(row => !seen.current?.has(row.id))
      if (latest) setArrivalId(latest.id)
    }
    seen.current = current
  }, [value, paused])

  useEffect(() => {
    if (!arrivalId) return
    const timeout = window.setTimeout(() => setArrivalId(null), 7000)
    return () => window.clearTimeout(timeout)
  }, [arrivalId])

  const latest = data?.rows[0]

  return (
    <div className="live-page">
      <section className="panel">
        <div className="row">
          <div>
            <h2>Real-Time Arrival Stream</h2>
            <small>
              {paused
                ? 'Display paused. Background punch collection continues.'
                : connected
                  ? 'Streaming incoming terminal arrivals ordered by receipt time.'
                  : 'Reconnecting to local event stream…'}
            </small>
          </div>
          <span className={connected ? 'ok live-status' : 'muted live-status'}>
            <Radio /> {paused ? 'Display paused' : connected ? 'Live connection' : 'Reconnecting'}
          </span>
        </div>

        <div className="arrival-stage" aria-live="polite" aria-atomic="true">
          <div className="arrival-visual" key={latest?.id || 'waiting'}>
            <span className="arrival-orbit arrival-orbit-one" />
            <span className="arrival-orbit arrival-orbit-two" />
            <span className="arrival-avatar">{latest ? (latest.name || latest.code).slice(0, 2).toUpperCase() : <Fingerprint />}</span>
            <span className="arrival-scan" />
          </div>
          <div className="arrival-content" key={latest?.id || 'empty'}>
            <span className="arrival-eyebrow"><i /> {arrivalId === latest?.id ? 'New punch received' : 'Most recent punch'}</span>
            <h3>{latest ? latest.name || latest.code : 'Waiting for the next punch'}</h3>
            <p>{latest ? `${latest.code} · ${latest.department || 'Unassigned'}` : 'Connected devices will send arrivals here as they happen.'}</p>
            {latest && <div className="arrival-facts">
              <span><Fingerprint /> {latest.direction || 'Punch recorded'}</span>
              <span><Clock3 /> {latest.raw}</span>
              <span><Wifi /> {latest.device}</span>
            </div>}
          </div>
        </div>

        <div className="heartbeat-strip">
          {!activeDevices.length && <small>No enabled devices currently polling.</small>}
          {activeDevices.map(dev => (
            <div key={dev.id} className="heartbeat-chip">
              {dev.online ? <Wifi /> : <WifiOff />}
              <span>
                <strong>{dev.name}</strong>
                <small>{dev.phase || 'Connecting'} · {dev.ip}</small>
              </span>
              <span className={dev.online ? 'ok' : 'muted'}>
                {dev.online ? 'ONLINE' : 'OFFLINE'}
              </span>
            </div>
          ))}
        </div>
        <div className="live-controls">
          <small>{activeDevices.filter(dev => dev.online).length} of {activeDevices.length} devices online</small>
          <button type="button" className="plain" disabled={!value} onClick={() => setPaused(paused ? undefined : value)}>
            {paused ? <><Play /> Resume display</> : <><Pause /> Pause display</>}
          </button>
        </div>
      </section>

      <section className="panel">
        <div className="row">
          <h2>Latest Arrivals ({data?.rows.length ?? 0})</h2>
          <small>Click any employee to open their full audit history</small>
        </div>

        {error && <p className="warning" role="alert">{error}</p>}

        {!data?.rows.length && !error && (
          <div className="empty">
            <Radio />
            <h3>{busy ? 'Listening for incoming punches…' : 'No arrivals yet'}</h3>
            <p>New punches from connected attendance terminals will stream here automatically.</p>
          </div>
        )}

        {!!data?.rows.length && (
          <div className="live-feed">
            {data.rows.map((row, index) => (
              <article key={row.id} className={`live-card${arrivalId === row.id ? ' just-arrived' : ''}`} style={{ animationDelay: `${Math.min(index, 8) * 45}ms` }}>
                <button
                  type="button"
                  className="person"
                  onClick={() => timeline({ employee: row.member, label: row.name || row.code })}
                >
                  <span>{(row.name || row.code).slice(0, 2).toUpperCase()}</span>
                  <div>
                    <strong>{row.name || 'Unnamed'}</strong>
                    <small>{row.code} · {row.department || 'Unassigned'}</small>
                  </div>
                </button>
                <div className="live-meta">
                  <span>Device: <strong>{row.device}</strong></span>
                  <span>Punched: <strong>{row.raw}</strong></span>
                  <span>Received: <strong>{stamp(row.received)}</strong></span>
                </div>
                <div className="tools">
                  <span className={row.direction ? 'ok' : 'muted'}>
                    {row.direction || 'Punch'}
                  </span>
                  <button
                    type="button"
                    className="link"
                    onClick={() => timeline({ employee: row.member, label: row.name || row.code })}
                  >
                    History <ArrowRight />
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
