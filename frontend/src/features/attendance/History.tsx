import { useState } from 'react'
import { Download, Inbox } from 'lucide-react'
import type { Filter, Props, Punch } from '../../shared/contracts'
import { stamp } from '../../shared/time'
import { apiPath } from '../../services/http'
import { saveCorrection } from './corrections'
import { useQuery, useSearch } from '../../services/useQuery'

type Page = { rows: Punch[]; more: boolean }

function Correction({ p, refresh }: { p: Punch; refresh: () => void }) {
  const [note, setNote] = useState('')
  return (
    <details>
      <summary>{p.correction ? stamp(p.correction) : 'Review'}</summary>
      <form
        className="correction"
        onSubmit={async e => {
          e.preventDefault()
          const data = new FormData(e.currentTarget)
          try {
            await saveCorrection({
              event_id: p.id,
              corrected_at: new Date(String(data.get('time'))).toISOString(),
              reason: data.get('reason'),
              operator: data.get('operator'),
            })
            setNote('Correction saved')
            refresh()
          } catch (err) {
            setNote((err as Error).message)
          }
        }}
      >
        <small>{p.reason}</small>
        <label>
          Corrected time (PC)
          <input name="time" type="datetime-local" step="1" required />
        </label>
        <label>
          Reason
          <input name="reason" required maxLength={300} />
        </label>
        <label>
          Operator
          <input name="operator" required maxLength={80} />
        </label>
        <button>Save locally</button>
        <small>{note}</small>
      </form>
    </details>
  )
}

export function History({
  system,
  revision,
  refresh,
  filter,
  timeline,
}: Props & { filter: Filter; timeline: (filter: Filter) => void }) {
  const [params, setParams] = useState({
    start: system.today,
    end: system.today,
    device: '',
    punch: '',
    department: '',
    order: 'desc',
  })
  const [search, setSearch] = useState('')
  const [stack, setStack] = useState<string[]>([])
  const term = useSearch(search)
  const department = useSearch(params.department)
  const query = new URLSearchParams({ ...params, department, search: term })
  if (!params.punch) query.delete('punch')
  if (filter.employee) query.set('employee', filter.employee)
  const base = 'history?' + query
  const path = base + '&limit=50' + (stack.at(-1) || '')
  const { value: data, busy, error } = useQuery<Page>(path, revision)
  const change = (key: string, value: string) => {
    setParams(p => ({ ...p, [key]: value }))
    setStack([])
  }
  const last = data?.rows.at(-1)

  return (
    <section className="panel history">
      <div className="row">
        <div>
          <h2>{filter.label ? `${filter.label} · Attendance Records` : 'Attendance Audit Log'}</h2>
          <small>Original device timestamps, raw punch codes, local audit corrections, and exports.</small>
        </div>
        <div className="tools">
          {filter.employee && (
            <button type="button" className="link" onClick={() => timeline({})}>
              All employees
            </button>
          )}
          {(['csv', 'xlsx'] as const).map(type => (
            <a key={type} href={apiPath(base) + '&export=' + type}>
              <Download />
              {type.toUpperCase()}
            </a>
          ))}
        </div>
      </div>

      <div className="filters">
        <label>
          From
          <input type="date" value={params.start} onChange={e => change('start', e.target.value)} />
        </label>
        <label>
          Through
          <input type="date" value={params.end} onChange={e => change('end', e.target.value)} />
        </label>
        <label>
          Employee
          <input
            placeholder="Name or ID"
            value={search}
            onChange={e => {
              setSearch(e.target.value)
              setStack([])
            }}
          />
        </label>
        <label>
          Department
          <input
            placeholder="Any"
            value={params.department}
            onChange={e => change('department', e.target.value)}
          />
        </label>
        <label>
          Device
          <select value={params.device} onChange={e => change('device', e.target.value)}>
            <option value="">All devices</option>
            {system.devices.map(d => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Raw punch code
          <input
            type="number"
            placeholder="Any"
            value={params.punch}
            onChange={e => change('punch', e.target.value)}
          />
        </label>
        <label>
          Time order
          <select value={params.order} onChange={e => change('order', e.target.value)}>
            <option value="desc">Newest first</option>
            <option value="asc">Oldest first</option>
          </select>
        </label>
      </div>

      {error && <p className="warning">{error}</p>}

      {!data?.rows.length && !error && (
        <div className="empty">
          <Inbox />
          <h3>{busy ? 'Reading local records…' : 'No punches to display'}</h3>
          <p>Try another date range or clear filters.</p>
        </div>
      )}

      {!!data?.rows.length && (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Employee</th>
                <th>Department</th>
                <th>Original device time</th>
                <th>Device</th>
                <th>Event</th>
                <th>Codes P / S</th>
                <th>Local correction</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map(row => (
                <tr key={row.id}>
                  <td data-label="Employee">
                    <button
                      type="button"
                      className="person"
                      onClick={() => timeline({ employee: row.member, label: row.name || row.code })}
                    >
                      <span>{(row.name || row.code).slice(0, 2).toUpperCase()}</span>
                      <div>
                        {row.name || 'Unknown'}
                        <small>{row.code}</small>
                      </div>
                    </button>
                  </td>
                  <td data-label="Department">{row.department || 'Unassigned'}</td>
                  <td data-label="Original time">{row.raw}</td>
                  <td data-label="Device">{row.device}</td>
                  <td data-label="Event">
                    <span className={row.direction ? 'ok' : 'muted'}>{row.direction || 'Punch'}</span>
                  </td>
                  <td data-label="Codes P / S">
                    {row.punch ?? '—'} / {row.status ?? '—'}
                  </td>
                  <td data-label="Local correction">
                    <Correction p={row} refresh={refresh} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="row pager">
        <small>
          Page {stack.length + 1} · Original time · {system.timezone} reporting dates
        </small>
        <div className="tools">
          <button
            type="button"
            className="plain"
            disabled={!stack.length || busy}
            onClick={() => setStack(s => s.slice(0, -1))}
          >
            Previous
          </button>
          <button
            type="button"
            className="plain"
            disabled={!data?.more || busy}
            onClick={() =>
              last &&
              setStack(s => [...s, '&after=' + encodeURIComponent(last.at) + '&key=' + last.id])
            }
          >
            Next
          </button>
        </div>
      </div>
    </section>
  )
}
