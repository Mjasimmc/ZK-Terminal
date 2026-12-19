import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, KeyRound, ShieldAlert, ShieldCheck, X } from 'lucide-react'
import {
  fetchTenants,
  registerDiscoveredDevice,
  verifyDiscoveredDevice,
} from '../services/discoveryApi'
import type {
  DiscoveredDevice,
  RegisterDeviceResponse,
  Tenant,
  VerifyDeviceResponse,
} from '../types/discovery'

type Props = {
  device: DiscoveredDevice | null
  defaultTimezone: string
  onCancel: () => void
  onRegistered: (result: RegisterDeviceResponse) => void
}

export function RegistrationModal({
  device,
  defaultTimezone,
  onCancel,
  onRegistered,
}: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [tenants, setTenants] = useState<Tenant[]>([])
  const [tenantMode, setTenantMode] = useState<'existing' | 'new'>('new')
  const [tenantId, setTenantId] = useState('')
  const [newTenantName, setNewTenantName] = useState('')
  const [newTenantCode, setNewTenantCode] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [location, setLocation] = useState('')
  const [timezone, setTimezone] = useState(defaultTimezone)
  const [verifiedDirection, setVerifiedDirection] = useState(false)
  const [pin, setPin] = useState('')

  const [verifying, setVerifying] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [verification, setVerification] = useState<VerifyDeviceResponse | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (device) {
      if (!dialog.open) dialog.showModal()
    } else if (dialog.open) {
      dialog.close()
    }
  }, [device])

  useEffect(() => {
    if (!device) return
    setDisplayName(device.device_name || `Terminal ${device.ip_address}`)
    setLocation('')
    setTimezone(defaultTimezone)
    setVerifiedDirection(false)
    setPin('')
    setError('')
    setVerification(null)
    setNewTenantName('')
    setNewTenantCode('')
    setSubmitting(false)

    let cancelled = false
    fetchTenants()
      .then(list => {
        if (cancelled) return
        setTenants(list)
        if (list.length > 0) {
          setTenantMode('existing')
          setTenantId(list[0].id)
        } else {
          setTenantMode('new')
          setTenantId('')
        }
      })
      .catch(err => {
        if (!cancelled) setError((err as Error).message)
      })

    setVerifying(true)
    verifyDiscoveredDevice(device.discovery_id)
      .then(res => {
        if (!cancelled) {
          setVerification(res)
          if (res.device_name) setDisplayName(prev => prev || res.device_name)
        }
      })
      .catch(err => {
        if (!cancelled) setError((err as Error).message)
      })
      .finally(() => {
        if (!cancelled) setVerifying(false)
      })

    return () => {
      cancelled = true
    }
  }, [device, defaultTimezone])

  if (!device) return <dialog ref={dialogRef} className="registration-modal" />

  const needsPin =
    verification?.verification_status === 'AUTH_REQUIRED' ||
    verification?.verification_status === 'AUTH_FAILED' ||
    (device.auth_required && !verification?.identity_verified)

  const alreadyRegistered = Boolean(verification?.already_registered)
  const identityVerified = Boolean(verification?.identity_verified && !alreadyRegistered)

  async function handleVerifyWithPin() {
    if (!device) return
    setError('')
    const parsedPin = pin.trim() === '' ? null : Number(pin)
    if (pin.trim() !== '' && (!Number.isInteger(parsedPin) || Number(parsedPin) < 0)) {
      setError('Enter a valid numeric communication key')
      return
    }
    setVerifying(true)
    try {
      const res = await verifyDiscoveredDevice(device.discovery_id, parsedPin)
      setVerification(res)
      if (res.verification_status === 'AUTH_FAILED') {
        setError(res.message)
      }
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setVerifying(false)
    }
  }

  async function handleConfirm(event: React.FormEvent) {
    event.preventDefault()
    if (!device || submitting || alreadyRegistered) return
    setError('')

    if (tenantMode === 'existing' && !tenantId) {
      setError('Select a tenant or create a new tenant')
      return
    }
    if (tenantMode === 'new' && !newTenantName.trim()) {
      setError('Enter a name for the new tenant')
      return
    }
    if (needsPin && pin.trim() === '') {
      setError('Enter the device communication key to verify hardware identity')
      return
    }

    const parsedPin = pin.trim() === '' ? null : Number(pin)
    if (pin.trim() !== '' && (!Number.isInteger(parsedPin) || Number(parsedPin) < 0)) {
      setError('Enter a valid numeric communication key')
      return
    }

    setSubmitting(true)
    try {
      const result = await registerDiscoveredDevice({
        discovery_id: device.discovery_id,
        display_name: displayName.trim(),
        location: location.trim(),
        tenant_id: tenantMode === 'existing' ? tenantId : null,
        new_tenant_name: tenantMode === 'new' ? newTenantName.trim() : null,
        new_tenant_code: tenantMode === 'new' && newTenantCode.trim() ? newTenantCode.trim() : null,
        pin: parsedPin,
        timezone: timezone.trim() || defaultTimezone,
        verified_direction: verifiedDirection,
      })
      onRegistered(result)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="registration-modal"
      aria-labelledby="reg-modal-title"
      onCancel={e => {
        e.preventDefault()
        if (!submitting) onCancel()
      }}
    >
      <form className="modal-body" onSubmit={handleConfirm}>
        <div className="row">
          <div>
            <h2 id="reg-modal-title">Register Attendance Device</h2>
            <small>Verify physical identity, assign a tenant, and start live punch monitoring.</small>
          </div>
          <button
            type="button"
            className="plain"
            disabled={submitting}
            onClick={onCancel}
            aria-label="Close registration modal"
          >
            <X />
          </button>
        </div>

        <div className="modal-summary">
          <div>
            <span>Device Name</span>
            <strong>{verification?.device_name || device.device_name}</strong>
          </div>
          <div>
            <span>Manufacturer / Model</span>
            <strong>
              {(verification?.manufacturer || device.manufacturer || 'ZKTeco') +
                (verification?.model || device.model ? ` · ${verification?.model || device.model}` : '')}
            </strong>
          </div>
          <div>
            <span>IP &amp; Port</span>
            <strong>
              {device.ip_address}:{device.port || 4370}
            </strong>
          </div>
          <div>
            <span>MAC Address</span>
            <strong>{verification?.mac_address || device.mac_address || '—'}</strong>
          </div>
          <div>
            <span>Serial Number</span>
            <strong>{verification?.serial_number || device.serial_number || 'Pending verification'}</strong>
          </div>
          <div>
            <span>Interface</span>
            <strong>{device.network_interface || '—'}</strong>
          </div>
        </div>

        {verifying && (
          <p role="status">Verifying physical device identity over local network…</p>
        )}

        {alreadyRegistered && (
          <p className="warning" role="alert">
            <ShieldAlert /> {verification?.message || 'This physical device is already registered.'}
          </p>
        )}

        {identityVerified && (
          <p className="notice-ok" role="status">
            <ShieldCheck /> {verification?.message}
          </p>
        )}

        {verification?.verification_status === 'AUTH_REQUIRED' && (
          <p className="warning" role="status">
            <KeyRound /> {verification.message}
          </p>
        )}

        {needsPin && !alreadyRegistered && (
          <fieldset disabled={submitting || verifying}>
            <label>
              Communication Key (Required to verify device serial)
              <input
                type="password"
                autoComplete="new-password"
                inputMode="numeric"
                pattern="[0-9]+"
                placeholder="Enter exact device communication key (e.g. 0 or numeric PIN)"
                value={pin}
                onChange={e => setPin(e.target.value)}
                required
              />
            </label>
            <div className="tools">
              <button
                type="button"
                className="plain"
                disabled={verifying || submitting || pin.trim() === ''}
                onClick={handleVerifyWithPin}
              >
                <KeyRound />
                Verify Device Identity
              </button>
            </div>
          </fieldset>
        )}

        <fieldset disabled={submitting || alreadyRegistered}>
          <div className="tenant-toggle">
            {tenants.length > 0 && (
              <button
                type="button"
                className={`filter-pill${tenantMode === 'existing' ? ' active' : ''}`}
                onClick={() => setTenantMode('existing')}
              >
                Select Existing Tenant
              </button>
            )}
            <button
              type="button"
              className={`filter-pill${tenantMode === 'new' ? ' active' : ''}`}
              onClick={() => setTenantMode('new')}
            >
              Create New Tenant
            </button>
          </div>

          {tenantMode === 'existing' && tenants.length > 0 ? (
            <label>
              Tenant
              <select value={tenantId} onChange={e => setTenantId(e.target.value)} required>
                {tenants.map(t => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                    {t.code ? ` (${t.code})` : ''}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <div className="filters">
              <label>
                New Tenant Name
                <input
                  required
                  maxLength={80}
                  placeholder="e.g. Head Office"
                  value={newTenantName}
                  onChange={e => setNewTenantName(e.target.value)}
                />
              </label>
              <label>
                Tenant Code (Optional)
                <input
                  maxLength={32}
                  placeholder="e.g. HQ"
                  value={newTenantCode}
                  onChange={e => setNewTenantCode(e.target.value)}
                />
              </label>
            </div>
          )}

          <label>
            Device Display Name
            <input
              required
              maxLength={60}
              value={displayName}
              onChange={e => setDisplayName(e.target.value)}
              placeholder="e.g. Main Reception Terminal"
            />
          </label>

          <label>
            Device Location
            <input
              required
              maxLength={100}
              value={location}
              onChange={e => setLocation(e.target.value)}
              placeholder="e.g. Ground Floor Lobby"
            />
          </label>

          <label>
            Device Timezone
            <input
              required
              maxLength={64}
              value={timezone}
              onChange={e => setTimezone(e.target.value)}
            />
          </label>

          <label className="check">
            <input
              type="checkbox"
              checked={verifiedDirection}
              onChange={e => setVerifiedDirection(e.target.checked)}
            />
            I verified that this device records 0 as IN and 1 as OUT
          </label>
        </fieldset>

        {error && (
          <div className="tools">
            <p className="warning" role="alert">
              {error}
            </p>
            {!verifying && !identityVerified && !alreadyRegistered && !needsPin && (
              <button
                type="button"
                className="plain"
                disabled={submitting}
                onClick={handleVerifyWithPin}
              >
                Retry Verification
              </button>
            )}
          </div>
        )}

        <div className="modal-actions">
          <button
            type="button"
            className="plain"
            disabled={submitting}
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={
              submitting ||
              verifying ||
              alreadyRegistered ||
              (!identityVerified && !needsPin)
            }
          >
            <CheckCircle2 />
            {submitting ? 'Registering & Starting Monitor…' : 'Confirm Registration'}
          </button>
        </div>
      </form>
    </dialog>
  )
}
