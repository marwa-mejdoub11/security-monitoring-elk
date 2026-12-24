export type Order = 'asc' | 'desc'

export function SortHeader({ label, field, sort, order, onSort }: {
  label: string
  field: string
  sort: string
  order: Order
  onSort: (field: string, order: Order) => void
}) {
  const active = sort === field
  return (
    <th aria-sort={active ? (order === 'asc' ? 'ascending' : 'descending') : 'none'}>
      <button
        className={`sort-button${active ? ' active' : ''}`}
        onClick={() => onSort(field, active && order === 'desc' ? 'asc' : 'desc')}
        type="button"
      >
        {label} <span aria-hidden="true">{active ? (order === 'asc' ? '▲' : '▼') : '↕'}</span>
      </button>
    </th>
  )
}
