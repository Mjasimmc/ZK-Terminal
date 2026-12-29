function minutes(time: string) {
  const [h, m] = time.split(':').map(Number)
  return h * 60 + m
}

export function duration(start: string, end: string) {
  return start && end && end > start ? minutes(end) - minutes(start) : 0
}

export function durationText(value: number, compact = false) {
  if (!value) return compact ? '—' : 'Time needed'
  const h = Math.floor(value / 60)
  const m = value % 60
  if (compact) return (h ? h + 'h' : '') + (m ? m + 'm' : '')
  return [h ? h + ' hr' : '', m ? m + ' min' : ''].filter(Boolean).join(' ')
}

type Props = {
  start: string
  end: string
  setStart: (value: string) => void
  setEnd: (value: string) => void
}

export function PermissionRange({start, end, setStart, setEnd}: Props) {
  const length = duration(start, end)
  return <div className="permission-range full-span">
    <div>Permission <output>{length ? durationText(length) : '—'}</output></div>
    <label>Start time
      <input type="time" required value={start} onChange={e => setStart(e.target.value)}/>
    </label>
    <label>End time
      <input type="time" required value={end} min={start || undefined} onChange={e => setEnd(e.target.value)}/>
    </label>
    {start && end && !length && <small role="alert">End time must be after start time.</small>}
  </div>
}
