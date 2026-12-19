import { request } from '../../services/http'

export const saveProfile = (profile: {
  id: string
  name: FormDataEntryValue | null
  department: FormDataEntryValue | null
}) => request('local/profile', profile)

export const assignDepartmentBulk = (ids: string[], department: string) =>
  request<{ ok: boolean; updated: number }>('local/profiles/department', {
    ids,
    department,
  })
