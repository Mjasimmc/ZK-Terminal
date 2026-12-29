import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Check, Clock3, Fingerprint, LogIn, LogOut, X } from 'lucide-react'
import { dateLabel, dayHours, dayStatus, formatMinutes, permissionInfo, statuses, WFH_MINUTES, type Day, type DayNote } from './calendar'
import { attendanceStatuses, saveDailyNote, type AttendanceStatus } from './corrections'
import { duration, durationText, PermissionRange } from './PermissionRange'

type Props = {
  date: string
  employee: string
  name: string
  zone: string
  day?: Day
  future: boolean
  close: () => void
  saved: (note: DayNote) => void
}

export function DayDetails({date, employee, name, day, zone, future, close, saved}: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const status = dayStatus(day)
  const {tone, icon: Icon} = statuses[status]
  const note = day?.note
  const permission = permissionInfo(note)
  const original = note?.attendance_status || (day?.punches.length ? 'Present' : '')
  const [choice, setChoice] = useState<AttendanceStatus | ''>(original)
  const [reason, setReason] = useState(note?.remarks ?? '')
  const [start, setStart] = useState(permission?.start ?? '')
  const [end, setEnd] = useState(permission?.end ?? '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const timed = choice === 'Permission'
  const wfh = choice === 'WFH'
  const reasonField = timed || choice === 'Leave'
  const effectiveHours = wfh
    ? formatMinutes(Math.max(day?.total_minutes ?? 0, WFH_MINUTES))
    : dayHours(day)
  const changed = choice !== original || reason.trim() !== (note?.remarks || '') ||
    (timed && (start !== note?.permission_start || end !== note?.permission_end))

  useEffect(() => {
    const panel = dialog.current!
    panel.showModal()
    return () => panel.close()
  }, [])

  async function save(event: FormEvent) {
    event.preventDefault()
    if (saving || !choice || !changed) return
    const update: DayNote = {
      attendance_status: choice,
      working_hour_status: note?.working_hour_status ?? '',
      remarks: reason.trim(),
      permission_start: timed ? start : '',
      permission_end: timed ? end : '',
    }
    setError('')
    setSaving(true)
    try {
      await saveDailyNote({...update, member: employee, date})
      saved(update)
    } catch (err) {
      setError((err as Error).message)
      setSaving(false)
    }
  }

  return <dialog className="day-details" ref={dialog} aria-labelledby="day-heading"
    onCancel={e => {e.preventDefault(); if (!saving) close()}}
    onClick={e => {if (e.target === dialog.current && !saving) close()}}>
    <form onSubmit={save}>
      <div className="detail-heading">
        <div>
          <small>{dateLabel(date, {weekday: 'long'})}</small>
          <h2 id="day-heading">{dateLabel(date, {day: 'numeric', month: 'long', year: 'numeric'})}</h2>
        </div>
        <button type="button" aria-label="Close day details" disabled={saving} onClick={close}><X/></button>
      </div>
      <strong>{name}</strong>
      <div className="day-badges">
        <span data-tone={tone}><Icon/>{future && !day ? 'Upcoming' : status}</span>
        {effectiveHours && <span className="day-hours-badge"><Clock3/>{effectiveHours}h total</span>}
        {permission && <span data-tone="permission"><statuses.Permission.icon/>
          Permission · {durationText(permission.length)}
        </span>}
      </div>
      <section className="day-punches">
        <h3>Punch times <small>{zone}</small></h3>
        {day?.punches.length ? <ul>{day.punches.map(({time, direction, corrected}, index) => {
          const PunchIcon = direction === 'IN' ? LogIn : direction === 'OUT' ? LogOut : Fingerprint
          return <li key={index}><PunchIcon/>
            {direction === 'IN' ? 'In' : direction === 'OUT' ? 'Out' : 'Punch ' + (index + 1)}
            {corrected && <small>Corrected</small>}
            <time>{time}</time>
          </li>
        })}</ul> : <p>No punches recorded</p>}
      </section>
      {(!future || note) && <>
        <fieldset disabled={saving}>
          <label>Attendance status
            <select value={choice} onChange={e => setChoice(e.target.value as AttendanceStatus)}>
              {!original && <option value="">No record</option>}
              {attendanceStatuses.map(item => <option key={item}>{item}</option>)}
            </select>
          </label>
          {wfh && <small className="wfh-hint">Work from home automatically adds 8:00 hours for this day.</small>}
          {timed && <>
            <PermissionRange {...{start, end, setStart, setEnd}}/>
            {permission && !permission.start && <small>Time range missing. Enter the approved times to save.</small>}
          </>}
          {(reasonField || note?.remarks) && <label>{reasonField ? 'Reason' : 'Remarks'}
            <textarea value={reason} rows={4} maxLength={300}
              placeholder={timed ? 'Reason for permission' : 'Add a reason'}
              onChange={e => setReason(e.target.value)}/>
          </label>}
        </fieldset>
        {error && <p className="warning" role="alert">{error}</p>}
        <div className="day-actions">
          <button type="button" disabled={saving} onClick={close}>Cancel</button>
          <button type="submit" disabled={!choice || !changed || saving || (timed && !duration(start, end))}>
            <Check/>{saving ? 'Saving…' : 'Save changes'}
          </button>
        </div>
      </>}
    </form>
  </dialog>
}
