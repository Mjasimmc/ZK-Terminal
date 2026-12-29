import { CircleCheck, CircleDashed, CircleX, Clock3, House, Sun, Umbrella, CircleDot } from 'lucide-react'
import type { DailyNotePayload } from './corrections'
import { duration } from './PermissionRange'

export type DayNote = Omit<DailyNotePayload, 'member' | 'date'>
export type Day = {
  note?: DayNote
  punches: {time: string; direction: 'IN' | 'OUT' | null; corrected: boolean}[]
  total_minutes?: number
  total_hours?: string
}

export const WFH_MINUTES = 480

export function formatMinutes(minutes: number): string {
  const safe = Math.max(0, Math.round(minutes))
  return `${Math.floor(safe / 60)}:${String(safe % 60).padStart(2, '0')}`
}

export function dayHours(day?: Day): string {
  if (day?.total_hours) return day.total_hours
  if (day?.note?.attendance_status === 'WFH') return formatMinutes(WFH_MINUTES)
  return ''
}

export const summary = ['Present', 'Absent', 'Holiday', 'Leave', 'Permission'] as const
export const statuses = {
  Present: {tone: 'present', icon: CircleCheck},
  Absent: {tone: 'absent', icon: CircleX},
  Holiday: {tone: 'holiday', icon: Sun},
  Leave: {tone: 'leave', icon: Umbrella},
  Permission: {tone: 'permission', icon: Clock3},
  'Half Present': {tone: 'present', icon: CircleDot},
  WFH: {tone: 'present', icon: House},
  'No record': {tone: 'empty-day', icon: CircleDashed},
} as const

export function dayStatus(day?: Day) {
  const recorded = day?.note?.attendance_status
  if (recorded && recorded !== 'Permission') return recorded
  return day?.punches.length ? 'Present' : 'No record'
}

// Older notes could only store permission times or durations as free text.
export function permissionInfo(note?: DayNote) {
  if (note?.attendance_status !== 'Permission') return null
  const range = note.remarks.match(/\b([01]?\d|2[0-3]):([0-5]\d)\s*(?:-|–|to)\s*([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*[ap]m)/i)
  const start = note.permission_start || (range ? range[1].padStart(2, '0') + ':' + range[2] : '')
  const end = note.permission_end || (range ? range[3].padStart(2, '0') + ':' + range[4] : '')
  let length = duration(start, end)
  if (!length) {
    const stated = note.remarks.match(/\b(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b(?:\s*(\d+)\s*(?:minutes?|mins?|m)\b)?/i)
    const minutes = note.remarks.match(/\b(\d+)\s*(?:minutes?|mins?|m)\b/i)
    length = stated ? Math.round(Number(stated[1]) * 60) + Number(stated[2] || 0) : Number(minutes?.[1] || 0)
  }
  return {start, end, length}
}

export function dateLabel(iso: string, format: Intl.DateTimeFormatOptions) {
  return new Date(iso).toLocaleDateString('en-GB', {...format, timeZone: 'UTC'})
}

export function monthOffset(month: string, delta: number) {
  const first = new Date(month)
  first.setUTCMonth(first.getUTCMonth() + delta)
  return first.toISOString().slice(0, 10)
}

export function calendarDates(month: string) {
  const first = new Date(month)
  const leading = (first.getUTCDay() + 6) % 7
  const days = (Date.parse(monthOffset(month, 1)) - first.getTime()) / 86400000
  return Array.from({length: 7 * Math.ceil((leading + days) / 7)}, (_, index) => {
    const date = new Date(month)
    date.setUTCDate(index + 1 - leading)
    return date.toISOString().slice(0, 10)
  })
}
