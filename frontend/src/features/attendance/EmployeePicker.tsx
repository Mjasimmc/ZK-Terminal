import { useEffect, useId, useRef, useState } from 'react'
import { Check, ChevronDown, Search, UserRound } from 'lucide-react'
import type { PresenceRow } from '../../shared/contracts'

export type PickerProps = {
  people: PresenceRow[]
  employee: string
  name: string
  loading: boolean
  select: (id: string) => void
}

function initials(name: string) {
  const parts = name.trim().split(/\s+/)
  return (parts.length > 1 ? parts[0][0] + parts.at(-1)![0] : name.slice(0, 2)).toUpperCase()
}

export function EmployeePicker({people, employee, name, loading, select}: PickerProps) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [cursor, setCursor] = useState(0)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const list = useId()
  const current = people.find(p => p.id === employee)
  const term = search.trim().toLowerCase()
  const results = open ? people
    .filter(p => [p.name, p.code, p.department, p.device].some(s => s.toLowerCase().includes(term)))
    .sort((a, b) => (a.name || a.code).localeCompare(b.name || b.code, 'en', {numeric: true})) : []
  const active = Math.min(cursor, results.length - 1)

  useEffect(() => {
    if (!open) return
    function outside(e: PointerEvent) {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])
  useEffect(() => {
    if (open) document.getElementById(list + active)?.scrollIntoView({block: 'nearest'})
  }, [open, list, active])

  function close() {
    setOpen(false)
    trigger.current?.focus()
  }

  return <div ref={root} className="employee-picker" onBlur={e => {
    if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false)
  }}>
    <button ref={trigger} className="picker-button" disabled={!people.length}
      aria-label={'Select employee' + (name ? ', ' + name : '')} aria-expanded={open}
      aria-haspopup="listbox" onClick={() => { setSearch(''); setCursor(0); setOpen(!open) }}>
      <span className="monogram">{name ? initials(name) : <UserRound/>}</span>
      <span className="picker-label">
        <strong>{name || (loading ? 'Loading employees…' : 'No employees')}</strong>
        {current && <small>{[current.code, current.department || current.device].filter(Boolean).join(' · ')}</small>}
      </span>
      <ChevronDown/>
    </button>
    {open && <div className="picker-popover">
      <div className="picker-search"><Search/>
        <input autoFocus role="combobox" aria-label="Find employee" aria-expanded="true"
          aria-controls={list} aria-autocomplete="list" aria-activedescendant={active >= 0 ? list + active : undefined}
          value={search} placeholder="Search name, ID or department"
          onChange={e => {setSearch(e.target.value); setCursor(0)}}
          onKeyDown={e => {
            if (e.key === 'Escape') close()
            if (e.key === 'Enter' && results[active]) { close(); select(results[active].id) }
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
              e.preventDefault()
              setCursor(Math.max(0, Math.min(results.length - 1, active + (e.key === 'ArrowDown' ? 1 : -1))))
            }
          }}/>
      </div>
      <div role="listbox" id={list} aria-label="Employees" onMouseDown={e => e.preventDefault()}>
        {results.map((person, index) => <div key={person.id} id={list + index} role="option"
          aria-selected={person.id === employee} className={index === active ? 'highlight' : ''}
          onClick={() => {close(); select(person.id)}}>
          <span>{person.name || person.code}<small>{[person.code, person.department, person.device].filter(Boolean).join(' · ')}</small></span>
          {person.id === employee && <Check/>}
        </div>)}
        {!results.length && <small role="status">No employees found</small>}
      </div>
    </div>}
  </div>
}
