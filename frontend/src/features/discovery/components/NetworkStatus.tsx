import { AlertTriangle, Cable, Loader, Radar, RefreshCw, Wifi, WifiOff, X } from 'lucide-react'
import { stamp } from '../../../shared/time'
import type { DiscoverySnapshot } from '../types/discovery'

type Props = {
  snapshot?: DiscoverySnapshot
  isDiscovering: boolean
  actionBusy: boolean
  onRefresh: () => void
  onCancel: () => void
}

export function NetworkStatus({
  snapshot,
  isDiscovering,
  actionBusy,
  onRefresh,
  onCancel,
}: Props) {
  const networks = snapshot?.networks ?? []
  const activeCount = networks.filter(n => n.status === 'up' && n.ipv4).length

  return (
    <section className="panel">
      <div className="row">
        <div>
          <h2>Network &amp; Discovery Status</h2>
          <small>
            {activeCount
              ? `${activeCount} active network interface${activeCount > 1 ? 's' : ''} monitored automatically`
              : 'Waiting for an active LAN or Wi-Fi connection'}
            {snapshot?.last_updated ? ` · Updated ${stamp(snapshot.last_updated)}` : ''}
          </small>
        </div>
        <div className="tools">
          {isDiscovering && (
            <button
              type="button"
              className="plain"
              disabled={actionBusy}
              onClick={onCancel}
            >
              <X />
              Cancel
            </button>
          )}
          <button type="button" disabled={actionBusy} onClick={onRefresh}>
            <RefreshCw className={isDiscovering ? 'scanning-icon' : ''} />
            Refresh Devices
          </button>
        </div>
      </div>

      {isDiscovering && (
        <div className="scan-bar" role="status" aria-live="polite">
          <div className="row">
            <span className="badge info">
              <Radar className="scanning-icon" />
              DISCOVERING
            </span>
            <small>{snapshot?.stage || 'Scanning connected networks…'}</small>
            <small>{snapshot?.progress_percent ?? 0}%</small>
          </div>
          <div className="scan-track">
            <div
              className="scan-fill"
              style={{ width: `${snapshot?.progress_percent ?? 10}%` }}
            />
          </div>
        </div>
      )}

      {snapshot?.error && (
        <p className="warning" role="alert">
          <AlertTriangle /> {snapshot.error}
        </p>
      )}

      {snapshot?.warnings?.map(warning => (
        <p key={warning} className="warning" role="status">
          <AlertTriangle /> {warning}
        </p>
      ))}

      {!snapshot && (
        <p role="status">
          <Loader className="scanning-icon" /> Detecting local network interfaces…
        </p>
      )}

      {!!networks.length && (
        <div className="net-grid">
          {networks.map(net => {
            const up = net.status === 'up' && Boolean(net.ipv4)
            const Icon = net.kind === 'wifi' ? (up ? Wifi : WifiOff) : Cable
            return (
              <article key={net.id} className={`net-card${up ? '' : ' down'}`}>
                <div className="row">
                  <span className="badge-group">
                    <Icon />
                    <strong>{net.name}</strong>
                  </span>
                  <span className={`badge ${up ? 'ok' : 'muted'}`}>
                    {up ? 'CONNECTED' : 'OFFLINE'}
                  </span>
                </div>
                <small>{net.description || (net.kind === 'wifi' ? 'Wi-Fi Adapter' : 'Ethernet LAN')}</small>
                <div className="net-meta">
                  <span>Type: {net.kind === 'wifi' ? 'Wi-Fi' : 'Ethernet LAN'}</span>
                  {net.ssid && <span>SSID: {net.ssid}</span>}
                  <span>IP: {net.ipv4 || '—'}</span>
                  <span>Subnet: {net.subnet || '—'}</span>
                  <span>Gateway: {net.gateway || '—'}</span>
                  <span>MAC: {net.mac_address || '—'}</span>
                </div>
              </article>
            )
          })}
        </div>
      )}
    </section>
  )
}
