import { useId } from 'react'
import type { Punch } from '../../shared/contracts'

export function Ring({list,value,label}: {list:[string,number][];value:string;label:string}) {
  const colors = ['#7692FF','#ABD2FA','#5ce8ff','#1B2CC1','#3ef7c9']
  const total = list.reduce((n,row)=>n+row[1],0)
  let offset = 0
  const stops = list.map(([,count],i)=>{
    const start = offset
    offset += total ? count/total*100 : 0
    return colors[i]+' '+start+'% '+offset+'%'
  })
  return <div className="ringRow">
    <div className="ring" style={{background:total?'conic-gradient(from 35deg,'+stops.join(',')+')':'#19328a'}}>
      <div>{value}<small>{label}</small></div>
    </div>
    <div className="legend">{list.map(([key,num],i)=>
      <div key={key}><i style={{background:colors[i]}}/>{key}<span>{num}</span></div>)}</div>
  </div>
}

export function ActivityChart({rows,hourly,timezone,bars=false}:{rows?:Punch[];hourly?:number[];timezone:string;bars?:boolean}) {
  const id = useId()
  const counts = Array<number>(bars?6:12).fill(0)
  const step = 24/counts.length
  if (hourly && hourly.length === 24) {
    for (let hour = 0; hour < 24; hour++) {
      counts[Math.floor(hour/step)] += hourly[hour] ?? 0
    }
  } else if (rows) {
    const format = new Intl.DateTimeFormat('en-GB',{timeZone:timezone,hour:'2-digit',hourCycle:'h23'})
    for (const row of rows) {
      const hour = Number(format.format(new Date(row.at)))
      counts[Math.floor(hour/step)]++
    }
  }
  const peak = Math.max(1,...counts)
  const labels = counts.map((_,i)=>String(i*step).padStart(2,'0'))
  const points = counts.map((n,i)=>i*100/(counts.length-1)+','+(94-84*n/peak)).join(' ')
  const description = counts.map((n,i)=>labels[i]+':00 · '+n+' punches').join(', ')
  if (bars) return <div className="bars" role="img" aria-label={description}>
    {counts.map((n,i)=><div key={i} title={labels[i]+':00 · '+n+' punches'}>
      <i style={{height:n/peak*90+'%'}}/><small>{labels[i]}</small>
    </div>)}
  </div>
  return <div className="trend growth" title={description}>
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label={description}>
      <defs><linearGradient id={id} x2="0" y2="1"><stop stopColor="currentColor" stopOpacity=".6"/><stop offset="1" stopColor="currentColor" stopOpacity="0"/></linearGradient></defs>
      {[10,38,66,94].map(y=><path key={y} d={'M0 '+y+'h100'} stroke="#1b2f78" strokeDasharray="1 1" strokeWidth=".6"/>)}
      <polygon points={'0,100 '+points+' 100,100'} fill={'url(#'+id+')'}/>
      <polyline points={points} fill="none" stroke="#ABD2FA" vectorEffect="non-scaling-stroke" strokeWidth="2" style={{filter:'drop-shadow(0 0 6px rgba(171, 210, 250, 0.55))'}}/>
    </svg>
    <small>{labels.map(m=><span key={m}>{m}</span>)}</small>
  </div>
}
