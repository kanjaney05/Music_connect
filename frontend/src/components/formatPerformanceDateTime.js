export function formatPerformanceDateTime(value) {
  const dateTime = new Date(value)
  if (Number.isNaN(dateTime.getTime())) {
    const [date, time = ''] = value.split('T')
    return { date: date || value, time: time || 'Not specified' }
  }

  return {
    date: dateTime.toLocaleDateString(undefined, {
      weekday: 'short',
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    }),
    time: value.includes('T')
      ? dateTime.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
      : 'Not specified',
  }
}
