export type DeviceLifecycleStatus =
  | 'DISCOVERING'
  | 'DISCOVERED'
  | 'COMPATIBLE'
  | 'UNSUPPORTED'
  | 'AVAILABLE_TO_REGISTER'
  | 'VERIFYING'
  | 'REGISTERING'
  | 'REGISTERED'
  | 'CONNECTED'
  | 'OFFLINE'
  | 'RECONNECTING'
  | 'ERROR'

export type NetworkInterface = {
  id: string
  name: string
  description: string
  kind: 'ethernet' | 'wifi' | 'other'
  status: 'up' | 'down'
  ipv4: string | null
  prefix_len: number | null
  subnet: string | null
  gateway: string | null
  mac_address: string | null
  ssid: string | null
}

export type DiscoveredDevice = {
  discovery_id: string
  device_name: string
  device_type: string
  manufacturer: string | null
  model: string | null
  ip_address: string
  port: number | null
  mac_address: string | null
  serial_number: string | null
  network_interface: string
  network_interfaces: string[]
  connection_type: 'ethernet' | 'wifi' | 'unknown'
  discovery_sources: string[]
  auth_required: boolean
  identity_verified: boolean
  compatible: boolean
  compatibility_reason: string | null
  discovery_status: DeviceLifecycleStatus
  compatibility_status: DeviceLifecycleStatus
  registration_status: DeviceLifecycleStatus
  connection_status: DeviceLifecycleStatus
  registered_device_id: string | null
  first_seen: string
  last_seen: string
  error: string | null
}

export type DiscoverySummary = {
  total_found: number
  compatible_attendance: number
  registered: number
  available_to_register: number
  online: number
}

export type DiscoverySnapshot = {
  status: DeviceLifecycleStatus
  progress_percent: number
  stage: string
  warnings: string[]
  error: string | null
  last_updated: string | null
  networks: NetworkInterface[]
  devices: DiscoveredDevice[]
  summary: DiscoverySummary
}

export type DiscoveryFilter =
  | 'ALL'
  | 'ATTENDANCE'
  | 'REGISTERED'
  | 'UNREGISTERED'
  | 'ONLINE'
  | 'OFFLINE'

export type Tenant = {
  id: string
  name: string
  code: string | null
  created_at: string
}

export type VerifyDeviceResponse = {
  discovery_id: string
  verification_status: 'VERIFIED' | 'AUTH_REQUIRED' | 'AUTH_FAILED' | 'ALREADY_REGISTERED'
  auth_required: boolean
  identity_verified: boolean
  already_registered: boolean
  serial_number: string | null
  manufacturer: string | null
  model: string | null
  mac_address: string | null
  device_name: string
  canonical_preview?: string | null
  message: string
}

export type RegisterDevicePayload = {
  discovery_id: string
  display_name: string
  location: string
  tenant_id?: string | null
  new_tenant_name?: string | null
  new_tenant_code?: string | null
  pin?: number | null
  timezone?: string | null
  verified_direction: boolean
}

export type RegisterDeviceResponse = {
  id: string
  tenant_id: string
  tenant_name: string
  display_name: string
  location: string
  serial_number: string
  manufacturer: string | null
  model: string | null
  ip_address: string
  port: number
  status: DeviceLifecycleStatus
  monitoring_started: boolean
}
