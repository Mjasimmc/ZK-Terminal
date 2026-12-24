import { useState } from 'react'
import { Download, Inbox } from 'lucide-react'
import type { Filter, Props, Punch } from '../../shared/contracts'
import { stamp } from '../../shared/time'
import { apiPath } from '../../services/http'
import { useQuery, useSearch } from '../../services/useQuery'
import { ReviewModal } from './ReviewModal'

type Page = { rows: Punch[]; more: boolean; total?: number; stored_total?: number }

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
    department: '',
    order: 'desc',
  })
  const [allDates, setAllDates] = useState(false)
  const [search, setSearch] = useState('')
  const [stack, setStack] = useState<string[]>([])
  const [reviewPunch, setReviewPunch] = useState<Punch | null>(null)
  const [notice, setNotice] = useState('')
  const term = useSearch(search)
  const department = useSearch(params.department)
  const queryParams: Record<string, string> = {
    device: params.device,
    department,
    order: params.order,
    search: term,
  }
  if (allDates) {
    queryParams.all_dates = 'true'
  } else {
    queryParams.start = params.start
    queryParams.end = params.end
  }
  const query = new URLSearchParams(queryParams)
  if (filter.employee) query.set('employee', filter.employee)
  const base = 'history?' + query
  const path = base + '&limit=50' + (stack.at(-1) || '')
  const { value: data, busy, error } = useQuery<Page>(path, revision)
  const change = (key: string, value: string) => {
    if (key === 'start' || key === 'end') setAllDates(false)
    setParams(p => ({ ...p, [key]: value }))
    setStack([])
  }
  const last = data?.rows.at(-1)

  return (
    <section className="panel history">
      <div className="row">
        <div>
          <h2>{filter.label ? `${filter.label} · Attendance Records` : 'Attendance Audit Log'}</h2>
          {data?.total != null && (
            <small>
              {data.rows.length} shown of {data.total} matching · {data.stored_total ?? 0} total stored in DB
            </small>
          )}
        </div>
        <div className="tools">
          <button
            type="button"
            className={allDates ? 'plain' : ''}
            onClick={() => {
              setAllDates(false)
              setParams(p => ({ ...p, start: system.today, end: system.today }))
              setStack([])
            }}
          >
            Today
          </button>
          <button
            type="button"
            className={allDates ? '' : 'plain'}
            onClick={() => {
              setAllDates(true)
              setStack([])
            }}
          >
            All dates
          </button>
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
          <input type="date" value={allDates ? '' : params.start} onChange={e => change('start', e.target.value)} />
        </label>
        <label>
          Through
          <input type="date" value={allDates ? '' : params.end} onChange={e => change('end', e.target.value)} />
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
          Time order
          <select value={params.order} onChange={e => change('order', e.target.value)}>
            <option value="desc">Newest first</option>
            <option value="asc">Oldest first</option>
          </select>
        </label>
      </div>

      {error && <p className="warning">{error}</p>}
      {notice && (
        <p className="notice-ok" role="status">
          {notice}
        </p>
      )}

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
                <th>Original device time</th>
                <th>Device</th>
                <th>Event</th>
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
                      title={row.name || row.code}
                      onClick={() => timeline({ employee: row.member, label: row.name || row.code })}
                    >
                      <span className="avatar">{(row.name || row.code).slice(0, 2).toUpperCase()}</span>
                      <div className="person-details">
                        {row.department?.trim() && row.department.trim().toLowerCase() !== 'unassigned' && (
                          <small className="department-badge">{row.department}</small>
                        )}
                        <div className="name-line"><span className="employee-name">{row.name || 'Unknown'}</span><small>{row.code}</small></div>
                      </div>
                    </button>
                  </td>
                  <td data-label="Original time">{row.raw}</td>
                  <td data-label="Device">{row.device}</td>
                  <td data-label="Event">
                    <span className={row.direction ? 'ok' : 'muted'}>{row.direction || 'Punch'}</span>
                  </td>
                  <td data-label="Local correction">
                    <button
                      type="button"
                      className="link"
                      title={row.reason || 'Review or record local correction'}
                      onClick={() => {
                        setNotice('')
                        setReviewPunch(row)
                      }}
                    >
                      {row.correction ? stamp(row.correction) : 'Review'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="row pager">
        <small>
          Page {stack.length + 1} · {data?.total ?? 0} matching · {data?.stored_total ?? 0} stored in DB · {system.timezone}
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
      <ReviewModal
        punch={reviewPunch}
        onClose={() => setReviewPunch(null)}
        onSaved={() => {
          refresh()
          setNotice('Local correction saved')
          setReviewPunch(null)
        }}
      />
    </section>
  )
}
