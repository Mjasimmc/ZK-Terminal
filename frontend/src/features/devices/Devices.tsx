import { useState } from 'react'
import { Building2, ChevronRight, Database, Fingerprint, MapPin, Radar, RefreshCw } from 'lucide-react'
import type { RegisteredDevice, System } from '../../shared/contracts'
import { stamp } from '../../shared/time'
import { connect, manage, reassignDevice } from './connections'
import { useQuery } from '../../services/useQuery'
import type { Tenant } from '../discovery/types/discovery'

function SyncHistory({ id }: { id: string }) {
  const { value, error, busy } = useQuery<{ finished: string; records: number; users: number }[]>(
    'sync-history/' + id,
    0,
  )
  return (
    <div>
      {error ||
        (busy
          ? 'Loading…'
          : !value?.length
            ? 'No completed imports yet.'
            : value.map(run => (
                <p key={run.finished}>
                  {stamp(run.finished)} · {run.records} records · {run.users} employees
                </p>
              )))}
    </div>
  )
}

function RecentImports({ device }: { device: RegisteredDevice }) {
  const [opened, setOpened] = useState(false)
  return (
    <details onToggle={e => setOpened(e.currentTarget.open)}>
      <summary>Recent completed imports</summary>
      {opened && <SyncHistory key={device.last_sync?.finished} id={device.id} />}
    </details>
  )
}

type Props = { system: System; revision: number; refresh: () => void; onDiscover: () => void }

function DeviceForm({
  system,
  current,
  done,
}: {
  system: System
  current: RegisteredDevice
  done: (saved: boolean) => void
}) {
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState('')
  const [tested, setTested] = useState(false)
  return (
    <form
      className="panel form"
      onChange={() => {
        setTested(false)
        setMessage('')
      }}
      onSubmit={async event => {
        event.preventDefault()
        const data = new FormData(event.currentTarget)
        setPending(true)
        const action = tested ? 'save' : 'test'
        try {
          const info = await connect(action, data, current.id)
          if (tested) done(true)
          else {
            setTested(true)
            setMessage(
              'Connected • Serial ' +
                info.serial +
                ' • ' +
                info.users +
                ' employees • ' +
                info.records +
                ' punches',
            )
          }
        } catch (err) {
          setMessage((err as Error).message)
          setTested(false)
        } finally {
          setPending(false)
        }
      }}
    >
      <h2>Edit connection · {current.name}</h2>
      <p>Read-only ZK TCP connection. Testing reads the serial number and counts.</p>
      <fieldset disabled={pending}>
        <label>
          Display name
          <input required name="name" maxLength={60} defaultValue={current.name} />
        </label>
        <label>
          Private IPv4 address
          <input required name="ip" placeholder="192.168.1.100" defaultValue={current.ip} />
        </label>
        <label>
          TCP port
          <input
            required
            type="number"
            min={1}
            max={65535}
            name="port"
            defaultValue={current.port ?? system.device_port}
          />
        </label>
        <label>
          Communication key
          <input
            type="password"
            autoComplete="new-password"
            name="pin"
            pattern="[0-9]+"
            placeholder="Blank keeps key at same address"
          />
        </label>
        <label>
          Device timezone
          <input name="timezone" required defaultValue={current.timezone ?? system.timezone} />
        </label>
        <label className="check">
          <input type="checkbox" name="enabled" defaultChecked={current.enabled ?? true} />
          Monitor this device
        </label>
        <label className="check">
          <input type="checkbox" name="verified" defaultChecked={current.verified_direction} />
          I confirmed this device records IN and OUT correctly
        </label>
      </fieldset>
      {message && <p role="status">{message}</p>}
      <div className="tools">
        <button disabled={pending}>
          {pending ? 'Checking…' : tested ? 'Save locally' : 'Test connection'}
        </button>
        <button type="button" className="plain" disabled={pending} onClick={() => done(false)}>
          Cancel
        </button>
      </div>
    </form>
  )
}

