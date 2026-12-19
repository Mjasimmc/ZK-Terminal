import { Star } from 'lucide-react'

export const people = [
  ['Alex Wilson','Product Designer'], ['Sarah Johnson','HR Manager'],
  ['Michael Lee','Software Engineer'], ['Emily Davis','Sales Executive'],
  ['James Smith','Marketing Specialist']
]
export const candidates = [
  ['Olivia Grace','UI/UX Designer','92%'], ['Ethan Roy','Product Manager','88%'],
  ['Sofia Martin','Frontend Developer','85%']
]
export const departments = [['IT','32%'],['HR','20%'],['Marketing','18%'],['Sales','16%'],['Operations','14%']]
export const leave = [['Approved','795'],['Pending','295'],['Rejected','150']]
export const attendance = [['Present','86%'],['Absent','8%'],['Leave','6%']]
export const payroll = [['Basic salary','$74,800'],['Earnings','$28,900'],['Deductions','−$7,450'],['Net payroll','$96,250']]
export const scores = [['IT','92%'],['HR','86%'],['Sales','82%'],['Marketing','78%'],['Operations','74%']]

export function People({list}: {list:string[][]}) {
  return <div className="people">{list.map(([name, role, match]) =>
    <div key={name}><i>{name.split(' ').map(s=>s[0]).join('')}</i>
      <span>{name}<small>{role}</small></span>{match && <em>{match}</em>}
    </div>)}</div>
}

export function Ring({list,value,label}: {list:string[][],value:string,label:string}) {
  const colors = ['#159ee9','#893cf0','#ed479c','#495cff','#22e2cc']
  const total = list.reduce((n,row)=>n+parseFloat(row[1]),0)
  let offset = 0
  const stops = list.map((row,i)=>{
    const start = offset
    offset += parseFloat(row[1])/total*100
    return colors[i]+' '+start+'% '+offset+'%'
  })
  return <div className="ringRow">
    <div className="ring" style={{background:'conic-gradient(from 35deg,'+stops.join(',')+')'}}>
      <div>{value}<small>{label}</small></div>
    </div>
    <div className="legend">{list.map(([key,num],i)=>
      <div key={key}><i style={{background:colors[i]}}/>{key}<span>{num}</span></div>)}</div>
  </div>
}

export function Trend({growth=false}:{growth?:boolean}) {
  const id = growth?'growth':'performance'
  const points = growth ? '0,76 8,66 17,69 25,47 33,58 41,53 50,64 58,38 66,45 74,24 83,38 91,14 100,21'
    : '0,76 11,56 22,64 33,43 44,63 55,39 66,57 77,27 88,40 100,9'
  return <div className={'trend '+id}>
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label={growth?'Employee growth trending upward':'Performance trending upward'}>
      <defs><linearGradient id={id} x2="0" y2="1"><stop stopColor="currentColor" stopOpacity=".55"/><stop offset="1" stopColor="currentColor" stopOpacity="0"/></linearGradient></defs>
      {[20,45,70,95].map(y=><path key={y} d={'M0 '+y+'h100'} stroke="#263756" strokeDasharray="1 1" strokeWidth=".6"/>)}
      <polygon points={'0,100 '+points+' 100,100'} fill={'url(#'+id+')'}/>
      <polyline points={points} fill="none" stroke="currentColor" vectorEffect="non-scaling-stroke" strokeWidth="1.6"/>
      {growth && <polyline points="0,75 8,71 17,58 25,63 33,52 41,67 50,51 58,59 66,37 74,47 83,29 91,38 100,10" fill="none" stroke="#2bcaff" vectorEffect="non-scaling-stroke"/>}
    </svg>
    <small>{(growth?'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec':'Jan Feb Mar Apr May Jun').split(' ').map(m=><span key={m}>{m}</span>)}</small>
  </div>
}

export function Bars({pay=false}:{pay?:boolean}) {
  return <div className={pay?'bars pay':'bars'}>{(pay?[56,73,48,39,80,44,68,95]:[55,81,61,77,98,84]).map((n,i)=>
    <div key={i}><i style={{height:n+'%'}}/>{!pay && <small>{['Mon','Tue','Wed','Thu','Fri','Sat'][i]}</small>}</div>)}</div>
}

export function Ratings() {
  return <div className="rating">4.6 <small>/ 5.0</small>{[1,2,3,4,5].map(n=><Star key={n} fill="currentColor" opacity={n===5?.6:1}/>)}</div>
}

export function Scores() {
  return <div className="scores">{scores.map(([name,n])=>
    <div key={name}>{name}<span><i style={{width:n}}/></span>{n}</div>)}</div>
}
