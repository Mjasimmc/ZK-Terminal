import {
  Check,
  Fingerprint,
  HardDrive,
  Laptop,
  Network,
  PlusCircle,
  Printer,
  Router,
  Search,
  Tv,
} from 'lucide-react'
import { stamp } from '../../../shared/time'
import type { DiscoveredDevice, DiscoveryFilter } from '../types/discovery'
import { DeviceStatusBadge } from './DeviceStatusBadge'

type Props = {
  devices: DiscoveredDevice[]
  filter: DiscoveryFilter
  counts: Record<DiscoveryFilter, number>
  searchText: string
  busy: boolean
  isDiscovering: boolean
  onFilterChange: (filter: DiscoveryFilter) => void
  onSearchChange: (text: string) => void
  onRegisterClick: (device: DiscoveredDevice) => void
}

const FILTERS: { key: DiscoveryFilter; label: string }[] = [
  { key: 'ALL', label: 'All Devices' },
  { key: 'ATTENDANCE', label: 'Attendance Devices' },
  { key: 'REGISTERED', label: 'Registered Devices' },
  { key: 'UNREGISTERED', label: 'Unregistered Devices' },
  { key: 'ONLINE', label: 'Online Devices' },
  { key: 'OFFLINE', label: 'Offline Devices' },
]

function CategoryIcon({ device }: { device: DiscoveredDevice }) {
  const kind = device.device_type.toLowerCase()
  if (device.compatible || kind.includes('biometric')) return <Fingerprint />
  if (kind.includes('router') || kind.includes('gateway')) return <Router />
  if (kind.includes('printer')) return <Printer />
  if (kind.includes('workstation') || kind.includes('server')) return <Laptop />
  if (kind.includes('storage') || kind.includes('nas')) return <HardDrive />
  if (kind.includes('media')) return <Tv />
  return <Network />
}

export function DeviceList({
  devices,
  filter,
  counts,
  searchText,
  busy,
  isDiscovering,
  onFilterChange,
  onSearchChange,
  onRegisterClick,
}: Props) {
  return (
    <section className="panel">
      <div className="row">
        <div>
          <h2>Discovered Devices</h2>
          <small>
            Compatible unregistered attendance terminals are prioritized at the top.
          </small>
        </div>
        <div className="search-wrap">
          <Search />
          <input
            aria-label="Search discovered devices"
            placeholder="Search name, IP, MAC, manufacturer, serial…"
            value={searchText}
            onChange={e => onSearchChange(e.target.value)}
          />
        </div>
      </div>

      <div className="filter-bar" role="tablist" aria-label="Device filters">
        {FILTERS.map(item => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={filter === item.key}
            className={`filter-pill${filter === item.key ? ' active' : ''}`}
            onClick={() => onFilterChange(item.key)}
          >
            {item.label} ({counts[item.key]})
          </button>
        ))}
      </div>

      {!devices.length && (
        <div className="empty">
          <Network />
          <h3>
            {busy || isDiscovering
              ? 'Scanning local network for devices…'
              : 'No matching devices found'}
          </h3>
          <p>
            {searchText || filter !== 'ALL'
              ? 'Try clearing your search or selecting All Devices.'
              : 'Ensure devices are powered on and connected to the same LAN or Wi-Fi.'}
          </p>
        </div>
      )}

      {!!devices.length && (
        <div className="device-cards">
          {devices.map(device => {
            const isRegistered = device.registration_status === 'REGISTERED'
            const isBusyState =
              device.registration_status === 'VERIFYING' ||
              device.registration_status === 'REGISTERING'
            const canRegister = device.compatible && !isRegistered && !isBusyState

            return (
              <article
                key={device.discovery_id}
                className={`device-card${canRegister ? ' priority' : ''}`}
              >
                <div className="device-head">
                  <div className="device-title">
                    <div className={`device-icon${device.compatible ? ' biometric' : ''}`}>
                      <CategoryIcon device={device} />
                    </div>
                    <div>
                      <h3>{device.device_name || device.ip_address}</h3>
                      <small>
                        {device.device_type}
                        {device.compatibility_reason ? ` · ${device.compatibility_reason}` : ''}
                      </small>
                    </div>
                  </div>
                  <DeviceStatusBadge device={device} />
                </div>

                <dl className="device-specs">
                  <div>
                    <dt>Manufacturer</dt>
                    <dd>{device.manufacturer || 'Unknown'}</dd>
                  </div>
                  <div>
                    <dt>Model</dt>
                    <dd>{device.model || '—'}</dd>
                  </div>
                  <div>
                    <dt>IP Address</dt>
                    <dd>
                      {device.ip_address || '—'}
                      {device.port ? `:${device.port}` : ''}
                    </dd>
                  </div>
                  <div>
                    <dt>MAC Address</dt>
                    <dd>{device.mac_address || '—'}</dd>
                  </div>
                  <div>
                    <dt>Serial Number</dt>
                    <dd>
                      {device.serial_number
                        ? device.serial_number
                        : device.auth_required
                          ? 'Verify key to read'
                          : '—'}
                    </dd>
                  </div>
                  <div>
                    <dt>Network Interface</dt>
                    <dd>
                      {device.network_interface || '—'}
                      {device.connection_type !== 'unknown'
                        ? ` (${device.connection_type === 'wifi' ? 'Wi-Fi' : 'LAN'})`
                        : ''}
                    </dd>
                  </div>
                  <div>
                    <dt>Last Seen</dt>
                    <dd>{stamp(device.last_seen)}</dd>
                  </div>
                  <div>
                    <dt>Discovery Sources</dt>
                    <dd>{device.discovery_sources.join(', ') || '—'}</dd>
                  </div>
                </dl>

                {device.error && <p className="warning">{device.error}</p>}

                <div className="device-foot">
                  <small>
                    {isRegistered
                      ? 'Active in local MongoDB registry · Duplicate registration blocked'
                      : device.compatible
                        ? device.auth_required
                          ? 'Communication key required during registration verification'
                          : 'Compatible attendance machine ready for click-to-register'
                        : 'Unsupported for biometric attendance collection'}
                  </small>
                  <div>
                    {isRegistered ? (
                      <button type="button" className="plain" disabled>
                        <Check />
                        Already Registered
                      </button>
                    ) : device.compatible ? (
                      <button
                        type="button"
                        disabled={!canRegister}
                        onClick={() => onRegisterClick(device)}
                      >
                        <PlusCircle />
                        {isBusyState ? 'Verifying…' : 'Register'}
                      </button>
                    ) : (
                      <button type="button" className="plain" disabled>
                        Unsupported
                      </button>
                    )}
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      )}
    </section>
  )
}
