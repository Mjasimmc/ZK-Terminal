import { request } from '../../services/http'

export const manage = (path: string) => request(path, {})

export function connect(action: 'test' | 'save', data: FormData, id?: string) {
  return request<{ serial: string; users: number; records: number; id?: string }>(
    'local/connections/' + action,
    {
      id,
      name: data.get('name'),
      ip: data.get('ip'),
      port: Number(data.get('port')),
      pin: data.get('pin') ? Number(data.get('pin')) : null,
      timezone: data.get('timezone'),
      verified_direction: data.has('verified'),
      enabled: data.has('enabled'),
    },
  )
}

export function reassignDevice(
  deviceId: string,
  payload: { tenant_id: string; operator: string; reason: string },
) {
  return request<{ id: string; tenant_id: string; status: string }>(
    `local/devices/${deviceId}/reassign`,
    payload,
  )
}
