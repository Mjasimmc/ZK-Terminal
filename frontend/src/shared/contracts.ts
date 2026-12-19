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

export type PresenceRow = {
  id: string; code: string; name: string; department: string; device_id: string; device: string
  first_at: string | null; last_at: string | null; punches: number
  status: 'INSIDE' | 'OUT' | 'PUNCHED' | 'ABSENT'
}
export type PresenceResponse = {
  summary: { enrolled: number; present: number; inside: number; outside: number; absent: number }
  rows: PresenceRow[]
}
export type RegisteredDevice = Device & {
  tenant_id?: string | null; tenant_name?: string; location?: string
  manufacturer?: string; model?: string | null; mac_address?: string | null
  network_interface?: string | null; connection_type?: string
  registered_at?: string | null
}

export type Filter = {employee?: string; label?: string}
export type Props = {system: System; revision: number; refresh: () => void}
