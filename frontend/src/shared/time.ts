export const stamp = (date?: string | null) => date ? new Date(date).toLocaleString('en-GB', {
  day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit',
}) : '—'
