import { useMemo, useState } from 'react'
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  Download,
  FileSpreadsheet,
  LogIn,
  LogOut,
  Pencil,
  Search,
  UserCheck,
  UserX,
} from 'lucide-react'
import { apiPath } from '../../services/http'
import { useQuery, useSearch } from '../../services/useQuery'
import type {
  DailyReportResponse,
  DailyReportRow,
  Filter,
  PresenceResponse,
  PresenceRow,
  System,
} from '../../shared/contracts'
import { stamp } from '../../shared/time'
import { DailyNoteModal } from './DailyNoteModal'

type Props = {
  system: System
  revision: number
  refresh: () => void
  timeline: (filter: Filter) => void
  onDiscover: () => void
}

type ViewMode = 'presence' | 'report'
type StatusFilter = 'ALL' | 'PRESENT' | 'INSIDE' | 'OUT' | 'ABSENT'
type BandFilter = 'ALL' | 'in_now' | 'meets' | 'needs_attention' | 'exceeds' | 'incomplete'

export function DailyPresencePage({ system, revision, refresh, timeline, onDiscover }: Props) {
  const [viewMode, setViewMode] = useState<ViewMode>('presence')
  const [reportDate, setReportDate] = useState(system.today)
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('ALL')
  const [bandFilter, setBandFilter] = useState<BandFilter>('ALL')
  const [department, setDepartment] = useState('')
  const [search, setSearch] = useState('')
  const [editingRow, setEditingRow] = useState<DailyReportRow | null>(null)
  const [notice, setNotice] = useState('')
  const term = useSearch(search)

  const { value, busy, error } = useQuery<PresenceResponse>('today-presence', revision)
  const reportParams = new URLSearchParams({
    date: reportDate,
    department,
    search: term,
  })
  const reportQuery = useQuery<DailyReportResponse>(
    `daily-report?${reportParams}`,
    revision,
    viewMode === 'report'
  )

  const enabledDevices = system.devices.filter(d => !d.retired && d.enabled)

  const departments = useMemo(() => {
    const set = new Set<string>()
    const sourceRows = viewMode === 'report' ? (reportQuery.value?.rows ?? []) : (value?.rows ?? [])
    for (const row of sourceRows) {
      if (row.department) set.add(row.department)
    }
    return [...set].sort((a, b) => a.localeCompare(b))
  }, [value?.rows, reportQuery.value?.rows, viewMode])

  const filteredPresence = useMemo(() => {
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

  const filteredReport = useMemo(() => {
    return (reportQuery.value?.rows ?? []).filter(row => {
      if (bandFilter === 'in_now' && !row.is_in) return false
      if (bandFilter === 'meets' && row.band !== 'meets') return false
      if (bandFilter === 'needs_attention' && row.band !== 'needs_attention') return false
      if (bandFilter === 'exceeds' && row.band !== 'exceeds') return false
      if (bandFilter === 'incomplete' && row.punch_status !== 'Incomplete') return false
      return true
    })
  }, [reportQuery.value?.rows, bandFilter])

  const s = value?.summary
  const rs = reportQuery.value?.summary
  const exportUrl = apiPath(`daily-report?${reportParams}`) + '&export=xlsx'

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
          <div>
            <h2>{viewMode === 'report' ? 'Daily Attendance Report' : 'Presence roster'}</h2>
            <small>
              {viewMode === 'report'
                ? `${reportQuery.value?.display_date ?? reportDate}${reportQuery.value?.as_of ? ` (as of ${reportQuery.value.as_of})` : ''} · ${filteredReport.length} of ${rs?.total ?? 0} employees`
                : `${system.today} · ${filteredPresence.length} of ${s?.enrolled ?? 0} employees`}
            </small>
          </div>
          <div className="tools presence-tabs">
            <button
              type="button"
              aria-pressed={viewMode === 'presence'}
              onClick={() => setViewMode('presence')}
            >
              Live presence
            </button>
            <button
              type="button"
              aria-pressed={viewMode === 'report'}
              onClick={() => setViewMode('report')}
            >
              <FileSpreadsheet />
              Daily report
            </button>
            <a className="export-link" href={exportUrl}>
              <Download />
              Export Excel
            </a>
          </div>
        </div>

        {viewMode === 'presence' ? (
          <div className="presence-subbar">
            <div className="tools presence-tabs" role="group" aria-label="Filter by presence">
              {(['ALL', 'PRESENT', 'INSIDE', 'OUT', 'ABSENT'] as StatusFilter[]).map(tab => (
                <button
                  key={tab}
                  type="button"
                  aria-pressed={statusFilter === tab}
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
        ) : (
          <div className="presence-subbar">
            <div className="report-legend" aria-label="Working hour status legend">
              <span className="legend-item meets"><i />7:45 – 8:15 Hours</span>
              <span className="legend-item needs"><i />Less Than 7:45 Hours</span>
              <span className="legend-item exceeds"><i />Greater Than 8:15 Hours</span>
            </div>
            <div className="tools presence-tabs" role="group" aria-label="Filter report rows">
              {([
                ['ALL', `All (${rs?.total ?? 0})`],
                ['in_now', `In now (${rs?.in_now ?? 0})`],
                ['meets', `7:45–8:15 (${rs?.meets ?? 0})`],
                ['needs_attention', `< 7:45 (${rs?.needs_attention ?? 0})`],
                ['exceeds', `> 8:15 (${rs?.exceeds ?? 0})`],
                ['incomplete', `Incomplete (${rs?.incomplete ?? 0})`],
              ] as [BandFilter, string][]).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={bandFilter === key}
                  onClick={() => setBandFilter(key)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className={`filters${viewMode === 'report' ? ' daily-filters' : ''}`}>
          {viewMode === 'report' && (
            <label>
              Report date
              <input
                type="date"
                value={reportDate}
                onChange={e => e.target.value && setReportDate(e.target.value)}
              />
            </label>
          )}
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

        {notice && (
          <p className="notice-ok" role="status">
            {notice}
          </p>
        )}
        {(viewMode === 'report' ? reportQuery.error : error) && (
          <p className="warning" role="alert">
            {viewMode === 'report' ? reportQuery.error : error}
          </p>
        )}

        {viewMode === 'presence' && !filteredPresence.length && !error && (
          <div className="empty">
            <UserCheck />
            <h3>{busy ? 'Computing today’s presence…' : 'No matching employees'}</h3>
            <p>Try selecting All or clearing your search filter.</p>
          </div>
        )}

        {viewMode === 'presence' && !!filteredPresence.length && (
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
                {filteredPresence.map(row => (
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

        {viewMode === 'report' && !filteredReport.length && !reportQuery.error && (
          <div className="empty">
            <FileSpreadsheet />
            <h3>{reportQuery.busy ? 'Generating daily attendance report…' : 'No matching report rows'}</h3>
            <p>Select another date or clear your filters.</p>
          </div>
        )}

        {viewMode === 'report' && !!filteredReport.length && (
          <div className="scroll">
            <table className="daily-report-table">
              <thead>
                <tr>
                  <th>S.No</th>
                  <th>Date</th>
                  <th>Employee</th>
                  <th>In</th>
                  <th>Out</th>
                  <th>Gross</th>
                  <th>Break</th>
                  <th>Surplus</th>
                  <th>Shortfall</th>
                  <th>Net</th>
                  <th>Working Hour Status</th>
                  <th>Attendance Status</th>
                  <th>Remarks</th>
                  <th>Punch Status</th>
                  <th>Edit</th>
                </tr>
              </thead>
              <tbody>
                {filteredReport.map(row => (
                  <tr key={row.id} className={`band-${row.band}`}>
                    <td>{row.sno}</td>
                    <td>{row.date}</td>
                    <td>
                      <button
                        type="button"
                        className="person"
                        onClick={() => timeline({ employee: row.id, label: row.employee })}
                      >
                        <div className="person-details">
                          <div className="name-line">
                            <span className="employee-name">{row.employee}</span>
                            <small>{row.code}</small>
                          </div>
                        </div>
                      </button>
                    </td>
                    <td>{row.punch_in}</td>
                    <td>{row.is_in ? <span className="ok"><LogIn />In now</span> : row.punch_out}</td>
                    <td>{row.gross_duration}</td>
                    <td>{row.break_duration}</td>
                    <td>{row.surplus}</td>
                    <td>{row.shortfall}</td>
                    <td><strong>{row.net_duration}</strong></td>
                    <td>
                      <span className={`band-pill band-${row.band}`}>
                        {row.working_hour_status}
                      </span>
                    </td>
                    <td>{row.attendance_status}</td>
                    <td className="remarks-cell" title={row.remarks}>{row.remarks || '—'}</td>
                    <td>
                      <span className={row.punch_status === 'Complete' ? 'ok' : 'muted'}>
                        {row.punch_status}
                      </span>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="link"
                        onClick={() => {
                          setNotice('')
                          setEditingRow(row)
                        }}
                      >
                        <Pencil />
                        Note
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <DailyNoteModal
        row={editingRow}
        onClose={() => setEditingRow(null)}
        onSaved={() => {
          setEditingRow(null)
          setNotice('Daily status & remarks saved')
          refresh()
        }}
      />
    </div>
  )
}
