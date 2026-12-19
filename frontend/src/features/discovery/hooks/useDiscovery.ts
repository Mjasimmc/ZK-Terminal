import { useCallback, useEffect, useMemo, useState } from 'react'
import { useQuery, useSearch } from '../../../services/useQuery'
import { cancelDiscovery, refreshDiscovery } from '../services/discoveryApi'
import type {
  DiscoveredDevice,
  DiscoveryFilter,
  DiscoverySnapshot,
} from '../types/discovery'

export function useDiscovery(revision: number, onRefreshEvents: () => void) {
  const [pollTick, setPollTick] = useState(0)
  const { value: snapshot, error, busy } = useQuery<DiscoverySnapshot>(
    'local/discovery',
    revision + pollTick,
  )

  const [filter, setFilter] = useState<DiscoveryFilter>('ALL')
  const [searchText, setSearchText] = useState('')
  const debouncedSearch = useSearch(searchText)
  const [selectedDevice, setSelectedDevice] = useState<DiscoveredDevice | null>(null)
  const [actionBusy, setActionBusy] = useState(false)
  const [notice, setNotice] = useState<{ kind: 'ok' | 'warning'; text: string } | null>(null)

  const isDiscovering = snapshot?.status === 'DISCOVERING'

  useEffect(() => {
    if (!isDiscovering) return
    const timer = window.setInterval(() => {
      setPollTick(t => t + 1)
    }, 1500)
    return () => window.clearInterval(timer)
  }, [isDiscovering])

  const triggerRefresh = useCallback(async () => {
    setActionBusy(true)
    setNotice(null)
    try {
      await refreshDiscovery()
      setPollTick(t => t + 1)
      onRefreshEvents()
    } catch (err) {
      setNotice({ kind: 'warning', text: (err as Error).message })
    } finally {
      setActionBusy(false)
    }
  }, [onRefreshEvents])

  const triggerCancel = useCallback(async () => {
    setActionBusy(true)
    try {
      await cancelDiscovery()
      setPollTick(t => t + 1)
      onRefreshEvents()
    } catch (err) {
      setNotice({ kind: 'warning', text: (err as Error).message })
    } finally {
      setActionBusy(false)
    }
  }, [onRefreshEvents])

  const filteredDevices = useMemo(() => {
    const devices = snapshot?.devices ?? []
    const needle = debouncedSearch.trim().toLowerCase()

    return devices.filter(d => {
      if (filter === 'ATTENDANCE' && !d.compatible) return false
      if (filter === 'REGISTERED' && d.registration_status !== 'REGISTERED') return false
      if (filter === 'UNREGISTERED' && d.registration_status === 'REGISTERED') return false
      if (filter === 'ONLINE' && d.connection_status !== 'CONNECTED') return false
      if (filter === 'OFFLINE' && d.connection_status === 'CONNECTED') return false

      if (!needle) return true
      const haystack = [
        d.device_name,
        d.ip_address,
        d.mac_address ?? '',
        d.manufacturer ?? '',
        d.serial_number ?? '',
        d.model ?? '',
        d.network_interface,
      ]
        .join(' ')
        .toLowerCase()
      return haystack.includes(needle)
    })
  }, [snapshot?.devices, filter, debouncedSearch])

  const filterCounts = useMemo(() => {
    const devices = snapshot?.devices ?? []
    return {
      ALL: devices.length,
      ATTENDANCE: devices.filter(d => d.compatible).length,
      REGISTERED: devices.filter(d => d.registration_status === 'REGISTERED').length,
      UNREGISTERED: devices.filter(d => d.registration_status !== 'REGISTERED').length,
      ONLINE: devices.filter(d => d.connection_status === 'CONNECTED').length,
      OFFLINE: devices.filter(d => d.connection_status !== 'CONNECTED').length,
    }
  }, [snapshot?.devices])

  return {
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
  }
}
