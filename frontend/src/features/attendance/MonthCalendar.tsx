import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { CalendarCheck, Check, ChevronLeft, ChevronRight, Clock3, MessageSquareText } from 'lucide-react'
import type { Props } from '../../shared/contracts'
import { useQuery } from '../../services/useQuery'
import { EmployeePicker, type PickerProps } from './EmployeePicker'
import { DayDetails } from './DayDetails'
import { durationText } from './PermissionRange'
import {
  calendarDates, dateLabel, dayHours, dayStatus, formatMinutes, monthOffset, permissionInfo,
  statuses, summary, WFH_MINUTES, type Day, type DayNote,
} from './calendar'

type CalendarProps = Props & PickerProps & { month: string; setMonth: (month: string) => void }
type Days = Record<string, Day>
const weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export function MonthCalendar({system, month, setMonth, revision, refresh, ...picker}: CalendarProps) {
  const {employee, name} = picker
  const {today} = system
  const path = 'attendance-calendar?' + new URLSearchParams({employee, month})
  const {value, busy, error} = useQuery<Days>(path, revision, !!employee)
  const currentMonth = today.slice(0, 7) + '-01'
  const dates = calendarDates(month)
  const [selected, setSelected] = useState('')
  const [focusedDate, setFocusedDate] = useState('')
  const [notice, setNotice] = useState('')
  const [edit, setEdit] = useState<{source: Days; updated: Days}>()
  const grid = useRef<HTMLDivElement>(null)
  const days = edit && value === edit.source ? edit.updated : value
  const inMonth = (date: string) => date.slice(0, 7) === month.slice(0, 7)
  const tabDate = inMonth(focusedDate) ? focusedDate : currentMonth === month ? today : month
  const title = dateLabel(month, {month: 'long', year: 'numeric'})
  const loading = picker.loading || (!!employee && !value && busy)
  const counts = {Present: 0, Absent: 0, Holiday: 0, Leave: 0, Permission: 0}
  let totalMinutes = 0
  const extra = new Set<'WFH' | 'Half Present'>()
  for (const [date, day] of Object.entries(days ?? {})) {
    if (date > today) continue
    const status = dayStatus(day)
    if (status === 'Half Present' || status === 'WFH') {
      counts.Present++
      extra.add(status)
    } else if (status !== 'No record') counts[status]++
    if (day.note?.attendance_status === 'Permission') counts.Permission++
    if (day.total_minutes != null) totalMinutes += day.total_minutes
    else if (day.note?.attendance_status === 'WFH') totalMinutes += WFH_MINUTES
  }

  useEffect(() => {
    setNotice('')
    setEdit(undefined)
  }, [employee, month])

  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(''), 3200)
    return () => window.clearTimeout(timer)
  }, [notice])

  function saved(note: DayNote) {
    if (value) {
      const existing = days?.[selected]
      const prevMinutes = existing?.total_minutes ?? 0
      const nextMinutes = note.attendance_status === 'WFH' ? Math.max(prevMinutes, WFH_MINUTES) : existing?.total_minutes
      const nextHours = nextMinutes != null && nextMinutes > 0
        ? formatMinutes(nextMinutes)
        : note.attendance_status === 'WFH'
          ? formatMinutes(WFH_MINUTES)
          : existing?.total_hours
      const day: Day = {
        punches: existing?.punches ?? [],
        note,
        ...(nextMinutes != null ? { total_minutes: nextMinutes } : {}),
        ...(nextHours ? { total_hours: nextHours } : {}),
      }
      setEdit({source: value, updated: {...days, [selected]: day}})
    }
    setNotice('Saved changes for ' + dateLabel(selected, {day: 'numeric', month: 'short'}))
    closeDetails()
    refresh()
  }

  function closeDetails() {
    setSelected('')
    requestAnimationFrame(() => focusDay(selected))
  }

  function focusDay(date: string) {
    setFocusedDate(date)
    grid.current?.querySelector<HTMLButtonElement>('[data-date="' + date + '"]')?.focus()
  }

  function move(e: KeyboardEvent, index: number) {
    const steps: Record<string, number> = {
      ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7, Home: -(index % 7), End: 6 - index % 7,
    }
    if (!(e.key in steps)) return
    e.preventDefault()
    const date = dates[index + steps[e.key]]
    if (date && inMonth(date)) focusDay(date)
  }

  return <>
    <div className="month-totals" role="group" aria-label={title + ' attendance totals and legend'}>
      {summary.map(label => {
        const {icon: Icon, tone} = statuses[label]
        return <div key={label} data-tone={tone}>
          <span><Icon/></span><strong>{days ? counts[label] : '—'}</strong><span>{label}</span>
        </div>
      })}
    </div>
    <section className="month-panel" aria-label="Monthly attendance">
      <div className="calendar-toolbar">
        <EmployeePicker {...picker}/>
        <div className="month-step">
          <button aria-label="Previous month" disabled={month <= '1900-01-01'}
            onClick={() => setMonth(monthOffset(month, -1))}><ChevronLeft/></button>
          <h2 aria-live="polite">{title}</h2>
          <button aria-label="Next month" disabled={month >= '9998-12-01'}
            onClick={() => setMonth(monthOffset(month, 1))}><ChevronRight/></button>
        </div>
        <button className="jump-today" onClick={() => {
          if (currentMonth !== month) { setFocusedDate(today); setMonth(currentMonth) }
          else focusDay(today)
        }}><CalendarCheck/>Today</button>
      </div>
      {error && <p className="warning" role="alert">{error}</p>}
      {!employee && !loading && <p className="month-message">No employees available. Enrol an employee to view attendance.</p>}
      {loading && <p className="loading-month" role="status">Loading attendance…</p>}
      <div ref={grid} className="month-grid" aria-busy={loading}>
        {weekdays.map(label => <span key={label} className="weekday">{label}</span>)}
        {dates.map((date, index) => {
          const number = Number(date.slice(-2))
          if (!inMonth(date)) return <span key={date} className="outside" aria-hidden="true">{number}</span>
          const isToday = date === today
          const future = date > today
          const day = !future ? days?.[date] : undefined
          const permission = permissionInfo(day?.note)
          const status = dayStatus(day)
          const hours = !future && days ? dayHours(day) : ''
          const {tone, icon: Icon} = statuses[status]
          const label = [
            dateLabel(date, {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'}),
            isToday && 'Today', future ? 'Upcoming' : status,
            hours && `${hours}h total`,
            permission && 'Permission · ' + durationText(permission.length), day?.note?.remarks,
          ].filter(Boolean).join(' · ')
          return <button key={date} className="month-day" data-date={date}
            data-tone={tone} aria-current={isToday ? 'date' : undefined} disabled={!days}
            aria-pressed={date === selected} aria-label={label} title={label}
            tabIndex={date === tabDate ? 0 : -1}
            onKeyDown={e => move(e, index)}
            onClick={() => {setSelected(date); setFocusedDate(date); setNotice('')}}>
            <span className="day-main">
              <span className="day-number">{number}</span>
              {isToday && <span className="today-tag">Today</span>}
              {day?.note?.remarks && !isToday && <MessageSquareText className="note-indicator"/>}
              {!future && days && (
                <span className="day-status-row">
                  <span className="status-mark"><Icon/><span>{status}</span></span>
                  {hours && <span className="day-hours">{hours}h</span>}
                </span>
              )}
            </span>
            {permission && <span className="permission-mark" data-tone="permission"
              data-extended={permission.length >= 60 && permission.length % 60 !== 0}>
              <Clock3/><span className="permission-label">Permission · </span>
              <span className="wide-duration">{durationText(permission.length)}</span>
              <span className="small-duration">{durationText(permission.length, true)}</span>
            </span>}
          </button>
        })}
      </div>
      <div className="month-foot">
        {(['No record', ...extra] as const).map(label => {
          const {icon: Icon, tone} = statuses[label]
          return <span key={label} data-tone={tone}><Icon/>{label}</span>
        })}
        <span className="note-key"><MessageSquareText/>Note</span>
        {days && <span className="month-hours-total"><Clock3/>Month total: {formatMinutes(totalMinutes)}h</span>}
        <span>{system.timezone}</span>
      </div>
    </section>
    {notice && <div role="status" className="day-saved"><Check/>{notice}</div>}
    {selected && <DayDetails date={selected} day={days?.[selected]} employee={employee}
      name={name} zone={system.timezone} future={selected > today} close={closeDetails} saved={saved}/>}
  </>
}
