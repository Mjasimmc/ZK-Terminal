import { lazy, Suspense, useState } from 'react'
import { Activity, CalendarDays, CheckCheck, Database, Fingerprint, History as Clock, LayoutDashboard,
  Radio, RefreshCw, ScanLine, ShieldCheck, Users, Wifi } from 'lucide-react'
import { useEvents } from '../../services/useEvents'
import { useQuery } from '../../services/useQuery'
import { stamp } from '../../shared/time'
import type { Filter, System, Totals } from '../../shared/contracts'
import { History } from './History'

const Devices = lazy(() => import('../devices/Devices'))
const Employees = lazy(() => import('../employees/Employees'))

const pages = { Overview: LayoutDashboard, Live: Radio, History: Clock, Employees: Users, Devices: ScanLine }
type Page = keyof typeof pages

function Metrics({system, revision}: {system: System; revision: number}) {
  const {value, error} = useQuery<Totals>('dashboard', revision)
  const cards = [
    {title:'Enrolments', icon:Users, number:value?.employees, note:'Across device directories'},
    {title:'Punched today', icon:CheckCheck, number:value?.people, note:'Distinct enrolments'},
    {title:'Punches today', icon:Fingerprint, number:value?.punches, note:'Original attendance events'},
    {title:'Inside / checked out', icon:Activity, number:value?.inside == null ? null : value.inside + ' / ' + value.outside,
      note: value?.inside == null ? 'Requires verified direction' : 'Last verified event today'},
  ]
  return <>
    {error && <p className="warning">{error}</p>}
    <div className="cards">{cards.map(({title, icon: Icon, number, note}) => <article className="panel" key={title}>
      <div className="row"><span>{title}</span><Icon /></div><strong>{number ?? '—'}</strong><small>{note}</small>
    </article>)}</div>
    <small>Today in {system.timezone}. Each terminal and employee ID pair counts separately.</small>
  </>
}

export function AttendanceOverview() {
  const {revision,connected,refresh} = useEvents()
  const {value: system, error} = useQuery<System>('system', revision)
  const [page, setPage] = useState<Page>('Overview')
  const [filter, setFilter] = useState<Filter>({})
  const devices = system?.devices.filter(d => !d.retired && d.enabled) ?? []
  const online = devices.filter(d => d.online).length
  const latest = devices.map(d => d.last_sync?.finished || '').sort().at(-1)
  const timeline = (f: typeof filter) => {setPage('History');setFilter(f)}
  const date = system ? new Date(system.today + 'T12:00:00').toLocaleDateString('en-GB',
    {weekday:'short', day:'numeric', month:'short', year:'numeric'}) : '—'

  return <div className="layout">
    <aside>
      <div className="brand"><Fingerprint />Eezee</div>
      <nav>{(Object.keys(pages) as Page[]).map(name => {
        const Icon = pages[name]
        return <button key={name} aria-current={page === name ? 'page' : undefined}
          onClick={() => {setFilter({});setPage(name)}}><Icon />{name}</button>
      })}</nav>
      <footer><ShieldCheck /><div>Read-only access<small>Local workspace</small></div></footer>
    </aside>
    <main>
      <header><div className="row"><span className="date"><CalendarDays />{date}</span>
        <span className={connected ? 'ok' : 'muted'}><i />{connected ? 'Live updates' : 'Reconnecting'}</span></div>
        <div className="row"><h1>{page === 'Overview' ? 'Attendance overview' : page === 'Live' ? 'Live monitoring' : page}</h1>
          <button className="plain" onClick={refresh}><RefreshCw />Refresh</button></div>
      </header>
      {error && <p className="warning">Local service unavailable. Showing the last available state.</p>}
      {!system && !error && <p>Connecting to the local service…</p>}
      {system && <Suspense fallback={<p role="status">Loading...</p>}>
        {(!system.workers || system.storage !== 'Ready') && <p className="warning">
          {!system.workers ? 'A background worker stopped. Check the logs.' : system.storage}</p>}
        {page === 'Overview' && <>
          <Metrics system={system} revision={revision} />
          <div className="strip">
            <span><Wifi />{online} online · {devices.filter(d => d.online === false).length} offline · {devices.filter(d => d.online == null).length} connecting</span>
            <span><Database />{system.storage === 'Ready' ? 'MongoDB ready' : 'Storage alert'} · {system.pending} pending</span>
            <span><Clock />Last sync {stamp(latest)}</span>
          </div>
          {!devices.length && <section className="welcome row"><div><h2>Connect your first terminal</h2>
            <p>Test the connection and start collecting attendance locally.</p></div>
            <button onClick={() => setPage('Devices')}>Set up devices</button></section>}
        </>}
        {(page === 'Overview' || page === 'Live' || page === 'History') &&
          <History key={page + filter.employee} mode={page} system={system} revision={revision} filter={filter}
            refresh={refresh} timeline={timeline} />}
        {page === 'Employees' && <Employees system={system} revision={revision} refresh={refresh} timeline={timeline} />}
        {page === 'Devices' && <Devices system={system} refresh={refresh} />}
      </Suspense>}
    </main>
  </div>
}
