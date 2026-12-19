import { CheckCircle2, CircleAlert, Radio, ShieldCheck, ShieldOff } from 'lucide-react'
import type { DiscoveredDevice } from '../types/discovery'

export function DeviceStatusBadge({ device }: { device: DiscoveredDevice }) {
  const connClass =
    device.connection_status === 'CONNECTED'
      ? 'ok'
      : device.connection_status === 'RECONNECTING'
        ? 'info'
        : device.connection_status === 'ERROR'
          ? 'warn'
          : 'muted'

  const compatClass = device.compatible ? 'info' : 'muted'

  const regLabel =
    device.registration_status === 'REGISTERED'
      ? 'Already Registered'
      : device.registration_status === 'REGISTERING'
        ? 'REGISTERING'
        : device.registration_status === 'VERIFYING'
          ? 'VERIFYING'
          : device.compatible
            ? 'AVAILABLE_TO_REGISTER'
            : 'UNSUPPORTED'

  const regClass =
    device.registration_status === 'REGISTERED'
      ? 'ok'
      : device.registration_status === 'VERIFYING' || device.registration_status === 'REGISTERING'
        ? 'info'
        : device.compatible
          ? 'warn'
          : 'muted'

  return (
    <div className="badge-group">
      <span className={`badge ${connClass}`} title="Connection status">
        <Radio />
        {device.connection_status}
      </span>
      <span className={`badge ${compatClass}`} title="Compatibility status">
        {device.compatible ? <ShieldCheck /> : <ShieldOff />}
        {device.compatibility_status}
      </span>
      <span className={`badge ${regClass}`} title="Registration status">
        {device.registration_status === 'REGISTERED' ? (
          <CheckCircle2 />
        ) : device.compatible ? (
          <CircleAlert />
        ) : null}
        {regLabel}
      </span>
    </div>
  )
}
