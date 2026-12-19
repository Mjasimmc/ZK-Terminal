import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, X } from 'lucide-react'
import type { Punch } from '../../shared/contracts'
import { stamp } from '../../shared/time'
import { saveCorrection } from './corrections'

type Props = {
  punch: Punch | null
  onClose: () => void
  onSaved: () => void
}

function toLocalInputValue(iso?: string | null): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
  )
}

export function ReviewModal({ punch, onClose, onSaved }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [correctedTime, setCorrectedTime] = useState('')
  const [reason, setReason] = useState('')
  const [operator, setOperator] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (punch) {
      if (!dialog.open) dialog.showModal()
    } else if (dialog.open) {
      dialog.close()
    }
  }, [punch])

  useEffect(() => {
    if (!punch) return
    setCorrectedTime(toLocalInputValue(punch.correction || punch.at))
    setReason(punch.reason ?? '')
    setOperator('')
    setError('')
    setSubmitting(false)
  }, [punch])

  if (!punch) return <dialog ref={dialogRef} className="review-modal" />

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    if (!punch || submitting) return
    setError('')

    const parsed = new Date(correctedTime)
    if (!correctedTime || Number.isNaN(parsed.getTime())) {
      setError('Enter a valid corrected date and time.')
      return
    }
    if (!reason.trim()) {
      setError('Enter a reason for the local correction.')
      return
    }
    if (!operator.trim()) {
      setError('Enter the operator name or ID.')
      return
    }

    setSubmitting(true)
    try {
      await saveCorrection({
        event_id: punch.id,
        corrected_at: parsed.toISOString(),
        reason: reason.trim(),
        operator: operator.trim(),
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
      aria-labelledby="review-modal-title"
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
            <h2 id="review-modal-title">Review Attendance Record</h2>
            <small>Save a local time correction without altering the original terminal log.</small>
          </div>
          <button
            type="button"
            className="plain"
            disabled={submitting}
            onClick={onClose}
            aria-label="Close review modal"
          >
            <X />
          </button>
        </div>

        <div className="modal-summary">
          <div>
            <span>Employee</span>
            <strong>
              {punch.name || 'Unknown'} ({punch.code})
            </strong>
          </div>
          <div>
            <span>Original device time</span>
            <strong>{punch.raw}</strong>
          </div>
          <div>
            <span>Device &amp; Event</span>
            <strong>
              {punch.device} · {punch.direction || 'Punch'}
            </strong>
          </div>
          <div>
            <span>Current local correction</span>
            <strong>{punch.correction ? stamp(punch.correction) : 'None'}</strong>
          </div>
        </div>

        {punch.reason && (
          <p className="review-previous-reason">
            <span>Previous reason:</span> {punch.reason}
          </p>
        )}

        <fieldset className="modal-fields" disabled={submitting}>
          <label>
            Corrected time (PC)
            <input
              name="time"
              type="datetime-local"
              step="1"
              value={correctedTime}
              onChange={e => setCorrectedTime(e.target.value)}
              required
            />
          </label>
          <label>
            Operator
            <input
              name="operator"
              value={operator}
              onChange={e => setOperator(e.target.value)}
              placeholder="Operator name or ID"
              required
              maxLength={80}
            />
          </label>
          <label className="full-span">
            Reason
            <input
              name="reason"
              value={reason}
              onChange={e => setReason(e.target.value)}
              placeholder="Reason for local adjustment"
              required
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
            {submitting ? 'Saving…' : 'Save locally'}
          </button>
        </div>
      </form>
    </dialog>
  )
}
