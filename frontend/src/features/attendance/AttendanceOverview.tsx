import { lazy, Suspense, useState } from 'react'
import { useEvents } from '../../services/useEvents'
import { useQuery } from '../../services/useQuery'
import type { Filter, System } from '../../shared/contracts'
import { DailyPresencePage } from './DailyPresencePage'
import { Dashboard, type Page } from './Dashboard'
import { History } from './History'
import { LiveMonitorPage } from './LiveMonitorPage'

const Devices = lazy(() => import('../devices/Devices'))
const DeviceDiscoveryPage = lazy(() => import('../discovery/pages/DeviceDiscoveryPage'))
const Employees = lazy(() => import('../employees/Employees'))

export function AttendanceOverview() {
  const { revision, connected, refresh } = useEvents()
  const { value: system, error } = useQuery<System>('system', revision)
  const [page, setPage] = useState<Page>('History')
  const [filter, setFilter] = useState<Filter>({})

  function navigate(name: Page, nextFilter: Filter = {}) {
    setFilter(nextFilter)
    setPage(name)
    window.scrollTo({ top: 0, behavior: 'smooth' })
    document.querySelector('.app-content')?.scrollTo({ top: 0, behavior: 'smooth' })
  }
  const timeline = (f: Filter) => navigate('History', f)

  return (
    <Dashboard {...{ page, connected, system, error, revision, refresh, navigate }}>
      {!system && !error && <p role="status">Connecting to the local service…</p>}
      {system && (
        <Suspense fallback={<p role="status">Loading…</p>}>
          {page === 'Overview' && (
            <DailyPresencePage
              system={system}
              revision={revision}
              refresh={refresh}
              timeline={timeline}
              onDiscover={() => navigate('Discover')}
            />
          )}
          {page === 'Live' && (
            <LiveMonitorPage
              system={system}
              revision={revision}
              connected={connected}
              timeline={timeline}
            />
          )}
          {page === 'History' && (
            <History
              key={filter.records ? 'records' : filter.employee || 'all'}
              system={system}
              revision={revision}
              filter={filter}
              refresh={refresh}
            />
          )}
          {page === 'Employees' && (
            <Employees
              system={system}
              revision={revision}
              refresh={refresh}
              timeline={timeline}
            />
          )}
          {page === 'Discover' && (
            <DeviceDiscoveryPage
              system={system}
              revision={revision}
              refresh={refresh}
            />
          )}
          {page === 'Devices' && (
            <Devices
              system={system}
              revision={revision}
              refresh={refresh}
              onDiscover={() => navigate('Discover')}
            />
          )}
        </Suspense>
      )}
    </Dashboard>
  )
}
