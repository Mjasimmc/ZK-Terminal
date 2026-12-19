import { useMemo, useState } from 'react'
import { ArrowRight, CheckCircle2, Clock, LogIn, LogOut, Search, UserCheck, UserX } from 'lucide-react'
import { useQuery, useSearch } from '../../services/useQuery'
import type { Filter, PresenceResponse, PresenceRow, System } from '../../shared/contracts'
import { stamp } from '../../shared/time'

type Props = {
  system: System
  revision: number
  timeline: (filter: Filter) => void
  onDiscover: () => void
}

type StatusFilter = 'ALL' | 'PRESENT' | 'INSIDE' | 'OUT' | 'ABSENT'

export function DailyPresencePage({ system, revision, timeline, onDiscover }: Props) {
  const { value, busy, error } = useQuery<PresenceResponse>('today-presence', revision)
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('ALL')
  const [department, setDepartment] = useState('')
  const [search, setSearch] = useState('')
  const term = useSearch(search)

  const enabledDevices = system.devices.filter(d => !d.retired && d.enabled)

  const departments = useMemo(() => {
    const set = new Set<string>()
    for (const row of value?.rows ?? []) {
      if (row.department) set.add(row.department)
    }
    return [...set].sort((a, b) => a.localeCompare(b))
  }, [value?.rows])

  const filtered = useMemo(() => {
    const needle = term.trim().toLowerCase()
    return (value?.rows ?? []).filter(row => {
      if (statusFilter === 'PRESENT' && row.status === 'ABSENT') return false
      if (statusFilter === 'INSIDE' && row.status !== 'INSIDE') return false
      if (statusFilter === 'OUT' && row.status !== 'OUT') return false
      if (statusFilter === 'ABSENT' && row.status !== 'ABSENT') return false
      if (department === '__unassigned__' && row.department) return false
      if (department && department !== '__unassigned__' && row.department !== department) return false
      if (!needle) return true
      return (
        row.name.toLowerCase().includes(needle) ||
        row.code.toLowerCase().includes(needle) ||
        row.department.toLowerCase().includes(needle)
      )
    })
  }, [value?.rows, statusFilter, department, term])

  const s = value?.summary

  function statusBadge(row: PresenceRow) {
    if (row.status === 'INSIDE') return <span className="ok"><LogIn />Inside</span>
    if (row.status === 'OUT') return <span className="muted"><LogOut />Checked Out</span>
    if (row.status === 'PUNCHED') return <span className="ok"><CheckCircle2 />Punched</span>
    return <span className="muted"><UserX />Not Seen</span>
  }

  return (
    <div className="presence-page">
      {!enabledDevices.length && (
        <section className="welcome row">
          <div>
            <h2>No active terminals</h2>
            <p>Discover and register a biometric machine to track daily employee presence.</p>
          </div>
          <button type="button" onClick={onDiscover}>Discover devices</button>
        </section>
      )}

      <div className="cards">
        <article>
          <div className="row"><span>Enrolled</span><UserCheck /></div>
          <strong>{s?.enrolled ?? '—'}</strong>
        </article>
        <article>
          <div className="row"><span>Punched today</span><Clock /></div>
          <strong>{s?.present ?? '—'}</strong>
        </article>
        <article>
          <div className="row"><span>Inside now</span><LogIn /></div>
          <strong>{s?.inside ?? '—'}</strong>
        </article>
        <article>
          <div className="row"><span>Absent</span><UserX /></div>
          <strong>{s?.absent ?? '—'}</strong>
        </article>
      </div>

      <section className="panel presence-panel">
        <div className="row presence-heading">
          <div><h2>Presence roster</h2><small>{system.today} · {filtered.length} of {s?.enrolled ?? 0} employees</small></div>
          <div className="tools presence-tabs" role="group" aria-label="Filter by presence">
            {(['ALL', 'PRESENT', 'INSIDE', 'OUT', 'ABSENT'] as StatusFilter[]).map(tab => (
              <button
                key={tab}
                type="button"
                aria-pressed={statusFilter === tab}
                className={statusFilter === tab ? '' : 'plain'}
                onClick={() => setStatusFilter(tab)}
              >
                {tab === 'ALL'
                  ? `All (${s?.enrolled ?? 0})`
                  : tab === 'PRESENT'
                    ? `Punched (${s?.present ?? 0})`
                    : tab === 'INSIDE'
                      ? `Inside (${s?.inside ?? 0})`
                      : tab === 'OUT'
                        ? `Out (${s?.outside ?? 0})`
                        : `Absent (${s?.absent ?? 0})`}
              </button>
            ))}
          </div>
        </div>

        <div className="filters">
          <label>
            Search employee
            <div className="search-inline">
              <Search />
              <input
                placeholder="Name or ID…"
                value={search}
                onChange={e => setSearch(e.target.value)}
              />
            </div>
          </label>
          <label>
            Department
            <select value={department} onChange={e => setDepartment(e.target.value)}>
              <option value="">All departments</option>
              <option value="__unassigned__">Unassigned</option>
              {departments.map(dept => (
                <option key={dept} value={dept}>{dept}</option>
              ))}
            </select>
          </label>
        </div>

        {error && <p className="warning" role="alert">{error}</p>}

        {!filtered.length && !error && (
          <div className="empty">
            <UserCheck />
            <h3>{busy ? 'Computing today’s presence…' : 'No matching employees'}</h3>
            <p>Try selecting All or clearing your search filter.</p>
          </div>
        )}

        {!!filtered.length && (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Terminal</th>
                  <th>Punch window</th>
                  <th>Count</th>
                  <th>Status</th>
                  <th>Records</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map(row => (
                  <tr key={row.id}>
                    <td data-label="Employee">
                      <button
                        type="button"
                        className="person"
                        title={row.name || row.code}
                        onClick={() => timeline({ employee: row.id, label: row.name || row.code })}
                      >
                        <span className="avatar">{(row.name || row.code).slice(0, 2).toUpperCase()}</span>
                        <div className="person-details">
                          {row.department?.trim() && row.department.trim().toLowerCase() !== 'unassigned' && (
                            <small className="department-badge">{row.department}</small>
                          )}
                          <div className="name-line"><span className="employee-name">{row.name || 'Unnamed'}</span><small>{row.code}</small></div>
                        </div>
                      </button>
                    </td>
                    <td data-label="Terminal" className="terminal-cell" title={row.device}>{row.device}</td>
                    <td data-label="Punch window" className="punch-window">
                      <span>{stamp(row.first_at)}</span>
                      <ArrowRight aria-hidden="true" />
                      <span>{stamp(row.last_at)}</span>
                    </td>
                    <td data-label="Count">{row.punches}</td>
                    <td data-label="Status">{statusBadge(row)}</td>
                    <td data-label="Records">
                      <button
                        type="button"
                        className="link"
                        onClick={() => timeline({ employee: row.id, label: row.name || row.code })}
                      >
                        View <ArrowRight />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
