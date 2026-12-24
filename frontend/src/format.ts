export function formatNumber(value: number) {
  return new Intl.NumberFormat('fr-FR').format(value)
}

export function formatDate(value?: string) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('fr-FR')
}

export function formatSize(bytes: number) {
  return bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} Ko` : `${(bytes / 1024 / 1024).toFixed(1)} Mo`
}

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : 'Une erreur est survenue.'
}
