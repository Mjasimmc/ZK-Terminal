import { request } from '../../services/http'

type Correction = {
  event_id: string
  corrected_at: string
  reason: FormDataEntryValue | null
  operator: FormDataEntryValue | null
}

export const attendanceStatuses = ['Present', 'Absent', 'Holiday', 'Leave', 'Permission', 'Half Present', 'WFH'] as const
export type AttendanceStatus = typeof attendanceStatuses[number]
export type DailyNotePayload = {
  date: string
  member: string
  attendance_status: AttendanceStatus
  working_hour_status: string
  remarks: string
  permission_start: string
  permission_end: string
}

export const saveCorrection = (correction: Correction) => request('local/corrections', correction)

export const saveDailyNote = (note: DailyNotePayload) => request('local/daily-note', note)
