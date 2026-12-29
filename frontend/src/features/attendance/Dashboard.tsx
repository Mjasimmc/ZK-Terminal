import { useState, type ReactNode } from 'react'
import {
  Activity, CalendarCheck, CalendarDays, ChevronRight, Database, Fingerprint, House,
  LayoutDashboard, Settings, Radio, Radar, RefreshCw, ScanLine, Search, Users, Wifi,
} from 'lucide-react'
import { useQuery } from '../../services/useQuery'
import type { DashboardActivity, Employee, Filter, Punch, System, Totals } from '../../shared/contracts'
import { stamp } from '../../shared/time'
import { ActivityChart, Ring } from './Insights'

const tools = [['Home',House],['Overview',LayoutDashboard],['Live',Radio],['History',CalendarDays],['Employees',Users],['Discover',Radar],['Devices',ScanLine]] as const
export type Page = typeof tools[number][0]
const titles = {
  Home: 'Monitoring overview',
  Overview: 'Daily Presence',
  Live: 'Live Feed',
  History: 'Attendance History',
  Employees: 'Employees & Departments',
  Discover: 'Discover Devices',
  Devices: 'Registered Devices',
}
type Props = {
  page:Page
  children:ReactNode
  navigate:(name:Page, filter?:Filter)=>void
  connected:boolean
  system?:System
  error:string
  revision:number
  refresh:()=>void
}

function Stats({items}:{items:[string,ReactNode][]}) {
  return <div className="payments">{items.map(([key,value])=>
    <div key={key}>{key}<span title={typeof value === 'string' ? value : undefined}>{value ?? '—'}</span></div>)}</div>
}


