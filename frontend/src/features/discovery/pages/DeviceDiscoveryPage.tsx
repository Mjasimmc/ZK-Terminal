import type { System } from '../../../shared/contracts'
import { DeviceList } from '../components/DeviceList'
import { DiscoverySummary } from '../components/DiscoverySummary'
import { NetworkStatus } from '../components/NetworkStatus'
import { RegistrationModal } from '../components/RegistrationModal'
import { useDiscovery } from '../hooks/useDiscovery'

type Props = {
  system: System
  revision: number
  refresh: () => void
}

export default function DeviceDiscoveryPage({ system, revision, refresh }: Props) {
  const {
    snapshot,
    error,
    busy,
    isDiscovering,
    actionBusy,
    filter,
    setFilter,
    searchText,
    setSearchText,
    filteredDevices,
    filterCounts,
    selectedDevice,
    setSelectedDevice,
    notice,
    setNotice,
    triggerRefresh,
    triggerCancel,
  } = useDiscovery(revision, refresh)

  return (
    <div className="discovery-page">
      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}

      {notice && (
        <p
          className={notice.kind === 'ok' ? 'notice-ok' : 'warning'}
          role="status"
        >
          {notice.text}
        </p>
      )}

      <NetworkStatus
        snapshot={snapshot}
        isDiscovering={isDiscovering}
        actionBusy={actionBusy}
        onRefresh={triggerRefresh}
        onCancel={triggerCancel}
      />

      <DiscoverySummary
        summary={snapshot?.summary}
        activeFilter={filter}
        onSelectFilter={setFilter}
      />

      <DeviceList
        devices={filteredDevices}
        filter={filter}
        counts={filterCounts}
        searchText={searchText}
        busy={busy}
        isDiscovering={isDiscovering}
        onFilterChange={setFilter}
        onSearchChange={setSearchText}
        onRegisterClick={device => {
          setNotice(null)
          setSelectedDevice(device)
        }}
      />

      <RegistrationModal
        device={selectedDevice}
        defaultTimezone={system.timezone}
        onCancel={() => setSelectedDevice(null)}
        onRegistered={result => {
          setSelectedDevice(null)
          setNotice({
            kind: 'ok',
            text: `Registered "${result.display_name}" (Serial ${result.serial_number}) under ${result.tenant_name}. Live punch monitoring started.`,
          })
          refresh()
        }}
      />
    </div>
  )
}
