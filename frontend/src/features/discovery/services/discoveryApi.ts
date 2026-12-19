import { request } from '../../../services/http'
import type {
  RegisterDevicePayload,
  RegisterDeviceResponse,
  Tenant,
  VerifyDeviceResponse,
} from '../types/discovery'

export const refreshDiscovery = () =>
  request<{ started: boolean }>('local/discovery/refresh', {})

export const cancelDiscovery = () =>
  request<{ cancelled: boolean }>('local/discovery/cancel', {})

export const verifyDiscoveredDevice = (discoveryId: string, pin?: number | null) =>
  request<VerifyDeviceResponse>('local/discovery/verify', {
    discovery_id: discoveryId,
    pin: pin ?? null,
  })

export const fetchTenants = () => request<Tenant[]>('local/tenants')

export const createTenant = (name: string, code?: string) =>
  request<Tenant>('local/tenants', { name, code: code || null })

export const registerDiscoveredDevice = (payload: RegisterDevicePayload) =>
  request<RegisterDeviceResponse>('local/devices/register', payload)
