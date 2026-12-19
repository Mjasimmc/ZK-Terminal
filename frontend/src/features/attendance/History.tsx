import { useState } from 'react'
import { Download, Inbox, Pause, Play } from 'lucide-react'
import type { Filter, Props, Punch } from '../../shared/contracts'
import { stamp } from '../../shared/time'
import { apiPath } from '../../services/http'
import { saveCorrection } from './corrections'
import { useQuery, useSearch } from '../../services/useQuery'

type Page = {rows: Punch[]; more: boolean}

function Correction({p, refresh}: {p: Punch; refresh: () => void}) {
  const [note, setNote] = useState('')
  return <details><summary>{p.correction ? stamp(p.correction) : 'Review'}</summary>
    <form className="correction" onSubmit={async e => {
      e.preventDefault()
      const data = new FormData(e.currentTarget)
      try {
        await saveCorrection({
          event_id: p.id, corrected_at: new Date(String(data.get('time'))).toISOString(),
          reason: data.get('reason'), operator: data.get('operator'),
        })
        setNote('Correction saved'); refresh()
      } catch (err) { setNote((err as Error).message) }
    }}>
      <small>{p.reason}</small>
      <label>Corrected time (PC)<input name="time" type="datetime-local" step="1" required /></label>
      <label>Reason<input name="reason" required maxLength={300} /></label>
      <label>Operator<input name="operator" required maxLength={80} /></label>
      <button>Save locally</button><small>{note}</small>
    </form>
  </details>
}

export function History({system, revision, refresh, mode, filter, timeline}: Props & {
  mode: 'Overview'|'History'|'Live'; filter: Filter; timeline: (filter: Filter) => void
}) {
  const history = mode === 'History'
  const live = mode === 'Live'
  const [paused, setPaused] = useState<Page>()
  const [params, setParams] = useState({start:system.today, end:system.today, device:'', punch:'', department:'', order:'desc'})
  const [search, setSearch] = useState('')
  const [stack, setStack] = useState<string[]>([])
  const term = useSearch(search)
  const department = useSearch(params.department)
  const query = new URLSearchParams(history ? {...params, department, search:term} : {live:'true'})
  if (!params.punch) query.delete('punch')
  if (history && filter.employee) query.set('employee', filter.employee)
  const base = 'history?' + query
  const path = base + '&limit=' + (history ? 50 : live ? 100 : 8) + (stack.at(-1) || '')
  const {value, busy, error} = useQuery<Page>(path, revision, !paused)
  const data = paused ?? value
  const change = (key: string, value: string) => {setParams(p => ({...p,[key]:value})); setStack([])}
  const last = data?.rows.at(-1)
  return <section className="panel history">
    <div className="row"><h2>{history ? filter.label || 'Attendance records' : live ? 'Incoming punches' : 'Recent punches'}</h2>
    <div className="tools">
      {filter.employee && history && <button className="link" onClick={() => timeline({})}>All employees</button>}
      {live && <button className="plain" disabled={!value} onClick={() => setPaused(paused ? undefined : value)}>
        {paused ? <><Play /> Resume</> : <><Pause /> Pause display</>}</button>}
      {history && ['csv','xlsx'].map(type => <a key={type} href={apiPath(base) + '&export=' + type}><Download />{type.toUpperCase()}</a>)}
    </div></div>
    {history && <div className="filters">
      <label>From<input type="date" value={params.start} onChange={e => change('start', e.target.value)} /></label>
      <label>Through<input type="date" value={params.end} onChange={e => change('end', e.target.value)} /></label>
      <label>Employee<input placeholder="Name or ID" value={search} onChange={e => {setSearch(e.target.value);setStack([])}} /></label>
      <label>Department<input placeholder="Any" value={params.department} onChange={e => change('department', e.target.value)} /></label>
      <label>Device<select value={params.device} onChange={e => change('device', e.target.value)}>
        <option value="">All devices</option>{system.devices.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
      </select></label>
      <label>Raw punch code<input type="number" placeholder="Any" value={params.punch} onChange={e => change('punch', e.target.value)} /></label>
      <label>Time order<select value={params.order} onChange={e => change('order', e.target.value)}>
        <option value="desc">Newest first</option><option value="asc">Oldest first</option></select></label>
    </div>}
    {paused && <p>Display paused. Collection continues. Resume to see the latest 100 arrivals.</p>}
    {error && <p className="warning">{error}</p>}
    {!data?.rows.length && !error && <div className="empty"><Inbox /><h3>{busy ? 'Reading local records…' : 'No punches to display'}</h3>
      <p>{history ? 'Try another date range or clear filters.' : 'Newly stored records will appear here automatically.'}</p></div>}
    {!!data?.rows.length && <div className="scroll"><table><thead><tr><th>Employee</th><th>Department</th>
      <th>Original device time</th><th>Device</th><th>Event</th>{history && <><th>Codes P / S</th><th>Local correction</th></>}
    </tr></thead><tbody>{data.rows.map(row => <tr key={row.id}>
      <td><button className="person" onClick={() => timeline({employee:row.member, label:row.name || row.code})}>
        <span>{(row.name || row.code).slice(0,2).toUpperCase()}</span>
        <div>{row.name || 'Unknown'}<small>{row.code}</small></div>
      </button></td>
      <td data-label="Department">{row.department || 'Unassigned'}</td><td data-label="Original time">{row.raw}</td><td data-label="Device">{row.device}</td>
      <td data-label="Event"><span className={row.direction ? 'ok' : 'muted'}>{row.direction || 'Punch'}</span></td>
      {history && <><td data-label="Codes P / S">{row.punch ?? '—'} / {row.status ?? '—'}</td><td data-label="Local correction"><Correction p={row} refresh={refresh} /></td></>}
    </tr>)}</tbody></table></div>}
    {history && <div className="row pager"><small>Page {stack.length+1} · Original time · {system.timezone} reporting dates</small>
      <div className="tools">
        <button className="plain" disabled={!stack.length || busy} onClick={() => setStack(s => s.slice(0,-1))}>Previous</button>
        <button className="plain" disabled={!data?.more || busy} onClick={() => last && setStack(s => [...s,
          '&after=' + encodeURIComponent(last.at) + '&key=' + last.id])}>Next</button>
      </div></div>}
  </section>
}
