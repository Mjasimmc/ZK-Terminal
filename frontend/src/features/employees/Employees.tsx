import { useState } from 'react'
import { CheckSquare, Square, Users } from 'lucide-react'
import type { Employee, Filter, Props } from '../../shared/contracts'
import { assignDepartmentBulk, saveProfile } from './profiles'
import { useQuery, useSearch } from '../../services/useQuery'

export default function Employees({
  system,
  revision,
  refresh,
  timeline,
}: Props & { timeline: (filter: Filter) => void }) {
  const [page, setPage] = useState(0)
  const [search, setSearch] = useState('')
  const [departmentFilter, setDepartmentFilter] = useState('')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [bulkDept, setBulkDept] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  const term = useSearch(search)
  const dirPath =
    'directory?search=' +
    encodeURIComponent(term) +
    '&department=' +
    encodeURIComponent(departmentFilter) +
    '&page=' +
    page
  const { value, error, busy: loading } = useQuery<Employee[]>(dirPath, revision)
  const { value: departments } = useQuery<string[]>('departments', revision)

  const visible = value?.slice(0, 50) ?? []
  const allVisibleSelected =
    visible.length > 0 && visible.every(person => selectedIds.includes(person.id))

  function toggleOne(id: string) {
    setSelectedIds(prev => (prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]))
  }

  function toggleAllVisible() {
    if (allVisibleSelected) {
      const visibleSet = new Set(visible.map(v => v.id))
      setSelectedIds(prev => prev.filter(id => !visibleSet.has(id)))
    } else {
      setSelectedIds(prev => [...new Set([...prev, ...visible.map(v => v.id)])])
    }
  }

  async function applyBulkDepartment(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedIds.length) return
    setBusy(true)
    setMessage('')
    try {
      const res = await assignDepartmentBulk(selectedIds, bulkDept.trim())
      setMessage(`Updated department for ${res.updated} employee(s)`)
      setSelectedIds([])
      setBulkDept('')
      refresh()
    } catch (err) {
      setMessage((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="employees-page">
      <section className="panel">
        <div className="row">
          <div>
            <h2>Employee Directory &amp; Departments</h2>
            <small>
              Local display names and departments override terminal defaults without altering device memory.
            </small>
          </div>
          <div className="tools">
            <input
              aria-label="Find employee"
              placeholder="Search name or ID…"
              value={search}
              onChange={e => {
                setSearch(e.target.value)
                setPage(0)
              }}
            />
            <select
              aria-label="Filter by department"
              value={departmentFilter}
              onChange={e => {
                setDepartmentFilter(e.target.value)
                setPage(0)
                setSelectedIds([])
              }}
            >
              <option value="">All departments</option>
              <option value="__unassigned__">Unassigned</option>
              {(departments ?? []).map(dept => (
                <option key={dept} value={dept}>
                  {dept}
                </option>
              ))}
            </select>
          </div>
        </div>

        <form className="bulk-bar" onSubmit={applyBulkDepartment}>
          <button type="button" className="plain" onClick={toggleAllVisible} disabled={!visible.length}>
            {allVisibleSelected ? <CheckSquare /> : <Square />}
            {allVisibleSelected ? 'Deselect page' : 'Select page'} ({selectedIds.length} selected)
          </button>
          <input
            placeholder="Department name for selected…"
            maxLength={80}
            value={bulkDept}
            onChange={e => setBulkDept(e.target.value)}
            disabled={!selectedIds.length || busy}
          />
          <button type="submit" disabled={!selectedIds.length || busy}>
            Assign Department
          </button>
        </form>

        {(message || error) && (
          <p className={error ? 'warning' : 'notice-ok'} role="status">
            {error || message}
          </p>
        )}

        {!visible.length && !error && (
          <div className="empty">
            <Users />
            <h3>{loading ? 'Loading directory…' : 'No employee profiles found'}</h3>
            <p>Adjust your search or department filter.</p>
          </div>
        )}

        {visible.map(person => {
          const checked = selectedIds.includes(person.id)
          const devName = system.devices.find(d => d.id === person.device)?.name
          return (
            <details key={person.id}>
              <summary>
                <span className="emp-summary">
                  <input
                    type="checkbox"
                    checked={checked}
                    aria-label={`Select ${person.name || person.code}`}
                    onClick={e => e.stopPropagation()}
                    onChange={() => toggleOne(person.id)}
                  />
                  <strong>{person.name || 'Unnamed'}</strong>
                  <small>ID {person.code}{devName ? ` · ${devName}` : ''}</small>
                </span>
                <span>{person.department || 'Unassigned'}</span>
              </summary>
              <form
                className="tools"
                onSubmit={async e => {
                  e.preventDefault()
                  const data = new FormData(e.currentTarget)
                  try {
                    await saveProfile({
                      id: person.id,
                      name: data.get('name'),
                      department: data.get('dept'),
                    })
                    setMessage('Local profile saved')
                    refresh()
                  } catch (err) {
                    setMessage((err as Error).message)
                  }
                }}
              >
                <label>
                  Local Name
                  <input name="name" defaultValue={person.name} maxLength={80} />
                </label>
                <label>
                  Department
                  <input
                    name="dept"
                    defaultValue={person.department}
                    maxLength={80}
                    list="dept-suggestions"
                  />
                </label>
                <button>Save locally</button>
                <button
                  className="plain"
                  type="button"
                  onClick={() =>
                    timeline({ employee: person.id, label: person.name || person.code })
                  }
                >
                  Timeline
                </button>
              </form>
            </details>
          )
        })}

        <datalist id="dept-suggestions">
          {(departments ?? []).map(dept => (
            <option key={dept} value={dept} />
          ))}
        </datalist>

        <div className="row pager">
          <small>Page {page + 1} · {visible.length} shown</small>
          <div className="tools">
            <button
              type="button"
              className="plain"
              disabled={!page}
              onClick={() => setPage(page - 1)}
            >
              Previous
            </button>
            <button
              type="button"
              className="plain"
              disabled={!value || value.length <= 50}
              onClick={() => setPage(page + 1)}
            >
              Next
            </button>
          </div>
        </div>
      </section>
    </div>
  )
}
