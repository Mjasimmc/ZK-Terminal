import { useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  Building2,
  CalendarDays,
  CheckCircle2,
  CheckSquare,
  Pencil,
  Search,
  Square,
  Tag,
  Users,
  X,
} from 'lucide-react'
import type { Employee, Filter, Props } from '../../shared/contracts'
import { assignDepartmentBulk, saveProfile } from './profiles'
import { useQuery, useSearch } from '../../services/useQuery'

function isAssigned(dept?: string | null): boolean {
  const trimmed = dept?.trim() ?? ''
  return !!trimmed && trimmed.toLowerCase() !== 'unassigned'
}

function EditEmployeeModal({
  person,
  deviceName,
  departments,
  onClose,
  onSaved,
}: {
  person: Employee | null
  deviceName: string
  departments: string[]
  onClose: () => void
  onSaved: (notice: string) => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [name, setName] = useState('')
  const [department, setDepartment] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (person) {
      if (!dialog.open) dialog.showModal()
    } else if (dialog.open) {
      dialog.close()
    }
  }, [person])

  useEffect(() => {
    if (!person) return
    setName(person.name || '')
    setDepartment(isAssigned(person.department) ? person.department : '')
    setSaving(false)
    setError('')
  }, [person])

  if (!person) return <dialog ref={dialogRef} className="review-modal" />

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!person || saving) return
    setSaving(true)
    setError('')
    try {
      await saveProfile({
        id: person.id,
        name: name.trim(),
        department: department.trim(),
      })
      onSaved(`Saved profile for ${name.trim() || person.code}`)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="review-modal"
      aria-labelledby="emp-modal-title"
      onCancel={e => {
        e.preventDefault()
        if (!saving) onClose()
      }}
      onClick={e => {
        if (e.target === dialogRef.current && !saving) onClose()
      }}
    >
      <form className="modal-body" onSubmit={handleSubmit}>
        <div className="row">
          <div>
            <h2 id="emp-modal-title">Edit Employee Profile</h2>
            <small>Update local display name and department assignment.</small>
          </div>
          <button
            type="button"
            className="plain"
            disabled={saving}
            onClick={onClose}
            aria-label="Close employee modal"
          >
            <X />
          </button>
        </div>

        <div className="modal-summary">
          <div>
            <span>Employee ID</span>
            <strong>{person.code}</strong>
          </div>
          <div>
            <span>Terminal</span>
            <strong>{deviceName || '—'}</strong>
          </div>
          <div>
            <span>Current department</span>
            <strong>{isAssigned(person.department) ? person.department : 'Unassigned'}</strong>
          </div>
        </div>

        <fieldset className="modal-fields" disabled={saving}>
          <label>
            Local Name
            <input
              name="name"
              value={name}
              onChange={e => setName(e.target.value)}
              placeholder="Employee full name"
              maxLength={80}
            />
          </label>
          <label>
            Department
            <input
              name="dept"
              value={department}
              onChange={e => setDepartment(e.target.value)}
              placeholder="e.g. Engineering"
              maxLength={80}
              list="dept-suggestions"
            />
          </label>
        </fieldset>

        {departments.length > 0 && (
          <div className="quick-dept-picks">
            <small>Quick pick department</small>
            <div className="dept-pills">
              <button
                type="button"
                className={`dept-pill-btn${!department.trim() ? ' active' : ''}`}
                disabled={saving}
                onClick={() => setDepartment('')}
              >
                Unassigned
              </button>
              {departments.map(dept => (
                <button
                  key={dept}
                  type="button"
                  className={`dept-pill-btn${department.trim() === dept ? ' active' : ''}`}
                  disabled={saving}
                  onClick={() => setDepartment(dept)}
                >
                  {dept}
                </button>
              ))}
            </div>
          </div>
        )}

        {error && (
          <p className="warning" role="alert">
            {error}
          </p>
        )}

        <div className="modal-actions">
          <button type="button" className="plain" disabled={saving} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" disabled={saving}>
            <CheckCircle2 />
            {saving ? 'Saving…' : 'Save locally'}
          </button>
        </div>
      </form>
    </dialog>
  )
}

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
  const [editing, setEditing] = useState<Employee | null>(null)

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
  const deptList = departments ?? []
  const assignedCount = visible.filter(p => isAssigned(p.department)).length
  const unassignedCount = visible.length - assignedCount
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

  function selectDepartmentFilter(next: string) {
    setDepartmentFilter(next)
    setPage(0)
    setSelectedIds([])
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

  const deviceName = (id: string) => system.devices.find(d => d.id === id)?.name ?? ''

  return (
    <div className="employees-page">
      <div className="cards">
        <article>
          <div className="row"><span>Showing</span><Users /></div>
          <strong>{visible.length}</strong>
        </article>
        <article>
          <div className="row"><span>Departments</span><Building2 /></div>
          <strong>{deptList.length}</strong>
        </article>
        <article>
          <div className="row"><span>Assigned</span><CheckCircle2 /></div>
          <strong>{assignedCount}</strong>
        </article>
        <article>
          <div className="row"><span>Unassigned</span><Tag /></div>
          <strong>{unassignedCount}</strong>
        </article>
      </div>

      <section className="panel employees-panel">
        <div className="row employees-heading">
          <div>
            <h2>Employee Directory &amp; Departments</h2>
            <small>
              Page {page + 1} · {visible.length} profile(s) shown
              {departmentFilter === '__unassigned__'
                ? ' · Filtered: Unassigned'
                : departmentFilter
                  ? ` · Filtered: ${departmentFilter}`
                  : ''}
            </small>
          </div>
          <div className="tools">
            <button
              type="button"
              className="plain"
              onClick={toggleAllVisible}
              disabled={!visible.length}
            >
              {allVisibleSelected ? <CheckSquare /> : <Square />}
              {allVisibleSelected ? 'Deselect page' : 'Select page'}
            </button>
          </div>
        </div>

        <div className="employees-subbar">
          <div className="dept-pills" role="group" aria-label="Filter by department">
            <button
              type="button"
              className={`dept-pill-btn${departmentFilter === '' ? ' active' : ''}`}
              onClick={() => selectDepartmentFilter('')}
            >
              All
            </button>
            <button
              type="button"
              className={`dept-pill-btn${departmentFilter === '__unassigned__' ? ' active' : ''}`}
              onClick={() => selectDepartmentFilter('__unassigned__')}
            >
              Unassigned
            </button>
            {deptList.map(dept => (
              <button
                key={dept}
                type="button"
                className={`dept-pill-btn${departmentFilter === dept ? ' active' : ''}`}
                onClick={() => selectDepartmentFilter(dept)}
              >
                {dept}
              </button>
            ))}
          </div>
        </div>

        <div className="employees-controls">
          <div className="filters">
            <label>
              Search employee
              <div className="search-inline">
                <Search />
                <input
                  aria-label="Find employee"
                  placeholder="Name or ID…"
                  value={search}
                  onChange={e => {
                    setSearch(e.target.value)
                    setPage(0)
                  }}
                />
              </div>
            </label>
            <label>
              Department
              <select
                aria-label="Filter by department"
                value={departmentFilter}
                onChange={e => selectDepartmentFilter(e.target.value)}
              >
                <option value="">All departments</option>
                <option value="__unassigned__">Unassigned</option>
                {deptList.map(dept => (
                  <option key={dept} value={dept}>
                    {dept}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <form
            className={`bulk-bar${selectedIds.length ? ' is-active' : ''}`}
            onSubmit={applyBulkDepartment}
          >
            <span className="bulk-count">
              {selectedIds.length
                ? `${selectedIds.length} selected`
                : 'Select rows to bulk assign'}
            </span>
            {selectedIds.length > 0 && (
              <button
                type="button"
                className="link"
                onClick={() => setSelectedIds([])}
              >
                Clear
              </button>
            )}
            <input
              aria-label="Department name for selected employees"
              placeholder="Department name…"
              maxLength={80}
              list="dept-suggestions"
              value={bulkDept}
              onChange={e => setBulkDept(e.target.value)}
              disabled={!selectedIds.length || busy}
            />
            <button type="submit" disabled={!selectedIds.length || busy}>
              Assign Department
            </button>
          </form>
        </div>

        {(message || error) && (
          <div className="employees-alert">
            <p className={error ? 'warning' : 'notice-ok'} role="status">
              {error || message}
            </p>
          </div>
        )}

        {!visible.length && !error && (
          <div className="empty">
            <Users />
            <h3>{loading ? 'Loading directory…' : 'No employee profiles found'}</h3>
            <p>Adjust your search or department filter.</p>
          </div>
        )}

        {!!visible.length && (
          <div className="scroll">
            <table className="employees-table">
              <thead>
                <tr>
                  <th className="col-check">
                    <input
                      type="checkbox"
                      checked={allVisibleSelected}
                      aria-label="Select all employees on this page"
                      onChange={toggleAllVisible}
                    />
                  </th>
                  <th>Employee</th>
                  <th>Department</th>
                  <th>Terminal</th>
                  <th className="col-actions">Actions</th>
                </tr>
              </thead>
              <tbody>
                {visible.map(person => {
                  const checked = selectedIds.includes(person.id)
                  const devName = deviceName(person.device)
                  const assigned = isAssigned(person.department)
                  const initials = (person.name || person.code).slice(0, 2).toUpperCase()
                  return (
                    <tr key={person.id} className={checked ? 'is-selected' : undefined}>
                      <td className="col-check">
                        <input
                          type="checkbox"
                          checked={checked}
                          aria-label={`Select ${person.name || person.code}`}
                          onChange={() => toggleOne(person.id)}
                        />
                      </td>
                      <td>
                        <button
                          type="button"
                          className="person"
                          title={person.name || person.code}
                          onClick={() =>
                            timeline({ employee: person.id, label: person.name || person.code })
                          }
                        >
                          <span className="avatar">{initials}</span>
                          <div className="person-details">
                            <div className="name-line">
                              <span className="employee-name">{person.name || 'Unnamed'}</span>
                              <small>{person.code}</small>
                            </div>
                          </div>
                        </button>
                      </td>
                      <td>
                        <button
                          type="button"
                          className={`dept-tag${assigned ? ' assigned' : ' unassigned'}`}
                          onClick={() => {
                            setMessage('')
                            setEditing(person)
                          }}
                          title="Click to edit department"
                        >
                          {assigned ? person.department : 'Unassigned'}
                        </button>
                      </td>
                      <td className="terminal-cell">{devName || '—'}</td>
                      <td className="col-actions">
                        <div className="emp-row-actions">
                          <button
                            type="button"
                            className="plain emp-action-btn"
                            onClick={() => {
                              setMessage('')
                              setEditing(person)
                            }}
                          >
                            <Pencil />
                            Edit
                          </button>
                          <button
                            type="button"
                            className="link emp-timeline-btn"
                            onClick={() =>
                              timeline({ employee: person.id, label: person.name || person.code })
                            }
                          >
                            <CalendarDays />
                            Timeline
                            <ArrowRight />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        <datalist id="dept-suggestions">
          {deptList.map(dept => (
            <option key={dept} value={dept} />
          ))}
        </datalist>

        <div className="row employees-footer">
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

      <EditEmployeeModal
        person={editing}
        deviceName={editing ? deviceName(editing.device) : ''}
        departments={deptList}
        onClose={() => setEditing(null)}
        onSaved={notice => {
          setEditing(null)
          setMessage(notice)
          refresh()
        }}
      />
    </div>
  )
}
