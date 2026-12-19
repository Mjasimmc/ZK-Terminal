import { useState } from 'react'
import type { Employee, Filter, Props } from '../../shared/contracts'
import { saveProfile } from './profiles'
import { useQuery, useSearch } from '../../services/useQuery'

export default function Employees({system, revision, refresh, timeline}: Props & {timeline: (filter: Filter) => void}) {
  const [page, setPage] = useState(0)
  const [search, setSearch] = useState('')
  const [message, setMessage] = useState('')
  const term = useSearch(search)
  const {value, error, busy} = useQuery<Employee[]>('directory?search=' + encodeURIComponent(term) + '&page=' + page, revision)
  return <section className="panel">
    <div className="row"><h2>Device enrolments</h2>
      <input aria-label="Find employee" placeholder="Name or ID" value={search}
        onChange={e => {setSearch(e.target.value); setPage(0)}} /></div>
    <p>Names and departments are local overrides. IDs are kept separate by terminal.</p>
    {(message || error) && <p role="status">{error || message}</p>}
    {value?.slice(0, 50).map(person => <details key={person.id}>
      <summary>{person.name || 'Unnamed'} · {person.code} · {system.devices.find(d => d.id === person.device)?.name}
        <span>{person.department || 'Unassigned'}</span></summary>
      <form className="tools" onSubmit={async e => {
        e.preventDefault()
        const data = new FormData(e.currentTarget)
        try {
          await saveProfile({ id: person.id, name: data.get('name'), department: data.get('dept') })
          setMessage('Local profile saved'); refresh()
        } catch (err) { setMessage((err as Error).message) }
      }}>
        <label>Name<input name="name" defaultValue={person.name} maxLength={80} /></label>
        <label>Department<input name="dept" defaultValue={person.department} maxLength={80} /></label>
        <button>Save locally</button>
        <button className="plain" type="button" onClick={() => timeline({employee: person.id, label: person.name || person.code})}>Timeline</button>
      </form>
    </details>)}
    {!value?.length && !error && <div className="empty">{busy ? 'Loading…' : 'No employee profiles found.'}</div>}
    <div className="tools"><button className="plain" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
    <button className="plain" disabled={!value || value.length <= 50} onClick={() => setPage(page + 1)}>Next</button></div>
  </section>
}
