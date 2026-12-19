import type { DiscoveryFilter, DiscoverySummary as SummaryData } from '../types/discovery'

type Props = {
  summary?: SummaryData
  activeFilter: DiscoveryFilter
  onSelectFilter: (filter: DiscoveryFilter) => void
}

export function DiscoverySummary({ summary, activeFilter, onSelectFilter }: Props) {
  const cards: { label: string; value: number | undefined; filter: DiscoveryFilter; hint: string }[] = [
    {
      label: 'Total Devices Found',
      value: summary?.total_found,
      filter: 'ALL',
      hint: 'Merged across interfaces',
    },
    {
      label: 'Compatible Attendance Devices',
      value: summary?.compatible_attendance,
      filter: 'ATTENDANCE',
      hint: 'Supported biometric terminals',
    },
    {
      label: 'Registered Devices',
      value: summary?.registered,
      filter: 'REGISTERED',
      hint: 'Persisted in MongoDB',
    },
    {
      label: 'Available for Registration',
      value: summary?.available_to_register,
      filter: 'UNREGISTERED',
      hint: 'Ready to click & register',
    },
    {
      label: 'Online Devices',
      value: summary?.online,
      filter: 'ONLINE',
      hint: 'Currently reachable',
    },
  ]

  return (
    <div className="summary-cards" role="region" aria-label="Discovery summary">
      {cards.map(card => (
        <button
          key={card.label}
          type="button"
          className={`summary-card${activeFilter === card.filter ? ' active' : ''}`}
          onClick={() => onSelectFilter(card.filter)}
        >
          <small>{card.label}</small>
          <strong>{card.value ?? '—'}</strong>
          <small>{card.hint}</small>
        </button>
      ))}
    </div>
  )
}
