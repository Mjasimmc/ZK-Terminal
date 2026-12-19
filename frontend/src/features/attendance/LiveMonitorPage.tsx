import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowRight,
  ArrowUpDown,
  Clock3,
  Fingerprint,
  Inbox,
  Pause,
  Play,
  Radio,
  ScanLine,
  Wifi,
  WifiOff,
} from 'lucide-react'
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
  const [todayOnly, setTodayOnly] = useState(true)
  const [pollTick, setPollTick] = useState(0)

  const path = todayOnly
    ? `history?live=true&start=${encodeURIComponent(system.today)}&end=${encodeURIComponent(system.today)}&limit=50`
    : 'history?live=true&limit=50'

  const { value, busy, error } = useQuery<LivePage>(path, revision + pollTick, !paused)
  const data = paused ?? value
  const activeDevices = system.devices.filter(d => !d.retired && d.enabled)
  const seen = useRef<Set<string> | null>(null)
  const [arrivalId, setArrivalId] = useState<string | null>(null)
  const [freshIds, setFreshIds] = useState<string[]>([])

  const rows = useMemo(() => {
    const list = data?.rows ?? []
    const picked = new Set<string>()
    return list.filter(row => {
      if (picked.has(row.member)) return false
      picked.add(row.member)
      return true
    })
  }, [data?.rows])

  useEffect(() => {
    if (paused) return
    const timer = window.setInterval(() => setPollTick(t => t + 1), 3000)
    return () => window.clearInterval(timer)
  }, [paused])

  useEffect(() => {
    seen.current = null
    setArrivalId(null)
    setFreshIds([])
  }, [path])

  useEffect(() => {
    if (paused || !value) return
    const current = new Set(rows.map(row => row.id))
    if (seen.current) {
      const fresh = rows.filter(row => !seen.current?.has(row.id))
      if (fresh.length) {
        setArrivalId(fresh[0].id)
        setFreshIds(fresh.map(row => row.id))
      }
    }
    seen.current = current
  }, [rows, value, paused])

  useEffect(() => {
    if (!arrivalId) return
    const timeout = window.setTimeout(() => {
      setArrivalId(null)
      setFreshIds([])
    }, 7000)
    return () => window.clearTimeout(timeout)
  }, [arrivalId])

  const freshSet = useMemo(() => new Set(freshIds), [freshIds])
  const latest = (arrivalId && rows.find(r => r.id === arrivalId)) || rows[0]
  const arriving = !!latest && arrivalId === latest.id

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
                  ? `Streaming incoming terminal arrivals (${todayOnly ? system.today : 'all dates'}).`
                  : 'Polling local stream while reconnecting SSE…'}
            </small>
          </div>
          <span className={connected ? 'ok live-status' : 'muted live-status'}>
            <Radio /> {paused ? 'Display paused' : connected ? 'Live connection' : 'Reconnecting'}
          </span>
        </div>

        <div className="arrival-stage" aria-live="polite" aria-atomic="true">
          <div key={arriving ? arrivalId : 'resting'} className={`arrival-visual${arriving ? ' arrival-enter' : ''}`}>
            <span className="arrival-orbit arrival-orbit-one" />
            <span className="arrival-orbit arrival-orbit-two" />
            <span className="arrival-avatar">
              {latest ? (latest.name || latest.code).slice(0, 2).toUpperCase() : <Fingerprint />}
            </span>
            <span className="arrival-scan" />
          </div>
          <div key={arriving ? arrivalId : 'resting'} className={`arrival-content${arriving ? ' arrival-enter' : ''}`}>
            <span className="arrival-eyebrow">
              <i /> {arriving ? 'New punch received' : 'Most recent punch'}
            </span>
            <h3>{latest ? latest.name || latest.code : 'Waiting for the next punch'}</h3>
            <p>
              {latest
                ? `${latest.code} · ${latest.department || 'Unassigned'}`
                : 'Connected devices will replace this card automatically as punches arrive.'}
            </p>
            {latest && (
              <div className="arrival-facts">
                <span>
                  <ArrowUpDown /> {latest.direction || 'Punch recorded'}
                </span>
                <span>
                  <Clock3 /> {latest.raw}
                </span>
                <span>
                  <ScanLine /> {latest.device}
                </span>
              </div>
            )}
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
          <small>
            {activeDevices.filter(dev => dev.online).length} of {activeDevices.length} devices online
          </small>
          <div className="tools">
            <button
              type="button"
              className={todayOnly ? '' : 'plain'}
              onClick={() => {
                setPaused(undefined)
                setTodayOnly(true)
              }}
            >
              Today only
            </button>
            <button
              type="button"
              className={!todayOnly ? '' : 'plain'}
              onClick={() => {
                setPaused(undefined)
                setTodayOnly(false)
              }}
            >
              All arrivals
            </button>
            <button
              type="button"
              className="plain"
              disabled={!value}
              onClick={() => setPaused(paused ? undefined : value)}
            >
              {paused ? (
                <>
                  <Play /> Resume display
                </>
              ) : (
                <>
                  <Pause /> Pause display
                </>
              )}
            </button>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="row">
          <h2>Latest Arrivals ({rows.length})</h2>
          <small>Click any employee to open their full audit history</small>
        </div>

        {error && <p className="warning" role="alert">{error}</p>}

        {!rows.length && !error && (
          <div className="empty">
            <Inbox />
            <h3>{busy ? 'Listening for incoming punches…' : 'No arrivals yet'}</h3>
            <p>New punches from connected attendance terminals will stream here automatically.</p>
          </div>
        )}

        {!!rows.length && (
          <div className="live-feed">
            {rows.map((row, index) => (
              <article
                key={row.id}
                className={`live-card${freshSet.has(row.id) ? ' just-arrived' : ''}`}
                style={{ animationDelay: `${Math.min(index, 8) * 45}ms` }}
              >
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
