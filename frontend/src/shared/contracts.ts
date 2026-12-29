export type Device = {
  id: string; serial: string; name: string; ip: string; port: number; timezone: string
  verified_direction: boolean; enabled: boolean; retired: boolean; online?: boolean | null
  conflict?: boolean; error?: string; phase?: string; communication?: string; last_sync?: {finished: string; records: number}
  info?: {records: number; capacity: number; users: number}
}
export type System = {
  device_port: number; storage: string; pending: number; workers: boolean; devices: Device[]
  timezone: string; today: string; backup: string
}
export type Punch = {
  id: string; member: string; code: string; name: string; department: string; device: string
  raw: string; at: string; received: string; direction: string | null
  status: number | null; punch: number | null; correction: string | null; reason: string | null
}
export type Employee = { id: string; name: string; department: string; device: string; code: string }
export type Totals = { employees: number; people: number; punches: number; inside: number | null; outside: number | null }
export type DashboardActivity = {
  punches: number
  stored_punches?: number
  corrections: number
  directions: { in: number; out: number; unknown: number }
  by_device: { device: string; count: number }[]
  hourly: number[]
}

export type PresenceRow = {
  id: string; code: string; name: string; department: string; device_id: string; device: string
  first_at: string | null; last_at: string | null; punches: number
  status: 'INSIDE' | 'OUT' | 'PUNCHED' | 'ABSENT'
}
export type PresenceResponse = {
  summary: { enrolled: number; present: number; inside: number; outside: number; absent: number }
  rows: PresenceRow[]
}
export type DailyReportRow = {
  id: string; sno: number; date: string; iso_date: string; code: string; employee: string
  department: string; device_id: string; device: string
  punch_in: string; punch_out: string; gross_duration: string; break_duration: string
  surplus: string; shortfall: string; net_duration: string
  working_hour_status: string; attendance_status: string; remarks: string
  punch_status: 'Complete' | 'Incomplete' | '-'; is_in: boolean; missed_out: boolean
  band: 'meets' | 'needs_attention' | 'exceeds' | 'missed_out' | 'absent'
  punch_count: number; working_hour_override: string
  permission_start: string; permission_end: string
}
export type DailyReportResponse = {
  date: string; display_date: string; as_of: string | null
  summary: {
    total: number; punched: number; total_punches: number; in_now: number; missed_out: number; absent: number
    meets: number; needs_attention: number; exceeds: number
    complete: number; incomplete: number
  }
  rows: DailyReportRow[]
}
export type RegisteredDevice = Device & {
  tenant_id?: string | null; tenant_name?: string; location?: string
  manufacturer?: string; model?: string | null; mac_address?: string | null
  network_interface?: string | null; connection_type?: string
  registered_at?: string | null
  stored_employees?: number; stored_punches?: number
}

export type Filter = {employee?: string; label?: string; records?: boolean}
export type Props = {system: System; revision: number; refresh: () => void}
