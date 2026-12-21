import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, X } from 'lucide-react'
import type { DailyReportRow } from '../../shared/contracts'
import { saveDailyNote, type DailyNotePayload } from './corrections'

type Props = {
  row: DailyReportRow | null
  onClose: () => void
  onSaved: () => void
}

const ATTENDANCE_STATUSES: DailyNotePayload['attendance_status'][] = [
  'Present',
  'Permission',
  'Half Present',
  'Leave',
  'WFH',
  'Absent',
]

export function DailyNoteModal({ row, onClose, onSaved }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [attendanceStatus, setAttendanceStatus] =
    useState<DailyNotePayload['attendance_status']>('Present')
  const [workingHourStatus, setWorkingHourStatus] = useState('')
  const [remarks, setRemarks] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (row) {
      if (!dialog.open) dialog.showModal()
    } else if (dialog.open) {
      dialog.close()
    }
  }, [row])

  useEffect(() => {
    if (!row) return
    const current = ATTENDANCE_STATUSES.includes(
      row.attendance_status as DailyNotePayload['attendance_status']
    )
      ? (row.attendance_status as DailyNotePayload['attendance_status'])
      : 'Present'
    setAttendanceStatus(current)
    setWorkingHourStatus(row.working_hour_override || '')
    setRemarks(row.remarks || '')
    setError('')
    setSubmitting(false)
  }, [row])

  if (!row) return <dialog ref={dialogRef} className="review-modal" />

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    if (!row || submitting) return
    setError('')
    setSubmitting(true)
    try {
      await saveDailyNote({
        date: row.iso_date,
        member: row.id,
        attendance_status: attendanceStatus,
        working_hour_status: workingHourStatus.trim(),
        remarks: remarks.trim(),
      })
      onSaved()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="review-modal"
      aria-labelledby="daily-note-modal-title"
      onCancel={e => {
        e.preventDefault()
        if (!submitting) onClose()
      }}
      onClick={e => {
        if (e.target === dialogRef.current && !submitting) onClose()
      }}
    >
      <form className="modal-body" onSubmit={handleSubmit}>
        <div className="row">
          <div>
            <h2 id="daily-note-modal-title">Edit Daily Status &amp; Remarks</h2>
            <small>Update attendance classification and remarks included in the Excel export.</small>
          </div>
          <button
            type="button"
            className="plain"
            disabled={submitting}
            onClick={onClose}
            aria-label="Close daily note modal"
          >
            <X />
          </button>
        </div>

        <div className="modal-summary">
          <div>
            <span>Employee</span>
            <strong>
              {row.employee} ({row.code})
            </strong>
          </div>
          <div>
            <span>Date</span>
            <strong>{row.date}</strong>
          </div>
          <div>
            <span>In / Out</span>
            <strong>
              {row.punch_in} – {row.punch_out}
            </strong>
          </div>
          <div>
            <span>Net Duration</span>
            <strong>{row.net_duration}</strong>
          </div>
        </div>

        <fieldset className="modal-fields" disabled={submitting}>
          <label>
            Attendance Status
            <select
              value={attendanceStatus}
              onChange={e =>
                setAttendanceStatus(e.target.value as DailyNotePayload['attendance_status'])
              }
            >
              {ATTENDANCE_STATUSES.map(status => (
                <option key={status} value={status}>
                  {status}
                </option>
              ))}
            </select>
          </label>
          <label>
            Working Hour Status Override
            <input
              value={workingHourStatus}
              onChange={e => setWorkingHourStatus(e.target.value)}
              placeholder="Auto (or e.g. Redmine)"
              maxLength={60}
            />
          </label>
          <label className="full-span">
            Remarks
            <input
              value={remarks}
              onChange={e => setRemarks(e.target.value)}
              placeholder="e.g. Permission - 1 hour Evening, CL - 1st Half"
              maxLength={300}
            />
          </label>
        </fieldset>

        {error && (
          <p className="warning" role="alert">
            {error}
          </p>
        )}

        <div className="modal-actions">
          <button type="button" className="plain" disabled={submitting} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" disabled={submitting}>
            <CheckCircle2 />
            {submitting ? 'Saving…' : 'Save note'}
          </button>
        </div>
      </form>
    </dialog>
  )
}
