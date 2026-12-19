import { request } from '../../services/http'

export const saveProfile = (profile: {id: string; name: FormDataEntryValue | null; department: FormDataEntryValue | null}) =>
  request('local/profile', profile)
