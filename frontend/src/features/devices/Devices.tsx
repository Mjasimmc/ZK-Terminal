import { useState } from 'react'
import { ChevronRight, Fingerprint, Plus, RefreshCw } from 'lucide-react'
import type { Device, System } from '../../shared/contracts'
import { stamp } from '../../shared/time'
import { connect, manage } from './connections'

import { useQuery } from '../../services/useQuery'

function SyncHistory({id}: {id: string}) {
  const {value, error, busy} = useQuery<{finished:string;records:number;users:number}[]>('sync-history/' + id, 0)
  return <div>{error || (busy ? 'Loading…' : !value?.length ? 'No completed imports yet.' :
    value.map(run => <p key={run.finished}>{stamp(run.finished)} · {run.records} records · {run.users} employees</p>))}</div>
}

function RecentImports({device}: {device: Device}) {
  const [opened, setOpened] = useState(false)
  return <details onToggle={e => setOpened(e.currentTarget.open)}>
    <summary>Recent completed imports</summary>
    {opened && <SyncHistory key={device.last_sync?.finished} id={device.id} />}
  </details>
}

type Props = { system: System; refresh: () => void }

function DeviceForm({ system, current, done }: {system: System; current?: Device; done: (saved: boolean) => void}) {
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState('')
  const [tested, setTested] = useState(false)
  return <form className="panel form" onChange={() => { setTested(false); setMessage('') }}
    onSubmit={async event => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      setPending(true)
      const action = tested ? 'save' : 'test'
      try {
        const info = await connect(action, data, current?.id)
        if (tested) done(true)
        else {
          setTested(true)
          setMessage('Connected • Serial ' + info.serial + ' • ' + info.users + ' employees • ' + info.records + ' punches')
        }
      } catch (err) { setMessage((err as Error).message); setTested(false) }
      finally { setPending(false) }
    }}>
    <h2>{current ? 'Edit connection' : 'Connect an attendance device'}</h2>
    <p>Read-only ZK TCP connection. Testing reads the serial number and counts. Settings apply only to Eezee.</p>
    <fieldset disabled={pending}>
      <label>Display name<input required name="name" maxLength={60} defaultValue={current?.name} /></label>
      <label>Private IPv4 address<input required name="ip" placeholder="192.168.1.100" defaultValue={current?.ip} /></label>
      <label>TCP port<input required type="number" min={1} max={65535} name="port" defaultValue={current?.port ?? system.device_port} /></label>
      <label>Communication key<input required={!current} type="password" autoComplete="new-password" name="pin"
        pattern="[0-9]+" placeholder={current ? 'Blank keeps key at same address' : 'Enter the exact device key'} /></label>
      <label>Device timezone<input name="timezone" required defaultValue={current?.timezone ?? system.timezone} /></label>
      <label className="check"><input type="checkbox" name="enabled" defaultChecked={current?.enabled ?? true} />Monitor this device</label>
      <label className="check"><input type="checkbox" name="verified" defaultChecked={current?.verified_direction} />
        I verified that this device records 0 as IN and 1 as OUT</label>
    </fieldset>
    {message && <p role="status">{message}</p>}
    <div className="tools"><button disabled={pending}>{pending ? 'Checking…' : tested ? 'Save locally' : 'Test connection'}</button>
      <button type="button" className="plain" disabled={pending} onClick={() => done(false)}>Cancel</button></div>
  </form>
}

export default function Devices({system, refresh}: Props) {
  const [edit, setEdit] = useState<string>()
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  async function act(path: string, notice: string) {
    setBusy(true)
    try { await manage(path); setNote(notice); refresh() }
    catch (e) { setNote((e as Error).message) }
    finally { setBusy(false) }
  }
  if (edit) return <DeviceForm system={system} current={system.devices.find(d => d.id === edit)}
    done={saved => { setEdit(undefined); if (saved) { setNote('Connection saved'); refresh() } }} />
  return <>
    <div className="tools"><button onClick={() => setEdit('new')}><Plus />Add device</button>
      <button className="plain" disabled={busy} onClick={() => act('local/backup', 'Backup queued')}>Back up MongoDB</button></div>
    {note && <p role="status">{note}</p>}
    {!system.devices.length && <div className="panel empty"><Fingerprint /><h2>No saved connections</h2>
      <p>Add a terminal to start collecting punches in the background.</p></div>}
    {system.devices.map(d => <article className="panel device" key={d.id}>
      <div className="row"><h2>{d.name}</h2><span className={d.online ? 'ok' : 'muted'}>
        {d.retired ? 'Removed locally' : !d.enabled ? 'Disabled' : d.phase || 'Connecting'}</span></div>
      <p>{d.ip}:{d.port} · {d.timezone} · Serial {d.serial}</p>
      <dl>{[['Last contact', stamp(d.communication)], ['Last stored', stamp(d.last_sync?.finished)],
        ['Records / capacity', (d.info?.records ?? '—') + ' / ' + (d.info?.capacity || '—')],
        ['Direction', d.verified_direction ? 'Verified 0 / 1' : 'Unknown']].map(([label, value]) =>
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      <RecentImports device={d} />
      {d.conflict && <p className="warning">Import paused due to a conflicting original event. The local queue is retained.</p>}
      {d.error && <p className="warning">{d.error}</p>}
      <div className="tools">
        {!d.retired && d.enabled && <button disabled={busy} onClick={() => act('local/monitor/' + d.id + '/sync', 'Read queued')}>
          <RefreshCw />{d.online ? 'Sync now' : 'Retry connection'}</button>}
        <button className="plain" onClick={() => setEdit(d.id)}>{d.retired ? 'Restore connection' : 'Edit'}<ChevronRight /></button>
        {!d.retired && <button disabled={busy} className="link" onClick={() =>
          act('local/monitor/' + d.id + '/retire', 'Connection removed. History retained.')}>Remove locally</button>}
      </div>
    </article>)}
    <p>Last database backup · {system.backup}</p>
  </>
}