export function Dashboard({page,children,navigate,connected,system,error,revision,refresh}: Props) {
  const [query, search] = useState('')
  const status = connected ? 'Live updates' : 'Reconnecting'
  const totals = useQuery<Totals>('dashboard',revision)
  const activity = useQuery<DashboardActivity>('dashboard-activity',revision)
  const directory = useQuery<Employee[]>('directory?page=0',revision)
  const history = useQuery<{rows:Punch[];more:boolean}>('history?limit=20',revision)
  const t = totals.value
  const a = activity.value
  const rows = history.value?.rows
  const devices = system?.devices.filter(d=>d.enabled && !d.retired) ?? []
  const online = devices.filter(d=>d.online).length
  const offline = devices.filter(d=>d.online===false).length
  const latest = devices.map(d=>d.last_sync?.finished || '').sort().at(-1)
  const inside = t?.inside == null ? '—' : t.inside+' / '+t.outside
  const metrics = [
    ['Enrolments',t?.employees,'Employees'],
    ['Punched today',t?.people,'Overview'],
    ['Punches today',t?.punches,'History'],
    ['Inside / out',inside,'Overview']
  ] as const
  const notice = totals.error || activity.error || directory.error || history.error

  const deviceRing = system ? <Ring value={String(devices.length)} label="Enabled"
    list={[['Online',online],['Offline',offline],['Connecting',devices.length-online-offline]]}/> : <small>Device status unavailable</small>
  const empty = <small>{history.error || activity.error?'Records unavailable':(history.busy || activity.busy)?'Loading records…':'No punches today'}</small>
  const chart = (bars=false)=>(a || rows) && system ? <ActivityChart rows={rows} hourly={a?.hourly} timezone={system.timezone} bars={bars}/> : empty
  const more = (name: Page, label: string) =>
    <button className="more" aria-label={label} title={label}
      onClick={() => name === 'History' ? navigate(name, {records: true}) : open(name)}>
      <span>{label}</span><ChevronRight/>
    </button>
  const recent = <div className="people">{rows?.length ? rows.slice(0,4).map(row=>
    <div key={row.id}><i><Fingerprint/></i><span>{row.name || row.code}<small>{stamp(row.at)} · {row.device}</small></span></div>) : empty}</div>
  const directions = a ? <Ring value={String(a.punches)} label="Punches" list={[
    ['IN',a.directions.in],['OUT',a.directions.out],['Unknown',a.directions.unknown]
  ]}/> : rows && <Ring value={String(rows.length)} label="Punches" list={[
    ['IN',rows.filter(p=>p.direction==='IN').length],['OUT',rows.filter(p=>p.direction==='OUT').length],
    ['Unknown',rows.filter(p=>!p.direction).length]
  ]}/>

  const matches = tools.filter(([name]) => (name + ' ' + titles[name]).toLowerCase().includes(query.trim().toLowerCase()))

  function open(name: Page) {
    search('')
    navigate(name)
  }

  return <div className={page === 'Home' ? 'hr workforce home-view' : 'hr workforce'}>
    <header className="monitor-header">
      <div className="monitor-status">
        <button onClick={() => open('Live')} title="Live monitoring">
          <i className={connected ? 'is-live' : ''}/>{status}
        </button>
        <button onClick={() => open('Devices')} title="Registered devices">
          <ScanLine/>{system ? online + '/' + devices.length + ' online' : '—'}
        </button>
        <button onClick={() => open('Devices')} title="Storage and backup">
          <Database/>{system?.storage ?? '—'}
        </button>
      </div>
      <button className="monitor-title" onClick={() => open('Home')}>
        <Fingerprint/>
        <span>Eezee Attendance <strong>Monitoring System</strong></span>
      </button>
      <div className="monitor-tools">
        <div className="section-search" onBlur={e => {
          if (!e.currentTarget.contains(e.relatedTarget)) search('')
        }}>
          <Search/>
          <input aria-label="Search sections" placeholder="Search sections…" value={query}
            onChange={e => search(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Escape') search('')
              if (e.key === 'Enter' && matches[0]) open(matches[0][0])
            }}/>
          {query && <div className="section-results">
            {matches.map(([name, Icon]) =>
              <button key={name} onClick={() => open(name)}><Icon/>{titles[name]}</button>)}
            {!matches.length && <small>No sections found</small>}
          </div>}
        </div>
        <button onClick={refresh} title="Refresh" aria-label="Refresh"><RefreshCw/></button>
        <button onClick={() => open('Devices')} title="Device settings" aria-label="Device settings"><Settings/></button>
      </div>
    </header>
    <main className="app-content">
      {error && <p role="alert" className="warning">Local data unavailable. {error}</p>}
      {system && (!system.workers || system.storage !== 'Ready') && <p className="warning" role="alert">
        {!system.workers ? 'A background worker stopped. Check the logs.' : system.storage}</p>}
      {page !== 'History' && page !== 'Home' && <h1>{titles[page]}</h1>}
      {page === 'Home' ?
        <div className="board">
        <h1>{titles.Home}</h1>
        {notice && <p className="warning" role="alert">{notice}</p>}
        <div className="metrics">{metrics.map(([k,v,target])=><button key={k} onClick={()=>navigate(target)}><span className="metric-name">{k}</span><b>{v??'—'}</b></button>)}</div>
        <div className="charts">
          <article><h3>Punches by hour</h3>{chart()}</article>
          <article><h3>Device status</h3>{deviceRing}</article>
        </div>
        <div className="details">
          <article><h3>Recent punches</h3>{recent}</article>
          <article><h3>Last sync</h3><small>{stamp(latest)}</small><Stats items={devices.slice(0,3).map(d=>[d.name,d.last_sync?.records])}/></article>
          <article><h3>Punch direction</h3>{directions || empty}</article>
        </div>
        <article className="quick"><h3>Quick actions</h3><div>{tools.slice(1).map(([name,Icon])=><button key={name} onClick={()=>navigate(name)}><Icon/>{name}</button>)}<button onClick={refresh}><RefreshCw/>Refresh</button></div></article>
        </div>
        : <section className="workspace" key={page} aria-label={titles[page]}>{children}</section>}
    </main>
    <nav className="monitor-dock" aria-label="Main navigation">
      {tools.map(([name, Icon]) =>
        <button key={name} title={titles[name]} aria-label={titles[name]}
          aria-current={page === name ? 'page' : undefined} onClick={() => open(name)}>
          <Icon/><span>{name}</span>
        </button>)}
    </nav>
    <aside className="home-modules left-wing" aria-label="Workforce monitoring">
      <section className="module"><h2><i><Users/></i>Employees</h2>
        <div className="pair"><div>Enrolments<b>{t?.employees??'—'}</b></div><div>Punched today<b>{t?.people??'—'}</b></div></div>
        <h3>Device directory</h3><div className="people">{directory.value?.length ? directory.value.slice(0,3).map(p=>
          <div key={p.id}><i>{(p.name||p.code).slice(0,2).toUpperCase()}</i><span>{p.name||p.code}<small>{p.department||'Unassigned'} · {p.code}</small></span></div>):
          <small>{directory.error?'Directory unavailable':directory.busy?'Loading…':'No enrolments'}</small>}</div>
        {more('Employees','View employees')}</section>
      <section className="module"><h2><i><CalendarCheck/></i>Attendance</h2>
        {t?.inside!=null && t.outside!=null ? <Ring label="Today" value={String(t.people)} list={[['Inside',t.inside],['Out',t.outside]]}/>:
          <small>{t?.people?'Direction verification required':t?'No punches today':'Direction unavailable'}</small>}
        <h3>Punches</h3>{chart(true)}{more('Overview','Attendance overview')}</section>
      <section className="module"><h2><i><Database/></i>Local storage</h2>
        <Stats items={[['MongoDB',system?.storage],['Stored punches',a?.stored_punches],['Pending',system?.pending],['Workers',system && (system.workers?'Running':'Stopped')],['Backup',system?.backup]]}/>
        {more('Devices','Devices and backup')}</section>
    </aside>
    <aside className="home-modules right-wing" aria-label="System monitoring">
      <section className="module"><h2><i><ScanLine/></i>Devices</h2>
        {deviceRing}<Stats items={[['Last sync',stamp(latest)],['Saved devices',system?.devices.length]]}/>
        {more('Devices','Manage devices')}</section>
      <section className="module"><h2><i><Radio/></i>Live monitoring</h2>
        <h3><Wifi/>{status}</h3><Stats items={devices.slice(0,4).map(d=>[d.name,d.phase || 'Connecting'])}/>
        {!devices.length && <small>{system?'No enabled devices':'Device status unavailable'}</small>}
        <h3>Last contact</h3><small>{stamp(devices.map(d=>d.communication||'').sort().at(-1))}</small>
        {more('Live','View incoming punches')}</section>
      <section className="module"><h2><i><Activity/></i>History</h2>
        <div className="pair"><div>Today’s punches<b>{t?.punches??'—'}</b></div><div>Corrections<b>{a?.corrections??rows?.filter(p=>p.correction).length??'—'}</b></div></div>
        <h3>Records by device</h3>
        <div className="scores">{a?.by_device.length ? a.by_device.slice(0,4).map(({device:name,count:n})=>
          <div key={name}><strong>{name}</strong><span><i style={{width:(a.punches?n/a.punches*100:0)+'%'}}/></span>{n}</div>
        ) : rows?.length ? [...new Set(rows.map(p=>p.device))].slice(0,4).map(name=>{
          const n = rows.filter(p=>p.device===name).length
          return <div key={name}><strong>{name}</strong><span><i style={{width:n/rows.length*100+'%'}}/></span>{n}</div>
        }):empty}</div>
        {more('History','Review and export records')}</section>
    </aside>
  </div>
}
