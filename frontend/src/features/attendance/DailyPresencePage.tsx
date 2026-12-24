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
type BandFilter = 'ALL' | 'in_now' | 'missed_out' | 'meets' | 'needs_attention' | 'exceeds' | 'incomplete'

const isBlank = (v: string) => !v || v === '-' || v === '—'
const blank = (v: string) => (isBlank(v) ? '—' : v)
const isZero = (v: string) => v === '0:00' || v === '00:00' || isBlank(v)

function shiftIsoDate(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  if (!y || !m || !d) return iso
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10)
}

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
  const { value: departmentOptions } = useQuery<string[]>('departments', revision)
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
    const set = new Set<string>(departmentOptions ?? [])
    for (const row of value?.rows ?? []) {
      if (row.department) set.add(row.department)
    }
    for (const row of reportQuery.value?.rows ?? []) {
      if (row.department) set.add(row.department)
    }
    return [...set].sort((a, b) => a.localeCompare(b))
  }, [departmentOptions, value?.rows, reportQuery.value?.rows])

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
      if (bandFilter === 'missed_out' && !row.missed_out) return false
      if (bandFilter === 'meets' && row.band !== 'meets') return false
      if (bandFilter === 'needs_attention' && row.band !== 'needs_attention') return false
      if (bandFilter === 'exceeds' && row.band !== 'exceeds') return false
      if (bandFilter === 'incomplete' && (row.punch_count === 0 || row.punch_status !== 'Incomplete')) return false
      return true
    })
  }, [reportQuery.value?.rows, bandFilter])

  const s = value?.summary
  const rs = reportQuery.value?.summary
  const yesterdayDate = shiftIsoDate(system.today, -1)
  const isReportView = viewMode === 'report'
  const isReportToday = reportQuery.value ? reportQuery.value.as_of !== null : reportDate === system.today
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
          <strong>{isReportView ? (rs?.total ?? '—') : (s?.enrolled ?? '—')}</strong>
        </article>
        <article>
          <div className="row"><span>{isReportView && !isReportToday ? 'Punched' : 'Punched today'}</span><Clock /></div>
          <strong>{isReportView ? (rs?.punched ?? '—') : (s?.present ?? '—')}</strong>
        </article>
        <article>
          <div className="row"><span>{isReportView && !isReportToday ? 'Missed out' : 'Inside now'}</span><LogIn /></div>
          <strong>{isReportView ? (isReportToday ? (rs?.in_now ?? '—') : (rs?.missed_out ?? '—')) : (s?.inside ?? '—')}</strong>
        </article>
        <article>
          <div className="row"><span>Absent</span><UserX /></div>
          <strong>{isReportView ? (rs?.absent ?? '—') : (s?.absent ?? '—')}</strong>
        </article>
      </div>

      <section className="panel presence-panel">
        <div className="row presence-heading">
          <div>
            <h2>{viewMode === 'report' ? 'Daily Attendance Report' : 'Presence roster'}</h2>
            <small>
              {viewMode === 'report'
                ? `${reportQuery.value?.display_date ?? reportDate}${reportQuery.value?.as_of ? ` (as of ${reportQuery.value.as_of})` : ''} · ${filteredReport.length} of ${rs?.total ?? 0} employees · ${rs?.total_punches ?? 0} punches`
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
                ['missed_out', `Missed Out (${rs?.missed_out ?? 0})`],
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
              <div className="date-quick">
                <input
                  type="date"
                  value={reportDate}
                  onChange={e => e.target.value && setReportDate(e.target.value)}
                />
                <button
                  type="button"
                  aria-pressed={reportDate === system.today}
                  onClick={() => setReportDate(system.today)}
                >
                  Today
                </button>
                <button
                  type="button"
                  aria-pressed={reportDate === yesterdayDate}
                  onClick={() => setReportDate(yesterdayDate)}
                >
                  Yesterday
                </button>
              </div>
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
                  <th className="col-sno">#</th>
                  <th className="col-date">Date</th>
                  <th className="col-employee">Employee</th>
                  <th className="col-time">In</th>
                  <th className="col-time">Out</th>
                  <th className="col-num">Count</th>
                  <th className="col-num">Gross</th>
                  <th className="col-num">Break</th>
                  <th className="col-num">Surplus</th>
                  <th className="col-num">Shortfall</th>
                  <th className="col-num">Net</th>
                  <th>Working Hours</th>
                  <th>Attendance</th>
                  <th className="col-remarks">Remarks</th>
                  <th>Punch Status</th>
                  <th className="col-edit">Edit</th>
                </tr>
              </thead>
              <tbody>
                {filteredReport.map(row => (
                  <tr key={row.id} className={`band-${row.band}`}>
                    <td className="col-sno">{row.sno}</td>
                    <td className="col-date">{row.date}</td>
                    <td className="col-employee">
                      <button
                        type="button"
                        className="report-person"
                        title={`${row.employee} (${row.code})`}
                        onClick={() => timeline({ employee: row.id, label: row.employee })}
                      >
                        <span className="employee-name">{row.employee}</span>
                        <small className="employee-code">{row.code}</small>
                      </button>
                    </td>
                    <td className={`col-time${isBlank(row.punch_in) ? ' is-empty' : ''}`}>{blank(row.punch_in)}</td>
                    <td className={`col-time${!row.is_in && !row.missed_out && isBlank(row.punch_out) ? ' is-empty' : ''}`}>
                      {row.is_in ? (
                        <span className="ok"><LogIn />In now</span>
                      ) : row.missed_out ? (
                        <span className="band-pill band-missed_out">Missed out</span>
                      ) : (
                        blank(row.punch_out)
                      )}
                    </td>
                    <td className={`col-num${row.punch_count === 0 ? ' is-zero' : ''}`}>
                      {row.punch_count > 0 ? row.punch_count : '—'}
                    </td>
                    <td className={`col-num${isZero(row.gross_duration) ? ' is-zero' : ''}`}>{blank(row.gross_duration)}</td>
                    <td className={`col-num${isZero(row.break_duration) ? ' is-zero' : ''}`}>{blank(row.break_duration)}</td>
                    <td className={`col-num surplus${isZero(row.surplus) ? ' is-zero' : ''}`}>{blank(row.surplus)}</td>
                    <td className={`col-num shortfall${isZero(row.shortfall) ? ' is-zero' : ''}`}>{blank(row.shortfall)}</td>
                    <td className={`col-num net${isZero(row.net_duration) ? ' is-zero' : ''}`}>{blank(row.net_duration)}</td>
                    <td>
                      {row.working_hour_status === '-' ? (
                        <span className="dash">—</span>
                      ) : (
                        <span className={`band-pill band-${row.band}`}>
                          {row.working_hour_status}
                        </span>
                      )}
                    </td>
                    <td>
                      <span className={`att-status att-${row.attendance_status.toLowerCase().replace(/[^a-z]+/g, '-')}`}>
                        {row.attendance_status}
                      </span>
                    </td>
                    <td className="col-remarks" title={row.remarks}>
                      {row.remarks ? row.remarks : <span className="dash">—</span>}
                    </td>
                    <td>
                      {row.punch_status === '-' ? (
                        <span className="dash">—</span>
                      ) : (
                        <span className={`punch-pill ${row.punch_status === 'Complete' ? 'complete' : 'incomplete'}`}>
                          {row.punch_status}
                        </span>
                      )}
                    </td>
                    <td className="col-edit">
                      <button
                        type="button"
                        className="link note-btn"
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
