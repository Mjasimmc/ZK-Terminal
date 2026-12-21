import { request } from '../../services/http'

type Correction = {
  event_id: string
  corrected_at: string
  reason: FormDataEntryValue | null
  operator: FormDataEntryValue | null
}

export type DailyNotePayload = {
  date: string
  member: string
  attendance_status: 'Present' | 'Permission' | 'Half Present' | 'Leave' | 'WFH' | 'Absent'
  working_hour_status: string
  remarks: string
}

export const saveCorrection = (correction: Correction) => request('local/corrections', correction)

export const saveDailyNote = (note: DailyNotePayload) => request('local/daily-note', note)