function ReassignForm({
  device,
  tenants,
  done,
}: {
  device: RegisteredDevice
  tenants: Tenant[]
  done: (saved: boolean) => void
}) {
  const [tenantId, setTenantId] = useState(
    tenants.find(t => t.id !== device.tenant_id)?.id || device.tenant_id || '',
  )
  const [operator, setOperator] = useState('')
  const [reason, setReason] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  return (
    <form
      className="panel form"
      onSubmit={async e => {
        e.preventDefault()
        setPending(true)
        setError('')
        try {
          await reassignDevice(device.id, {
            tenant_id: tenantId,
            operator: operator.trim(),
            reason: reason.trim(),
          })
          done(true)
        } catch (err) {
          setError((err as Error).message)
        } finally {
          setPending(false)
        }
      }}
    >
      <h2>Reassign Tenant · {device.name}</h2>
      <p>
        Current tenant: <strong>{device.tenant_name || 'Local Organization'}</strong>.
        Reassignment preserves full registration history.
      </p>
      <fieldset disabled={pending}>
        <label>
          Target Tenant
          <select value={tenantId} onChange={e => setTenantId(e.target.value)} required>
            {tenants.map(t => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Operator
          <input
            required
            maxLength={80}
            value={operator}
            onChange={e => setOperator(e.target.value)}
            placeholder="Authorized admin name"
          />
        </label>
        <label>
          Reason
          <input
            required
            maxLength={300}
            value={reason}
            onChange={e => setReason(e.target.value)}
            placeholder="Reason for tenant reassignment"
          />
        </label>
      </fieldset>
      {error && <p className="warning" role="alert">{error}</p>}
      <div className="tools">
        <button disabled={pending || !tenantId}>
          {pending ? 'Reassigning…' : 'Confirm Reassignment'}
        </button>
        <button type="button" className="plain" disabled={pending} onClick={() => done(false)}>
          Cancel
        </button>
      </div>
    </form>
  )
}

export default function Devices({ system, revision, refresh, onDiscover }: Props) {
  const { value: fleet } = useQuery<RegisteredDevice[]>('local/devices', revision)
  const { value: tenants } = useQuery<Tenant[]>('local/tenants', revision)
  const [edit, setEdit] = useState<string>()
  const [reassignId, setReassignId] = useState<string>()
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const devices: RegisteredDevice[] = fleet ?? system.devices

  async function act(path: string, notice: string) {
    setBusy(true)
    try {
      await manage(path)
      setNote(notice)
      refresh()
    } catch (e) {
      setNote((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const editingDevice = edit ? devices.find(d => d.id === edit) : undefined
  if (editingDevice) {
    return (
      <DeviceForm
        system={system}
        current={editingDevice}
        done={saved => {
          setEdit(undefined)
          if (saved) {
            setNote('Connection saved')
            refresh()
          }
        }}
      />
    )
  }

  const reassignTarget = reassignId ? devices.find(d => d.id === reassignId) : undefined
  if (reassignTarget && tenants) {
    return (
      <ReassignForm
        device={reassignTarget}
        tenants={tenants}
        done={saved => {
          setReassignId(undefined)
          if (saved) {
            setNote('Tenant reassignment recorded')
            refresh()
          }
        }}
      />
    )
  }

  return (
    <div className="devices-page">
      <section className="panel">
        <div className="row">
          <div>
            <h2>Registered Attendance Fleet ({devices.length})</h2>
          </div>
          <div className="tools">
            <button onClick={onDiscover}>
              <Radar />
              Discover &amp; register devices
            </button>
          </div>
        </div>
        {note && <p className="notice-ok" role="status">{note}</p>}
      </section>

      {!devices.length && (
        <div className="panel empty">
          <Fingerprint />
          <h2>No registered devices</h2>
          <p>Use Discover Devices to detect compatible biometric terminals and register them.</p>
        </div>
      )}

      {devices.map(d => {
        const cap = d.info?.capacity || 0
        const recs = d.info?.records ?? 0
        const pct = cap > 0 ? Math.min(100, Math.round((recs / cap) * 100)) : 0
        return (
          <article className="panel device" key={d.id}>
            <div className="row">
              <div>
                <h2>{d.name}</h2>
                <small>
                  {d.ip}:{d.port} · {d.timezone} · Serial {d.serial}
                  {d.model ? ` · ${d.model}` : ''}
                </small>
              </div>
              <span className={d.online ? 'ok' : 'muted'}>
                {d.retired ? 'Removed locally' : !d.enabled ? 'Disabled' : d.phase || 'Connecting'}
              </span>
            </div>

            <div className="fleet-tags">
              <span className="badge info">
                <Building2 />
                Tenant: {d.tenant_name || 'Local Organization'}
              </span>
              {d.location && (
                <span className="badge muted">
                  <MapPin />
                  {d.location}
                </span>
              )}
              {d.mac_address && <span className="badge muted">MAC: {d.mac_address}</span>}
            </div>

            <dl>
              {[
                ['Last contact', stamp(d.communication)],
                ['Last stored', stamp(d.last_sync?.finished)],
                ['Records / capacity', `${d.info?.records ?? '—'} / ${d.info?.capacity || '—'}`],
                [
                  'Stored in DB',
                  d.stored_punches != null
                    ? `${d.stored_punches} punches · ${d.stored_employees ?? 0} employees`
                    : '—',
                ],
                ['Direction', d.verified_direction ? 'Verified' : 'Unknown'],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>

            {cap > 0 && (
              <div className="capacity-bar" title={`Terminal log capacity ${pct}%`}>
                <div style={{ width: `${pct}%` }} />
              </div>
            )}

            <RecentImports device={d} />
            {d.conflict && (
              <p className="warning">
                Import paused due to a conflicting original event. The local queue is retained.
              </p>
            )}
            {d.error && <p className="warning">{d.error}</p>}
            <div className="tools">
              {!d.retired && d.enabled && (
                <button
                  disabled={busy}
                  onClick={() => act('local/monitor/' + d.id + '/sync', 'Read queued')}
                >
                  <RefreshCw />
                  {d.online ? 'Sync now' : 'Retry connection'}
                </button>
              )}
              <button className="plain" onClick={() => setEdit(d.id)}>
                {d.retired ? 'Restore connection' : 'Edit'}
                <ChevronRight />
              </button>
              {!d.retired && (tenants?.length ?? 0) > 1 && (
                <button className="plain" onClick={() => setReassignId(d.id)}>
                  Reassign Tenant
                </button>
              )}
              {!d.retired && (
                <button
                  disabled={busy}
                  className="link"
                  onClick={() =>
                    act(
                      'local/monitor/' + d.id + '/retire',
                      'Connection removed. History retained.',
                    )
                  }
                >
                  Remove locally
                </button>
              )}
            </div>
          </article>
        )
      })}

      <section className="panel row">
        <div>
          <h3><Database /> Local MongoDB Backup</h3>
          <small>Last database backup · {system.backup}</small>
        </div>
        <button
          className="plain"
          disabled={busy}
          onClick={() => act('local/backup', 'Backup queued')}
        >
          Back up MongoDB
        </button>
      </section>
    </div>
  )
}
