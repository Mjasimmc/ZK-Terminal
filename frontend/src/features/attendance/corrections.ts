import { request } from '../../services/http'

type Correction = {
  event_id: string
  corrected_at: string
  reason: FormDataEntryValue | null
  operator: FormDataEntryValue | null
}

export const saveCorrection = (correction: Correction) => request('local/corrections', correction)
