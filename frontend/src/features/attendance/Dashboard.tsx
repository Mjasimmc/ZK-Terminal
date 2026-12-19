import { useState, type ReactNode } from 'react'
import { Activity, ChevronRight, Database, Fingerprint, House, LayoutDashboard, Search, Settings, Users, Radio, Radar, ScanLine, History, RefreshCw, CalendarCheck, Wifi } from 'lucide-react'
import { useQuery } from '../../services/useQuery'
import type { Employee, Punch, System, Totals } from '../../shared/contracts'
import { stamp } from '../../shared/time'
import { ActivityChart, Ring } from './Insights'

const tools = [['Home',House],['Overview',LayoutDashboard],['Live',Radio],['History',History],['Employees',Users],['Discover',Radar],['Devices',ScanLine]] as const
export type Page = typeof tools[number][0]
const titles = {
  Home: 'Dashboard',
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
  navigate:(name:Page)=>void
  connected:boolean
  system?:System
  error:string
  revision:number
  refresh:()=>void
}

function Stats({items}:{items:[string,ReactNode][]}) {
  return <div className="payments">{items.map(([key,value])=>
    <div key={key}>{key}<span>{value ?? '—'}</span></div>)}</div>
}

export function Dashboard({page,children,navigate:open,connected,system,error,revision,refresh}:Props) {
  const [query,search] = useState('')
  function navigate(name:Page) {
    search('')
    open(name)
  }
  const matches = tools.filter(([name])=>name.toLowerCase().includes(query.trim().toLowerCase()))
  const totals = useQuery<Totals>('dashboard',revision)
  const directory = useQuery<Employee[]>('directory?page=0',revision)
  const history = useQuery<{rows:Punch[];more:boolean}>('history?limit=100',revision)
  const t = totals.value
  const rows = history.value?.rows
  const devices = system?.devices.filter(d=>d.enabled && !d.retired) ?? []
  const online = devices.filter(d=>d.online).length
  const offline = devices.filter(d=>d.online===false).length
  const latest = devices.map(d=>d.last_sync?.finished || '').sort().at(-1)
  const inside = t?.inside == null ? '—' : t.inside+' / '+t.outside
  const metrics = [
    ['Enrolments',t?.employees,'Directory','Employees'],
    ['Punched today',t?.people,'Enrolments','Overview'],
    ['Punches today',t?.punches,'Records','History'],
    ['Inside / out',inside,t?.inside==null?'Unverified':'Last punch','Overview']
  ] as const
  const records = history.value?.more?'Latest 100 today':'Today'
  const notice = error || totals.error || directory.error || history.error
  const status = connected?'Live updates':'Reconnecting'
  const deviceRing = system ? <Ring value={String(devices.length)} label="Enabled"
    list={[['Online',online],['Offline',offline],['Connecting',devices.length-online-offline]]}/> : <small>Device status unavailable</small>
  const empty = <small>{history.error?'Records unavailable':history.busy?'Loading records…':'No punches today'}</small>
  const chart = (bars=false)=>rows && system ? <ActivityChart rows={rows} timezone={system.timezone} bars={bars}/> : empty
  const navigation = tools.map(([name,Icon])=>
    <button aria-current={page===name?'page':undefined} title={name} key={name} onClick={()=>navigate(name)}><i><Icon/></i><span>{name}</span></button>)
  const more = (name:Page,label:string)=><button className="more" aria-label={label} title={label} onClick={()=>navigate(name)}><span>{label}</span><ChevronRight/></button>
  const recent = <div className="people">{rows?.length ? rows.slice(0,4).map(row=>
    <div key={row.id}><i><Fingerprint/></i><span>{row.name || row.code}<small>{stamp(row.at)} · {row.device}</small></span></div>) : empty}</div>
  const directions = rows && <Ring value={String(rows.length)} label="Punches" list={[
    ['IN',rows.filter(p=>p.direction==='IN').length],['OUT',rows.filter(p=>p.direction==='OUT').length],
    ['Unknown',rows.filter(p=>!p.direction).length]
  ]}/>
  return <div className="hr">
    <div className="wires" aria-hidden="true"><i/><i/><i/><i/><i/><i/></div>
    <div className="center">
      <div className="bottom-bar">
        <nav className="dock" aria-label="Main navigation">{navigation}</nav>
        {page !== 'Live' && (
          <button type="button" className="live-pill" onClick={() => navigate('Live')}>
            <span className={connected ? '' : 'warn'} />
            Live monitoring
            <ChevronRight />
          </button>
        )}
      </div>
      <div className="console">
        <header><Fingerprint/><strong>Eezee Attendance</strong><small>{status}</small>
          <div className="search"><Search/><input aria-label="Search sections" placeholder="Search sections…" value={query} onChange={e=>search(e.target.value)}
            onKeyDown={e=>{if(e.key==='Enter' && matches[0]) navigate(matches[0][0]); if(e.key==='Escape') search('')}}/>
            {query && <div className="results">{matches.length?matches.map(([name])=><button key={name} onClick={()=>navigate(name)}>{name}</button>):'No sections found'}</div>}
          </div>
          <button title="Refresh" onClick={refresh}><RefreshCw/></button>
          <button className="profile" title="Device settings" onClick={()=>navigate('Devices')}><Settings/></button>
        </header>
        <main className="board">
          <div className="title"><h1>{titles[page]}</h1></div>
          {notice && <p role="alert" className="warning">Some local data is unavailable. Displayed values may be out of date. {notice}</p>}
          {system && (!system.workers || system.storage !== 'Ready') && <p className="warning" role="alert">
            {!system.workers ? 'A background worker stopped. Check the logs.' : system.storage}</p>}
          {page === 'Home' ? <>
          <div className="metrics">{metrics.map(([k,v,n,target])=><button key={k} onClick={()=>navigate(target)}><span className="metric-name">{k}</span><b>{v??'—'}</b><span>{n}</span></button>)}</div>
          <div className="charts">
            <article><h3>Punches by hour</h3>{chart()}<small>{records} · {system?.timezone}</small></article>
            <article><h3>Device status</h3>{deviceRing}</article>
          </div>
          <div className="details">
            <article><h3>Recent punches</h3>{recent}</article>
            <article><h3>Last sync</h3><small>{stamp(latest)}</small><Stats items={devices.slice(0,3).map(d=>[d.name,d.last_sync?.records])}/><small>{devices.length?'Records per device':'No enabled devices'}</small></article>
            <article><h3>Punch direction</h3>{directions || empty}<small>{records}</small></article>
          </div>
          <article className="quick"><h3>Quick actions</h3><div>{navigation.slice(1)}<button onClick={refresh}><RefreshCw/>Refresh</button></div></article>
          </> : <section className="workspace" key={page} aria-label={titles[page]}>{children}</section>}
        </main>
      </div>
    </div>
    <div className="wing">
      <section className="module"><h2><i><Users/></i>Employees</h2>
        <div className="pair"><div>Enrolments<b>{t?.employees??'—'}</b></div><div>Punched today<b>{t?.people??'—'}</b></div></div>
        <h3>Device directory</h3><div className="people">{directory.value?.length ? directory.value.slice(0,3).map(p=>
          <div key={p.id}><i>{(p.name||p.code).slice(0,2).toUpperCase()}</i><span>{p.name||p.code}<small>{p.department||'Unassigned'} · {p.code}</small></span></div>):
          <small>{directory.error?'Directory unavailable':directory.busy?'Loading…':'No enrolments'}</small>}</div>
        {more('Employees','View employees')}</section>
      <section className="module"><h2><i><CalendarCheck/></i>Attendance</h2>
        <h3>Last verified direction today</h3>
        {t?.inside!=null && t.outside!=null ? <Ring label="Today" value={String(t.people)} list={[['Inside',t.inside],['Out',t.outside]]}/>:
          <small>{t?.people?'Direction verification required':t?'No punches today':'Direction unavailable'}</small>}
        <h3>Punches · {records}</h3>{chart(true)}{more('Overview','Attendance overview')}</section>
      <section className="module"><h2><i><Database/></i>Local storage</h2>
        <Stats items={[['MongoDB',system?.storage],['Pending',system?.pending],['Workers',system && (system.workers?'Running':'Stopped')],['Backup',system?.backup]]}/>
        {more('Devices','Devices and backup')}</section>
    </div>
    <div className="wing right">
      <section className="module"><h2><i><ScanLine/></i>Devices</h2>
        {deviceRing}<Stats items={[['Last sync',stamp(latest)],['Saved devices',system?.devices.length]]}/>
        {more('Devices','Manage devices')}</section>
      <section className="module"><h2><i><Radio/></i>Live monitoring</h2>
        <h3><Wifi/>{status}</h3><Stats items={devices.slice(0,4).map(d=>[d.name,d.phase || 'Connecting'])}/>
        {!devices.length && <small>{system?'No enabled devices':'Device status unavailable'}</small>}
        <h3>Last contact</h3><small>{stamp(devices.map(d=>d.communication||'').sort().at(-1))}</small>
        {more('Live','View incoming punches')}</section>
      <section className="module"><h2><i><Activity/></i>History</h2>
        <div className="pair"><div>Today’s punches<b>{t?.punches??'—'}</b></div><div>Corrections<b>{rows?.filter(p=>p.correction).length??'—'}</b></div></div>
        <small>Corrections · {records}</small><h3>Records by device · {records}</h3>
        <div className="scores">{rows?.length ? [...new Set(rows.map(p=>p.device))].slice(0,4).map(name=>{
          const n = rows.filter(p=>p.device===name).length
          return <div key={name}><strong>{name}</strong><span><i style={{width:n/rows.length*100+'%'}}/></span>{n}</div>
        }):empty}</div>
        {more('History','Review and export records')}</section>
    </div>
  </div>
}
