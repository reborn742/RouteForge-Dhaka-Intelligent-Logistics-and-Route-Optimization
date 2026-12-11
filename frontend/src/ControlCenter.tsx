
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowUpRight,
  Boxes,
  CalendarDays,
  CheckCircle2,
  Clock3,
  RefreshCw,
  Truck,
  Package,
  Route,
  BarChart3,
  MapPin,
  CircleDot,
  Plus,
  Search,
  Trash2,
  Zap,
  Play,
  ClipboardCheck,
} from 'lucide-react'
import {
  apiDelete,
  apiGet,
  apiPost,
  type AuthUser,
} from './api'
const DeliveryManagement = lazy(() => import('./DeliveryManagement'))
const AnalyticsChart = lazy(() => import('./AnalyticsChart'))

type View =
  | 'overview'
  | 'fleet'
  | 'deliveries'
  | 'dispatch'
  | 'execution'
  | 'analytics'

interface OverviewData {
  generated_at: string
  dispatch_runs_by_status: Record<string, number>
  deliveries_by_status: Record<string, number>
  vehicles_by_status: Record<string, number>
  active_vehicles: number
  vehicles_on_active_dispatch: number
  fleet_utilization_percent: number | null
}

interface RouteAnalytics {
  generated_at: string
  completed_dispatch_runs: number
  completed_runs_with_planned_distance: number
  completed_runs_missing_planned_distance: number
  completed_planned_distance_total_m: number | null
  completed_planned_distance_average_m: number | null
  completed_runs_by_algorithm: Record<string, number>
}

interface StopAnalytics {
  generated_at: string
  stops_by_status: Record<string, number>
  total_stops: number
  completed_stops: number
  completed_stops_with_valid_service_time: number
  completed_stops_without_valid_service_time: number
  average_service_time_s: number | null
  total_service_time_s: number
}

interface TrendDay {
  date: string
  dispatches_created: number
  deliveries_created: number
  stops_completed: number
}

interface TrendsData {
  generated_at: string
  start_date: string
  end_date: string
  days: TrendDay[]
}

type Row = Record<string, unknown>

interface DispatchStop {
  id: number
  dispatch_run_id: number
  assignment_id: number
  stop_type: string
  sequence: number
  address: string
  latitude: number
  longitude: number
  status: string
  arrived_at: string | null
  completed_at: string | null
  created_at: string
}

interface DispatchAssignment {
  id: number
  dispatch_run_id: number
  delivery_id: number
  status: string
  assigned_at: string
  updated_at: string
}

interface DispatchDetail {
  id: number
  vehicle_id: number
  status: string
  start_latitude: number
  start_longitude: number
  end_latitude: number | null
  end_longitude: number | null
  planned_start_at?: string | null
  total_distance_m: number | null
  estimated_duration_s: number | null
  optimization_algorithm: string | null
  optimized_at: string | null
  created_at: string
  updated_at: string
  assignments: DispatchAssignment[]
  stops: DispatchStop[]
}

interface PlaceResult {
  id: string
  name: string
  display_name: string
  latitude: number
  longitude: number
  is_within_network_bounds: boolean
  nearest_road_distance_m: number
  is_routable: boolean
}

interface LocationSearchResponse {
  query: string
  results: PlaceResult[]
  network_coverage: string
  attribution: string
  attribution_url: string
}

interface Props {
  user: AuthUser
  onOpenRoutePlanner: () => void
}

const fullAccessRoles = ['admin', 'dispatcher'] as const

const navigation: {
  id: View
  label: string
  icon: typeof Activity
}[] = [
  { id: 'overview', label: 'Overview', icon: Activity },
  { id: 'fleet', label: 'Fleet', icon: Truck },
  { id: 'deliveries', label: 'Deliveries', icon: Package },
  { id: 'dispatch', label: 'Dispatch', icon: Boxes },
  { id: 'execution', label: 'Execution', icon: Route },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
]

function number(value: unknown, digits = 0): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '-'
  }

  return new Intl.NumberFormat('en-US', {
    maximumFractionDigits: digits,
  }).format(value)
}

function titleCase(value: string): string {
  return value
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === '') {
    return '-'
  }

  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'number') return number(value, 2)
  if (typeof value === 'string') return value.replaceAll('_', ' ')

  return String(value)
}

function formatDateTime(value: string | null | undefined): string {
  if (!value) return 'Not recorded'

  const date = new Date(value)

  if (Number.isNaN(date.getTime())) return 'Invalid timestamp'

  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date)
}

function formatDuration(
  start: string | null,
  end: string | null,
): string {
  if (!start || !end) return 'Not available'

  const startTime = new Date(start).getTime()
  const endTime = new Date(end).getTime()

  if (
    !Number.isFinite(startTime) ||
    !Number.isFinite(endTime) ||
    endTime < startTime
  ) {
    return 'Not available'
  }

  const seconds = Math.round((endTime - startTime) / 1000)

  if (seconds < 60) return `${seconds} sec`

  const minutes = Math.floor(seconds / 60)
  const remainingSeconds = seconds % 60

  return `${minutes} min ${remainingSeconds} sec`
}

function errorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : String(error)
}

function extractRows(payload: unknown): Row[] {
  if (Array.isArray(payload)) {
    return payload.filter(
      (item): item is Row =>
        !!item && typeof item === 'object',
    )
  }

  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>

    for (const key of [
      'items',
      'results',
      'data',
      'vehicles',
      'deliveries',
      'dispatch_runs',
    ]) {
      if (Array.isArray(record[key])) {
        return (record[key] as unknown[]).filter(
          (item): item is Row =>
            !!item && typeof item === 'object',
        )
      }
    }
  }

  return []
}

function MetricCard({
  label,
  value,
  detail,
  icon: Icon,
  tone = 'blue',
}: {
  label: string
  value: string
  detail: string
  icon: typeof Activity
  tone?: 'blue' | 'green' | 'orange' | 'purple'
}) {
  return (
    <article className="cc-metric-card">
      <div className={`cc-metric-icon ${tone}`}>
        <Icon size={18} />
      </div>
      <div className="cc-metric-label">{label}</div>
      <div className="cc-metric-value">{value}</div>
      <div className="cc-metric-detail">{detail}</div>
    </article>
  )
}

function StatusBreakdown({
  title,
  values,
}: {
  title: string
  values?: Record<string, number>
}) {
  const entries = Object.entries(values ?? {})
  const total = entries.reduce(
    (sum, [, count]) => sum + count,
    0,
  )

  return (
    <section className="cc-panel">
      <div className="cc-panel-heading">
        <div>
          <h3>{title}</h3>
          <p>Current database status counts</p>
        </div>
        <span className="cc-panel-total">{number(total)}</span>
      </div>

      {entries.length === 0 ? (
        <p className="cc-muted">No status data returned.</p>
      ) : (
        <div className="cc-status-list">
          {entries.map(([status, count]) => (
            <div className="cc-status-row" key={status}>
              <span className={`cc-status-dot ${status}`} />
              <span>{titleCase(status)}</span>
              <strong>{number(count)}</strong>
              <div className="cc-status-track">
                <span
                  style={{
                    width: `${total ? (count / total) * 100 : 0}%`,
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

function DataTable({
  title,
  rows,
  columns,
  empty,
}: {
  title: string
  rows: Row[]
  columns: { key: string; label: string }[]
  empty: string
}) {
  return (
    <section className="cc-panel">
      <div className="cc-panel-heading">
        <div>
          <h3>{title}</h3>
          <p>Live records returned by the RouteForge API</p>
        </div>
        <span className="cc-panel-total">
          {number(rows.length)} records
        </span>
      </div>

      {rows.length === 0 ? (
        <div className="cc-empty">
          <Package size={22} />
          <span>{empty}</span>
        </div>
      ) : (
        <div className="cc-table-wrap">
          <table className="cc-table">
            <thead>
              <tr>
                {columns.map((column) => (
                  <th key={column.key}>{column.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={String(row.id ?? index)}>
                  {columns.map((column) => (
                    <td key={column.key}>
                      {column.key === 'status' ? (
                        <span
                          className={`cc-pill ${String(
                            row[column.key] ?? '',
                          ).toLowerCase()}`}
                        >
                          {displayValue(row[column.key])}
                        </span>
                      ) : (
                        displayValue(row[column.key])
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function LoadingPanel() {
  return (
    <div className="cc-loading">
      <span className="cc-spinner" />
      Loading live operational data...
    </div>
  )
}

function DispatchLocationSearch({
  id,
  label,
  query,
  onQueryChange,
  results,
  selected,
  searching,
  onSearch,
  onSelect,
}: {
  id: string
  label: string
  query: string
  onQueryChange: (value: string) => void
  results: PlaceResult[]
  selected: PlaceResult | null
  searching: boolean
  onSearch: () => void
  onSelect: (place: PlaceResult) => void
}) {
  return (
    <div className="cc-dispatch-location">
      <label className="cc-dispatch-label" htmlFor={id}>
        {label}
      </label>

      <div className="cc-dispatch-search-row">
        <input
          id={id}
          className="cc-dispatch-input"
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              onSearch()
            }
          }}
          placeholder="Search a Dhaka location..."
          maxLength={200}
        />

        <button
          type="button"
          className="cc-refresh"
          onClick={onSearch}
          disabled={searching || query.trim().length < 3}
        >
          {searching ? (
            <RefreshCw size={15} className="cc-refreshing" />
          ) : (
            <Search size={15} />
          )}
          Search
        </button>
      </div>

      {results.length > 0 && (
        <div className="cc-dispatch-location-results">
          {results.map((place) => (
            <button
              type="button"
              key={place.id}
              className={`cc-dispatch-location-result ${
                selected?.id === place.id ? 'selected' : ''
              }`}
              onClick={() => onSelect(place)}
            >
              <span className="cc-dispatch-result-name">
                <MapPin size={15} />
                {place.name}
              </span>
              <span className="cc-dispatch-result-address">
                {place.display_name}
              </span>
              <span
                className={`cc-dispatch-routable ${
                  place.is_routable ? 'yes' : 'no'
                }`}
              >
                {place.is_routable
                  ? 'Routable'
                  : 'Outside routable road coverage'}
              </span>
            </button>
          ))}
        </div>
      )}

      {selected && (
        <div className="cc-dispatch-selected-location">
          <CheckCircle2 size={16} />
          <span>
            Selected: <strong>{selected.name}</strong>
            {' - '}
            {number(selected.latitude, 5)}, {number(selected.longitude, 5)}
          </span>
        </div>
      )}

      <p className="cc-dispatch-help">
        Search and select a location. Coordinates are taken from the
        location search result, not entered manually.
      </p>
    </div>
  )
}

function ExecutionTimeline({
  detail,
  operatorMode,
  actionLoading,
  onStopAction,
}: {
  detail: DispatchDetail
  operatorMode: boolean
  actionLoading: string | null
  onStopAction: (
    runId: number,
    stopId: number,
    action: 'arrive' | 'complete',
  ) => void
}) {
  const stops = [...(detail.stops ?? [])].sort(
    (a, b) => a.sequence - b.sequence,
  )

  const completedStops = stops.filter(
    (stop) => stop.status === 'completed',
  ).length

  const progress = stops.length
    ? (completedStops / stops.length) * 100
    : 0

  const nextStop = stops.find(
    (stop) => stop.status !== 'completed',
  )

  const canExecute =
    operatorMode &&
    detail.status === 'in_progress' &&
    nextStop !== undefined &&
    ['pending', 'arrived'].includes(nextStop.status)

  return (
    <section className="cc-panel cc-execution-panel">
      <div className="cc-panel-heading">
        <div>
          <h3>Dispatch run #{detail.id}</h3>
          <p>
            Vehicle #{detail.vehicle_id}
            {' - '}
            {titleCase(detail.status)}
          </p>
        </div>

        <span className={`cc-pill ${detail.status}`}>
          {titleCase(detail.status)}
        </span>
      </div>

      <div className="cc-execution-summary">
        <div>
          <span>Planned distance</span>
          <strong>
            {detail.total_distance_m == null
              ? '-'
              : `${number(detail.total_distance_m / 1000, 2)} km`}
          </strong>
        </div>

        <div>
          <span>Assignments</span>
          <strong>{number(detail.assignments?.length ?? 0)}</strong>
        </div>

        <div>
          <span>Completed stops</span>
          <strong>
            {completedStops} / {stops.length}
          </strong>
        </div>
      </div>

      <div className="cc-execution-progress">
        <div>
          <span>Stop completion</span>
          <strong>{number(progress, 0)}%</strong>
        </div>
        <div className="cc-status-track">
          <span style={{ width: `${progress}%` }} />
        </div>
      </div>

      {operatorMode && detail.status !== 'in_progress' && (
        <p className="cc-muted">
          This run is not currently in progress. A dispatcher must start
          a ready run before its stops can be executed.
        </p>
      )}

      {stops.length === 0 ? (
        <div className="cc-empty">
          <Route size={22} />
          No stops recorded for this dispatch run.
        </div>
      ) : (
        <div className="cc-timeline">
          {stops.map((stop, index) => {
            const completed = stop.status === 'completed'
            const arrived = stop.status === 'arrived'
            const isNext = nextStop?.id === stop.id
            const actionKey = `${detail.id}:${stop.id}`
            const busy = actionLoading === actionKey

            return (
              <article className="cc-timeline-item" key={stop.id}>
                <div className="cc-timeline-marker">
                  {completed ? (
                    <CheckCircle2 size={19} />
                  ) : arrived ? (
                    <MapPin size={19} />
                  ) : (
                    <CircleDot size={19} />
                  )}

                  {index !== stops.length - 1 && (
                    <span className="cc-timeline-line" />
                  )}
                </div>

                <div className="cc-timeline-content">
                  <div className="cc-timeline-heading">
                    <div>
                      <span className="cc-timeline-sequence">
                        STOP {stop.sequence}
                      </span>
                      <h4>{titleCase(stop.stop_type)}</h4>
                    </div>

                    <span className={`cc-pill ${stop.status}`}>
                      {titleCase(stop.status)}
                    </span>
                  </div>

                  <p className="cc-timeline-address">
                    <MapPin size={14} />
                    {stop.address}
                  </p>

                  <div className="cc-stop-metadata">
                    <span>Assignment #{stop.assignment_id}</span>
                    <span>Stop #{stop.id}</span>
                    <span>
                      {number(stop.latitude, 5)}, {number(stop.longitude, 5)}
                    </span>
                  </div>

                  <div className="cc-stop-times">
                    <div>
                      <Clock3 size={14} />
                      <span>Arrived</span>
                      <strong>{formatDateTime(stop.arrived_at)}</strong>
                    </div>

                    <div>
                      <CheckCircle2 size={14} />
                      <span>Completed</span>
                      <strong>{formatDateTime(stop.completed_at)}</strong>
                    </div>

                    <div>
                      <Activity size={14} />
                      <span>Service time</span>
                      <strong>
                        {formatDuration(stop.arrived_at, stop.completed_at)}
                      </strong>
                    </div>
                  </div>

                  {canExecute && isNext && (
                    <div style={{ marginTop: 14 }}>
                      <button
                        type="button"
                        className="cc-refresh"
                        disabled={busy}
                        onClick={() =>
                          onStopAction(
                            detail.id,
                            stop.id,
                            arrived ? 'complete' : 'arrive',
                          )
                        }
                      >
                        {busy ? (
                          <RefreshCw size={15} className="cc-refreshing" />
                        ) : arrived ? (
                          <CheckCircle2 size={15} />
                        ) : (
                          <MapPin size={15} />
                        )}
                        {busy
                          ? 'Updating...'
                          : arrived
                            ? 'Complete stop'
                            : 'Mark arrival'}
                      </button>
                    </div>
                  )}
                </div>
              </article>
            )
          })}
        </div>
      )}

      <div className="cc-assignment-section">
        <div className="cc-panel-heading">
          <div>
            <h3>Delivery assignments</h3>
            <p>Assignments associated with this dispatch</p>
          </div>
          <span className="cc-panel-total">
            {number(detail.assignments?.length ?? 0)}
          </span>
        </div>

        {(detail.assignments ?? []).length === 0 ? (
          <p className="cc-muted">No assignments recorded.</p>
        ) : (
          <div className="cc-table-wrap">
            <table className="cc-table">
              <thead>
                <tr>
                  <th>ASSIGNMENT</th>
                  <th>DELIVERY</th>
                  <th>STATUS</th>
                  <th>ASSIGNED AT</th>
                </tr>
              </thead>
              <tbody>
                {detail.assignments.map((assignment) => (
                  <tr key={assignment.id}>
                    <td>#{assignment.id}</td>
                    <td>#{assignment.delivery_id}</td>
                    <td>
                      <span className={`cc-pill ${assignment.status}`}>
                        {titleCase(assignment.status)}
                      </span>
                    </td>
                    <td>{formatDateTime(assignment.assigned_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  )
}

export default function ControlCenter({
  user,
  onOpenRoutePlanner,
}: Props) {
  const isOperator = user.role === 'operator'
  const hasFullAccess = fullAccessRoles.includes(
    user.role as (typeof fullAccessRoles)[number],
  )
  const isViewer = user.role === 'viewer'

  const availableNavigation = isOperator
    ? navigation.filter((item) => item.id === 'execution')
    : navigation.filter((item) => {
        if (item.id === 'execution') return hasFullAccess
        return true
      })

  const [view, setView] = useState<View>(
    isOperator ? 'execution' : 'overview',
  )

  const [overview, setOverview] = useState<OverviewData | null>(null)
  const [routes, setRoutes] = useState<RouteAnalytics | null>(null)
  const [stops, setStops] = useState<StopAnalytics | null>(null)
  const [trends, setTrends] = useState<TrendsData | null>(null)

  const [vehicles, setVehicles] = useState<Row[]>([])
  const [deliveries, setDeliveries] = useState<Row[]>([])
  const [dispatchRuns, setDispatchRuns] = useState<Row[]>([])
  const [dispatchDetails, setDispatchDetails] = useState<DispatchDetail[]>([])

  const [loading, setLoading] = useState(true)
  const [actionLoading, setActionLoading] = useState<string | null>(null)
  const [errors, setErrors] = useState<string[]>([])
  const [lastUpdated, setLastUpdated] = useState<string | null>(null)

  const [vehicleId, setVehicleId] = useState('')

  const [originQuery, setOriginQuery] = useState('')
  const [originResults, setOriginResults] = useState<PlaceResult[]>([])
  const [selectedOrigin, setSelectedOrigin] = useState<PlaceResult | null>(null)
  const [searchingOrigin, setSearchingOrigin] = useState(false)

  const [destinationQuery, setDestinationQuery] = useState('')
  const [destinationResults, setDestinationResults] = useState<PlaceResult[]>([])
  const [selectedDestination, setSelectedDestination] =
    useState<PlaceResult | null>(null)
  const [searchingDestination, setSearchingDestination] = useState(false)

  const [plannedStartAt, setPlannedStartAt] = useState('')

  const [creatingRun, setCreatingRun] = useState(false)
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null)
  const [assignmentDeliveryId, setAssignmentDeliveryId] = useState('')
  const [dispatchNotice, setDispatchNotice] = useState<string | null>(null)

  const loadData = useCallback(async () => {
    setLoading(true)
    setErrors([])

    const failures: string[] = []

    const loadDispatchData = async () => {
      const payload = await apiGet<unknown>(
        '/dispatch/runs?limit=100&offset=0',
      )
      const runs = extractRows(payload)
      setDispatchRuns(runs)

      const validRuns = runs.filter(
        (run) =>
          typeof run.id === 'number' ||
          (typeof run.id === 'string' && run.id.length > 0),
      )

      const detailResults = await Promise.allSettled(
        validRuns.map((run) =>
          apiGet<DispatchDetail>(
            `/dispatch/runs/${encodeURIComponent(String(run.id))}`,
          ),
        ),
      )

      const details: DispatchDetail[] = []

      detailResults.forEach((result, index) => {
        if (result.status === 'fulfilled') {
          details.push(result.value)
        } else {
          failures.push(
            `Dispatch detail #${String(validRuns[index]?.id)}: ${errorMessage(result.reason)}`,
          )
        }
      })

      setDispatchDetails(details)

      setSelectedRunId((current) => {
        if (current !== null && details.some((detail) => detail.id === current)) {
          return current
        }

        const firstDraft = details.find((detail) => detail.status === 'draft')
        return firstDraft?.id ?? details[0]?.id ?? null
      })
    }

    if (isOperator) {
      try {
        await loadDispatchData()
      } catch (error) {
        failures.push(`Assigned dispatch runs: ${errorMessage(error)}`)
        setDispatchRuns([])
        setDispatchDetails([])
      }
    } else {
      const jobs: {
        label: string
        run: () => Promise<void>
      }[] = [
        {
          label: 'Overview analytics',
          run: async () => {
            setOverview(await apiGet<OverviewData>('/analytics/overview'))
          },
        },
        {
          label: 'Route analytics',
          run: async () => {
            setRoutes(await apiGet<RouteAnalytics>('/analytics/routes'))
          },
        },
        {
          label: 'Stop analytics',
          run: async () => {
            setStops(await apiGet<StopAnalytics>('/analytics/stops'))
          },
        },
        {
          label: 'Trend analytics',
          run: async () => {
            setTrends(await apiGet<TrendsData>('/analytics/trends'))
          },
        },
        {
          label: 'Fleet',
          run: async () => {
            const payload = await apiGet<unknown>(
              '/fleet/vehicles?limit=100&offset=0',
            )
            setVehicles(extractRows(payload))
          },
        },
        {
          label: 'Deliveries',
          run: async () => {
            const payload = await apiGet<unknown>(
              '/deliveries?limit=100&offset=0',
            )
            setDeliveries(extractRows(payload))
          },
        },
        {
          label: 'Dispatch runs',
          run: loadDispatchData,
        },
      ]

      await Promise.all(
        jobs.map(async (job) => {
          try {
            await job.run()
          } catch (error) {
            failures.push(`${job.label}: ${errorMessage(error)}`)
          }
        }),
      )
    }

    setErrors(failures)
    setLastUpdated(new Date().toLocaleTimeString())
    setLoading(false)
  }, [isOperator])

  useEffect(() => {
    void loadData()
  }, [loadData])

  useEffect(() => {
    if (!availableNavigation.some((item) => item.id === view)) {
      setView(isOperator ? 'execution' : 'overview')
    }
  }, [availableNavigation, isOperator, view])

  const deliveryRows = useMemo(
    () => deliveries.slice(0, 100),
    [deliveries],
  )

  const vehicleRows = useMemo(
    () => vehicles.slice(0, 100),
    [vehicles],
  )

  const dispatchRows = useMemo(
    () => dispatchRuns.slice(0, 100),
    [dispatchRuns],
  )

  const activeVehicles = useMemo(
    () =>
      vehicles.filter(
        (vehicle) => String(vehicle.status ?? '').toLowerCase() === 'active',
      ),
    [vehicles],
  )

  const pendingDeliveries = useMemo(
    () =>
      deliveries.filter(
        (delivery) =>
          String(delivery.status ?? '').toLowerCase() === 'pending',
      ),
    [deliveries],
  )

  const selectedDispatch = useMemo(
    () =>
      dispatchDetails.find((detail) => detail.id === selectedRunId) ?? null,
    [dispatchDetails, selectedRunId],
  )

  const pendingDeliveriesForSelectedRun = useMemo(() => {
    if (!selectedDispatch) return pendingDeliveries

    const assignedDeliveryIds = new Set(
      selectedDispatch.assignments.map((assignment) => assignment.delivery_id),
    )

    return pendingDeliveries.filter(
      (delivery) =>
        typeof delivery.id === 'number' &&
        !assignedDeliveryIds.has(delivery.id),
    )
  }, [pendingDeliveries, selectedDispatch])

  const pendingDeliveryCount =
    overview?.deliveries_by_status?.pending ?? 0

  const activeRunCount =
    (overview?.dispatch_runs_by_status?.ready ?? 0) +
    (overview?.dispatch_runs_by_status?.in_progress ?? 0)

  const activeVehicleCount = overview?.active_vehicles ?? 0

  const title =
    navigation.find((item) => item.id === view)?.label ?? 'Overview'

  const completedStops = dispatchDetails.reduce(
    (sum, detail) =>
      sum +
      detail.stops.filter((stop) => stop.status === 'completed').length,
    0,
  )

  const totalStops = dispatchDetails.reduce(
    (sum, detail) => sum + detail.stops.length,
    0,
  )

  const searchLocation = async (
    queryValue: string,
    setResults: (results: PlaceResult[]) => void,
    setSelected: (place: PlaceResult | null) => void,
    setSearching: (searching: boolean) => void,
    label: string,
  ) => {
    const query = queryValue.trim()

    if (query.length < 3) {
      setErrors([`Enter at least 3 characters to search for the ${label}.`])
      return
    }

    setSearching(true)
    setErrors([])
    setResults([])
    setSelected(null)
    setDispatchNotice(null)

    try {
      const params = new URLSearchParams({ q: query })
      const response = await apiGet<LocationSearchResponse>(
        `/locations/search?${params.toString()}`,
      )

      setResults(response.results ?? [])

      if (!response.results?.length) {
        setDispatchNotice(`No matching ${label} locations were found.`)
      }
    } catch (error) {
      setErrors([`${titleCase(label)} search failed: ${errorMessage(error)}`])
    } finally {
      setSearching(false)
    }
  }

  const searchOrigin = () =>
    searchLocation(
      originQuery,
      setOriginResults,
      setSelectedOrigin,
      setSearchingOrigin,
      'starting',
    )

  const searchDestination = () =>
    searchLocation(
      destinationQuery,
      setDestinationResults,
      setSelectedDestination,
      setSearchingDestination,
      'ending',
    )

  const handleCreateDispatch = async () => {
    if (!hasFullAccess) return

    const selectedVehicleId = Number(vehicleId)

    if (!Number.isInteger(selectedVehicleId) || selectedVehicleId <= 0) {
      setErrors(['Select an active vehicle before creating a dispatch run.'])
      return
    }

    if (!selectedOrigin) {
      setErrors(['Search for and select a starting location first.'])
      return
    }

    if (!selectedOrigin.is_routable) {
      setErrors(['The selected starting location is not routable. Choose another result.'])
      return
    }

    if (destinationQuery.trim() && !selectedDestination) {
      setErrors([
        'You entered an ending location. Search for and select an ending location, or clear the ending-location field.',
      ])
      return
    }

    if (selectedDestination && !selectedDestination.is_routable) {
      setErrors(['The selected ending location is not routable. Choose another result.'])
      return
    }

    let plannedStartIso: string | null = null

    if (plannedStartAt) {
      const plannedDate = new Date(plannedStartAt)

      if (Number.isNaN(plannedDate.getTime())) {
        setErrors(['The planned start date and time is invalid.'])
        return
      }

      plannedStartIso = plannedDate.toISOString()
    }

    setCreatingRun(true)
    setErrors([])
    setDispatchNotice(null)

    try {
      const body: Record<string, unknown> = {
        vehicle_id: selectedVehicleId,
        start_latitude: selectedOrigin.latitude,
        start_longitude: selectedOrigin.longitude,
      }

      if (selectedDestination) {
        body.end_latitude = selectedDestination.latitude
        body.end_longitude = selectedDestination.longitude
      }

      if (plannedStartIso) {
        body.planned_start_at = plannedStartIso
      }

      const created = await apiPost<Record<string, unknown>>(
        '/dispatch/runs',
        body,
      )

      const createdId =
        typeof created?.id === 'number'
          ? created.id
          : typeof created?.id === 'string'
            ? Number(created.id)
            : null

      setOriginQuery('')
      setOriginResults([])
      setSelectedOrigin(null)

      setDestinationQuery('')
      setDestinationResults([])
      setSelectedDestination(null)

      setPlannedStartAt('')
      setVehicleId('')

      setDispatchNotice(
        createdId
          ? `Draft dispatch run #${createdId} created.`
          : 'Draft dispatch run created.',
      )

      await loadData()

      if (createdId !== null && Number.isInteger(createdId)) {
        setSelectedRunId(createdId)
      }
    } catch (error) {
      setErrors([`Unable to create dispatch run: ${errorMessage(error)}`])
    } finally {
      setCreatingRun(false)
    }
  }

  const handleAddAssignment = async () => {
    if (!selectedDispatch || selectedDispatch.status !== 'draft') return

    const deliveryId = Number(assignmentDeliveryId)

    if (!Number.isInteger(deliveryId) || deliveryId <= 0) {
      setErrors(['Select a pending delivery to assign.'])
      return
    }

    const key = `assignment:${selectedDispatch.id}`
    setActionLoading(key)
    setErrors([])
    setDispatchNotice(null)

    try {
      await apiPost(
        `/dispatch/runs/${selectedDispatch.id}/assignments`,
        { delivery_id: deliveryId },
      )

      setAssignmentDeliveryId('')
      setDispatchNotice(
        `Delivery #${deliveryId} added to dispatch run #${selectedDispatch.id}.`,
      )
      await loadData()
    } catch (error) {
      setErrors([`Unable to add delivery assignment: ${errorMessage(error)}`])
    } finally {
      setActionLoading(null)
    }
  }

  const handleRemoveAssignment = async (
    runId: number,
    assignmentId: number,
  ) => {
    const key = `assignment:${runId}`
    setActionLoading(key)
    setErrors([])
    setDispatchNotice(null)

    try {
      await apiDelete(
        `/dispatch/runs/${runId}/assignments/${assignmentId}`,
      )

      setDispatchNotice(`Assignment #${assignmentId} removed from the draft.`)
      await loadData()
    } catch (error) {
      setErrors([
        `Unable to remove assignment #${assignmentId}: ${errorMessage(error)}`,
      ])
    } finally {
      setActionLoading(null)
    }
  }

  const handleDispatchTransition = async (
    runId: number,
    action: 'optimize' | 'ready' | 'start',
  ) => {
    const key = `run:${runId}`
    setActionLoading(key)
    setErrors([])
    setDispatchNotice(null)

    try {
      await apiPost(
        `/dispatch/runs/${runId}/${action}`,
      )

      const messages = {
        optimize: `Dispatch run #${runId} optimized.`,
        ready: `Dispatch run #${runId} marked ready.`,
        start: `Dispatch run #${runId} started.`,
      }

      setDispatchNotice(messages[action])
      await loadData()
    } catch (error) {
      setErrors([
        `Unable to ${action} dispatch run #${runId}: ${errorMessage(error)}`,
      ])
    } finally {
      setActionLoading(null)
    }
  }

  const handleStopAction = async (
    runId: number,
    stopId: number,
    action: 'arrive' | 'complete',
  ) => {
    const actionKey = `${runId}:${stopId}`
    setActionLoading(actionKey)
    setErrors([])

    try {
      await apiPost<void>(
        `/dispatch/runs/${runId}/stops/${stopId}/${action}`,
      )
      await loadData()
    } catch (error) {
      setErrors([`Unable to ${action} at stop #${stopId}: ${errorMessage(error)}`])
    } finally {
      setActionLoading(null)
    }
  }

  const dispatchActionBusy =
    selectedDispatch !== null &&
    actionLoading === `run:${selectedDispatch.id}`

  return (
    <main className="cc-app">
      <style>{`
        .cc-dispatch-management {
          display: grid;
          gap: 18px;
          margin-bottom: 20px;
        }
        .cc-dispatch-form-grid {
          display: grid;
          grid-template-columns: minmax(180px, .8fr) minmax(280px, 1.5fr);
          gap: 18px;
          align-items: start;
        }
        .cc-dispatch-label {
          display: block;
          margin-bottom: 8px;
          color: #aab9cb;
          font-size: 12px;
          font-weight: 700;
          letter-spacing: .05em;
          text-transform: uppercase;
        }
        .cc-dispatch-input,
        .cc-dispatch-select {
          width: 100%;
          min-height: 42px;
          box-sizing: border-box;
          padding: 10px 12px;
          color: #e6eef8;
          background: #0b1420;
          border: 1px solid #34445a;
          border-radius: 7px;
          outline: none;
        }
        .cc-dispatch-input:focus,
        .cc-dispatch-select:focus {
          border-color: #58baff;
        }
        .cc-dispatch-search-row {
          display: flex;
          gap: 8px;
        }
        .cc-dispatch-search-row .cc-dispatch-input {
          flex: 1;
          min-width: 0;
        }
        .cc-dispatch-location-results {
          display: grid;
          gap: 7px;
          margin-top: 10px;
        }
        .cc-dispatch-location-result {
          display: grid;
          gap: 5px;
          width: 100%;
          padding: 11px 12px;
          color: #dce7f4;
          text-align: left;
          background: #0d1724;
          border: 1px solid #29394d;
          border-radius: 7px;
          cursor: pointer;
        }
        .cc-dispatch-location-result:hover,
        .cc-dispatch-location-result.selected {
          border-color: #58baff;
          background: #122338;
        }
        .cc-dispatch-result-name {
          display: flex;
          align-items: center;
          gap: 7px;
          font-weight: 700;
        }
        .cc-dispatch-result-address,
        .cc-dispatch-help {
          color: #8292a8;
          font-size: 12px;
          line-height: 1.5;
        }
        .cc-dispatch-routable {
          font-size: 11px;
          font-weight: 700;
        }
        .cc-dispatch-routable.yes {
          color: #45d6a5;
        }
        .cc-dispatch-routable.no {
          color: #f0a45e;
        }
        .cc-dispatch-selected-location {
          display: flex;
          align-items: flex-start;
          gap: 8px;
          margin-top: 10px;
          padding: 10px;
          color: #45d6a5;
          background: #10251f;
          border: 1px solid #245342;
          border-radius: 7px;
          font-size: 12px;
        }
        .cc-dispatch-help {
          margin: 8px 0 0;
        }
        .cc-dispatch-form-actions,
        .cc-dispatch-action-row {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 9px;
          margin-top: 15px;
        }
        .cc-dispatch-primary,
        .cc-dispatch-secondary,
        .cc-dispatch-danger {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          gap: 7px;
          min-height: 38px;
          padding: 8px 12px;
          color: #eaf4ff;
          background: #17659b;
          border: 1px solid #287fb8;
          border-radius: 7px;
          font-size: 12px;
          font-weight: 700;
          cursor: pointer;
        }
        .cc-dispatch-secondary {
          background: #172538;
          border-color: #3b506b;
        }
        .cc-dispatch-danger {
          min-height: 30px;
          padding: 5px 8px;
          color: #ffb0a8;
          background: #321b20;
          border-color: #714047;
        }
        .cc-dispatch-primary:disabled,
        .cc-dispatch-secondary:disabled,
        .cc-dispatch-danger:disabled {
          opacity: .45;
          cursor: not-allowed;
        }
        .cc-dispatch-selected-run {
          display: grid;
          gap: 15px;
        }
        .cc-dispatch-run-summary {
          display: grid;
          grid-template-columns: repeat(4, minmax(0, 1fr));
          gap: 10px;
        }
        .cc-dispatch-run-summary > div {
          padding: 12px;
          background: #0c1521;
          border: 1px solid #26364a;
          border-radius: 7px;
        }
        .cc-dispatch-run-summary span {
          display: block;
          margin-bottom: 6px;
          color: #8292a8;
          font-size: 11px;
        }
        .cc-dispatch-run-summary strong {
          color: #e6eef8;
          font-size: 15px;
        }
        .cc-dispatch-assignment-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .cc-dispatch-assignment-row > div {
          display: grid;
          gap: 4px;
        }
        .cc-dispatch-assignment-row small {
          color: #8292a8;
        }
        .cc-dispatch-notice {
          display: flex;
          align-items: center;
          gap: 8px;
          margin-bottom: 14px;
          padding: 11px 13px;
          color: #7ce0b9;
          background: #10251f;
          border: 1px solid #245342;
          border-radius: 7px;
          font-size: 13px;
        }
        .cc-dispatch-section-divider {
          height: 1px;
          margin: 4px 0;
          background: #263449;
        }
        .cc-dispatch-datetime {
          margin-top: 16px;
          max-width: 420px;
        }
        @media (max-width: 760px) {
          .cc-dispatch-form-grid {
            grid-template-columns: 1fr;
          }
          .cc-dispatch-run-summary {
            grid-template-columns: repeat(2, minmax(0, 1fr));
          }
          .cc-dispatch-assignment-row {
            align-items: flex-start;
          }
        }
      `}</style>

      <aside className="cc-sidebar">
        <div className="cc-sidebar-label">OPERATIONS</div>

        <div className="cc-nav-list">
          {availableNavigation.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              className={view === id ? 'active' : ''}
              onClick={() => setView(id)}
            >
              <Icon size={17} />
              {label}
            </button>
          ))}
        </div>

        <div className="cc-sidebar-bottom">
          <div className="cc-local-status">
            <span />
            LOCAL API
          </div>

          <p>
            {user.full_name}
            <br />
            {titleCase(user.role)}
            <br />
            Dhaka operating area
            <br />
            DNCC + DSCC
          </p>

          {hasFullAccess && (
            <button
              type="button"
              onClick={onOpenRoutePlanner}
            >
              <Route size={15} />
              Open route planner
            </button>
          )}
        </div>
      </aside>

      <section className="cc-main">
        <header className="cc-topline">
          <div>
            <div className="cc-eyebrow">
              ROUTEFORGE / OPERATIONS
            </div>
            <h1>{title}</h1>
            <p>
              {isOperator
                ? 'Your assigned dispatch runs and stop execution.'
                : isViewer
                  ? 'Read-only operational data from RouteForge.'
                  : 'Operational data from your local RouteForge backend.'}
            </p>
          </div>

          <div className="cc-top-actions">
            <span className="cc-updated">
              {lastUpdated
                ? `Updated ${lastUpdated}`
                : 'Not yet refreshed'}
            </span>

            <button
              type="button"
              className="cc-refresh"
              onClick={() => void loadData()}
              disabled={loading}
            >
              <RefreshCw
                size={15}
                className={loading ? 'cc-refreshing' : ''}
              />
              Refresh
            </button>
          </div>
        </header>

        {errors.length > 0 && (
          <div className="cc-error" role="alert">
            <AlertCircle size={17} />
            <div>
              <strong>Some data or actions could not be completed.</strong>
              {errors.map((message) => (
                <p key={message}>{message}</p>
              ))}
            </div>
          </div>
        )}

        {dispatchNotice && (
          <div className="cc-dispatch-notice" role="status">
            <CheckCircle2 size={16} />
            {dispatchNotice}
          </div>
        )}

        {loading && dispatchDetails.length === 0 && !overview ? (
          <LoadingPanel />
        ) : (
          <>
            {view === 'overview' && !isOperator && (
              <>
                <div className="cc-metric-grid">
                  <MetricCard
                    label="ACTIVE VEHICLES"
                    value={number(activeVehicleCount)}
                    detail={`${number(
                      overview?.vehicles_by_status?.maintenance ?? 0,
                    )} in maintenance`}
                    icon={Truck}
                    tone="blue"
                  />

                  <MetricCard
                    label="PENDING DELIVERIES"
                    value={number(pendingDeliveryCount)}
                    detail={`${number(
                      overview?.deliveries_by_status?.in_transit ?? 0,
                    )} currently in transit`}
                    icon={Package}
                    tone="orange"
                  />

                  <MetricCard
                    label="ACTIVE DISPATCH RUNS"
                    value={number(activeRunCount)}
                    detail={`${number(
                      overview?.dispatch_runs_by_status?.completed ?? 0,
                    )} completed runs`}
                    icon={Route}
                    tone="green"
                  />

                  <MetricCard
                    label="FLEET UTILIZATION"
                    value={
                      overview?.fleet_utilization_percent == null
                        ? '-'
                        : `${number(overview.fleet_utilization_percent, 1)}%`
                    }
                    detail={`${number(
                      overview?.vehicles_on_active_dispatch ?? 0,
                    )} active vehicles on dispatch`}
                    icon={Activity}
                    tone="purple"
                  />
                </div>

                <div className="cc-two-col">
                  <StatusBreakdown
                    title="Delivery pipeline"
                    values={overview?.deliveries_by_status}
                  />

                  <StatusBreakdown
                    title="Dispatch run status"
                    values={overview?.dispatch_runs_by_status}
                  />
                </div>

                <div className="cc-two-col">
                  <StatusBreakdown
                    title="Fleet status"
                    values={overview?.vehicles_by_status}
                  />

                  <section className="cc-panel cc-quick-panel">
                    <div className="cc-panel-heading">
                      <div>
                        <h3>Operational shortcuts</h3>
                        <p>Open a live operational dataset</p>
                      </div>
                      <ArrowUpRight size={17} />
                    </div>

                    <div className="cc-shortcuts">
                      <button onClick={() => setView('fleet')}>
                        <Truck size={16} />
                        Review fleet
                      </button>

                      <button onClick={() => setView('deliveries')}>
                        <Package size={16} />
                        Review deliveries
                      </button>

                      <button onClick={() => setView('dispatch')}>
                        <Boxes size={16} />
                        Review dispatch runs
                      </button>

                      <button onClick={() => setView('analytics')}>
                        <BarChart3 size={16} />
                        View analytics
                      </button>
                    </div>
                  </section>
                </div>
              </>
            )}

            {view === 'fleet' && !isOperator && (
              <>
                <div className="cc-metric-grid compact">
                  <MetricCard
                    label="ACTIVE"
                    value={number(overview?.vehicles_by_status?.active ?? 0)}
                    detail="Active vehicle records"
                    icon={Truck}
                  />

                  <MetricCard
                    label="INACTIVE"
                    value={number(overview?.vehicles_by_status?.inactive ?? 0)}
                    detail="Not currently active"
                    icon={Clock3}
                    tone="orange"
                  />

                  <MetricCard
                    label="MAINTENANCE"
                    value={number(overview?.vehicles_by_status?.maintenance ?? 0)}
                    detail="Under maintenance"
                    icon={AlertCircle}
                    tone="purple"
                  />

                  <MetricCard
                    label="RETIRED"
                    value={number(overview?.vehicles_by_status?.retired ?? 0)}
                    detail="Retired fleet records"
                    icon={CheckCircle2}
                    tone="green"
                  />
                </div>

                <DataTable
                  title="Fleet vehicles"
                  rows={vehicleRows}
                  columns={[
                    { key: 'id', label: 'ID' },
                    { key: 'registration_number', label: 'REGISTRATION' },
                    { key: 'vehicle_type', label: 'TYPE' },
                    { key: 'payload_capacity_kg', label: 'CAPACITY (KG)' },
                    { key: 'status', label: 'STATUS' },
                  ]}
                  empty="No vehicle records were returned by the API."
                />
              </>
            )}

            {view === 'deliveries' && !isOperator && (
              <>
                <div className="cc-metric-grid compact">
                  {Object.entries(overview?.deliveries_by_status ?? {}).map(
                    ([status, count]) => (
                      <MetricCard
                        key={status}
                        label={titleCase(status).toUpperCase()}
                        value={number(count)}
                        detail="Delivery records"
                        icon={Package}
                      />
                    ),
                  )}
                </div>

                <Suspense fallback={<LoadingPanel />}>
                  <DeliveryManagement
                    deliveries={deliveryRows}
                    canManage={hasFullAccess}
                    onRefresh={loadData}
                  />
                </Suspense>
              </>
            )}

            {view === 'dispatch' && !isOperator && (
              <>
                {hasFullAccess && (
                  <div className="cc-dispatch-management">
                    <section className="cc-panel">
                      <div className="cc-panel-heading">
                        <div>
                          <h3>Create dispatch run</h3>
                          <p>
                            Create a draft using an active vehicle and
                            searchable Dhaka locations.
                          </p>
                        </div>
                        <Plus size={18} />
                      </div>

                      <div className="cc-dispatch-form-grid">
                        <div>
                          <label
                            className="cc-dispatch-label"
                            htmlFor="dispatch-vehicle"
                          >
                            Active vehicle
                          </label>

                          <select
                            id="dispatch-vehicle"
                            className="cc-dispatch-select"
                            value={vehicleId}
                            onChange={(event) => setVehicleId(event.target.value)}
                          >
                            <option value="">Select vehicle</option>
                            {activeVehicles.map((vehicle) => (
                              <option
                                key={String(vehicle.id)}
                                value={String(vehicle.id)}
                              >
                                {String(vehicle.registration_number ?? `Vehicle #${vehicle.id}`)}
                                {' - '}
                                {String(vehicle.vehicle_type ?? 'Vehicle')}
                                {' - '}
                                {number(vehicle.payload_capacity_kg, 1)} kg
                              </option>
                            ))}
                          </select>

                          {activeVehicles.length === 0 && (
                            <p className="cc-dispatch-help">
                              No active vehicles were returned by the fleet API.
                            </p>
                          )}
                        </div>

                        <DispatchLocationSearch
                          id="dispatch-origin"
                          label="Starting location"
                          query={originQuery}
                          onQueryChange={(value) => {
                            setOriginQuery(value)
                            setSelectedOrigin(null)
                            setOriginResults([])
                            setDispatchNotice(null)
                          }}
                          results={originResults}
                          selected={selectedOrigin}
                          searching={searchingOrigin}
                          onSearch={() => void searchOrigin()}
                          onSelect={setSelectedOrigin}
                        />
                      </div>

                      <div style={{ marginTop: 18 }}>
                        <DispatchLocationSearch
                          id="dispatch-destination"
                          label="Ending location (optional)"
                          query={destinationQuery}
                          onQueryChange={(value) => {
                            setDestinationQuery(value)
                            setSelectedDestination(null)
                            setDestinationResults([])
                            setDispatchNotice(null)
                          }}
                          results={destinationResults}
                          selected={selectedDestination}
                          searching={searchingDestination}
                          onSearch={() => void searchDestination()}
                          onSelect={setSelectedDestination}
                        />
                      </div>

                      <div className="cc-dispatch-datetime">
                        <label
                          className="cc-dispatch-label"
                          htmlFor="dispatch-planned-start"
                        >
                          Planned start time (optional)
                        </label>
                        <input
                          id="dispatch-planned-start"
                          className="cc-dispatch-input"
                          type="datetime-local"
                          value={plannedStartAt}
                          onChange={(event) =>
                            setPlannedStartAt(event.target.value)
                          }
                        />
                        <p className="cc-dispatch-help">
                          The selected local time is converted to a timezone-aware
                          UTC timestamp before it is sent to the API.
                        </p>
                      </div>

                      <div className="cc-dispatch-form-actions">
                        <button
                          type="button"
                          className="cc-dispatch-primary"
                          onClick={() => void handleCreateDispatch()}
                          disabled={
                            creatingRun ||
                            !hasFullAccess ||
                            !vehicleId ||
                            !selectedOrigin?.is_routable ||
                            (destinationQuery.trim().length > 0 &&
                              !selectedDestination) ||
                            (selectedDestination !== null &&
                              !selectedDestination.is_routable)
                          }
                        >
                          {creatingRun ? (
                            <RefreshCw size={15} className="cc-refreshing" />
                          ) : (
                            <Plus size={15} />
                          )}
                          {creatingRun ? 'Creating draft...' : 'Create draft run'}
                        </button>
                      </div>
                    </section>

                    <section className="cc-panel">
                      <div className="cc-panel-heading">
                        <div>
                          <h3>Manage dispatch run</h3>
                          <p>
                            Assign pending deliveries, optimize the route,
                            and advance its lifecycle.
                          </p>
                        </div>
                        <ClipboardCheck size={18} />
                      </div>

                      {dispatchDetails.length === 0 ? (
                        <div className="cc-empty">
                          <Route size={22} />
                          Create a draft dispatch run to begin managing assignments.
                        </div>
                      ) : (
                        <div className="cc-dispatch-selected-run">
                          <div>
                            <label
                              className="cc-dispatch-label"
                              htmlFor="dispatch-run-select"
                            >
                              Select dispatch run
                            </label>

                            <select
                              id="dispatch-run-select"
                              className="cc-dispatch-select"
                              value={selectedRunId ?? ''}
                              onChange={(event) =>
                                setSelectedRunId(
                                  event.target.value
                                    ? Number(event.target.value)
                                    : null,
                                )
                              }
                            >
                              {dispatchDetails.map((detail) => (
                                <option key={detail.id} value={detail.id}>
                                  Run #{detail.id}
                                  {' - '}
                                  {titleCase(detail.status)}
                                  {' - Vehicle #'}
                                  {detail.vehicle_id}
                                </option>
                              ))}
                            </select>
                          </div>

                          {selectedDispatch && (
                            <>
                              <div className="cc-dispatch-run-summary">
                                <div>
                                  <span>Run status</span>
                                  <strong>
                                    <span className={`cc-pill ${selectedDispatch.status}`}>
                                      {titleCase(selectedDispatch.status)}
                                    </span>
                                  </strong>
                                </div>

                                <div>
                                  <span>Vehicle</span>
                                  <strong>#{selectedDispatch.vehicle_id}</strong>
                                </div>

                                <div>
                                  <span>Assignments</span>
                                  <strong>
                                    {number(selectedDispatch.assignments.length)}
                                  </strong>
                                </div>

                                <div>
                                  <span>Planned distance</span>
                                  <strong>
                                    {selectedDispatch.total_distance_m == null
                                      ? 'Not optimized'
                                      : `${number(selectedDispatch.total_distance_m / 1000, 2)} km`}
                                  </strong>
                                </div>
                              </div>

                              {selectedDispatch.status === 'draft' && (
                                <>
                                  <div className="cc-dispatch-section-divider" />

                                  <div>
                                    <label
                                      className="cc-dispatch-label"
                                      htmlFor="dispatch-delivery-select"
                                    >
                                      Add pending delivery
                                    </label>

                                    <div className="cc-dispatch-search-row">
                                      <select
                                        id="dispatch-delivery-select"
                                        className="cc-dispatch-select"
                                        value={assignmentDeliveryId}
                                        onChange={(event) =>
                                          setAssignmentDeliveryId(event.target.value)
                                        }
                                      >
                                        <option value="">
                                          Select delivery to assign
                                        </option>
                                        {pendingDeliveriesForSelectedRun.map(
                                          (delivery) => (
                                            <option
                                              key={String(delivery.id)}
                                              value={String(delivery.id)}
                                            >
                                              #{String(delivery.id)}
                                              {' - '}
                                              {String(
                                                delivery.reference_code ??
                                                  'No reference',
                                              )}
                                              {' - '}
                                              {String(delivery.pickup_address ?? 'Pickup')}
                                              {' -> '}
                                              {String(
                                                delivery.delivery_address ??
                                                  'Destination',
                                              )}
                                            </option>
                                          ),
                                        )}
                                      </select>

                                      <button
                                        type="button"
                                        className="cc-dispatch-primary"
                                        onClick={() => void handleAddAssignment()}
                                        disabled={
                                          !assignmentDeliveryId ||
                                          actionLoading ===
                                            `assignment:${selectedDispatch.id}`
                                        }
                                      >
                                        {actionLoading ===
                                        `assignment:${selectedDispatch.id}` ? (
                                          <RefreshCw
                                            size={15}
                                            className="cc-refreshing"
                                          />
                                        ) : (
                                          <Plus size={15} />
                                        )}
                                        Add
                                      </button>
                                    </div>

                                    {pendingDeliveriesForSelectedRun.length === 0 && (
                                      <p className="cc-dispatch-help">
                                        No unassigned pending deliveries are currently
                                        available in the loaded delivery records.
                                      </p>
                                    )}
                                  </div>

                                  {selectedDispatch.assignments.length > 0 && (
                                    <div>
                                      <label className="cc-dispatch-label">
                                        Current assignments
                                      </label>

                                      <div style={{ display: 'grid', gap: 9 }}>
                                        {selectedDispatch.assignments.map(
                                          (assignment) => (
                                            <div
                                              className="cc-dispatch-assignment-row"
                                              key={assignment.id}
                                            >
                                              <div>
                                                <strong>
                                                  Delivery #{assignment.delivery_id}
                                                </strong>
                                                <small>
                                                  Assignment #{assignment.id}
                                                  {' - '}
                                                  {titleCase(assignment.status)}
                                                </small>
                                              </div>

                                              <button
                                                type="button"
                                                className="cc-dispatch-danger"
                                                onClick={() =>
                                                  void handleRemoveAssignment(
                                                    selectedDispatch.id,
                                                    assignment.id,
                                                  )
                                                }
                                                disabled={
                                                  actionLoading ===
                                                  `assignment:${selectedDispatch.id}`
                                                }
                                              >
                                                <Trash2 size={14} />
                                                Remove
                                              </button>
                                            </div>
                                          ),
                                        )}
                                      </div>
                                    </div>
                                  )}
                                </>
                              )}

                              <div className="cc-dispatch-section-divider" />

                              <div>
                                <label className="cc-dispatch-label">
                                  Dispatch lifecycle
                                </label>

                                <div className="cc-dispatch-action-row">
                                  {selectedDispatch.status === 'draft' && (
                                    <button
                                      type="button"
                                      className="cc-dispatch-primary"
                                      onClick={() =>
                                        void handleDispatchTransition(
                                          selectedDispatch.id,
                                          'optimize',
                                        )
                                      }
                                      disabled={
                                        dispatchActionBusy ||
                                        selectedDispatch.assignments.length === 0
                                      }
                                      title={
                                        selectedDispatch.assignments.length === 0
                                          ? 'Add at least one delivery assignment first'
                                          : 'Optimize the draft route'
                                      }
                                    >
                                      {dispatchActionBusy ? (
                                        <RefreshCw
                                          size={15}
                                          className="cc-refreshing"
                                        />
                                      ) : (
                                        <Zap size={15} />
                                      )}
                                      Optimize route
                                    </button>
                                  )}

                                  {selectedDispatch.status === 'optimized' && (
                                    <button
                                      type="button"
                                      className="cc-dispatch-primary"
                                      onClick={() =>
                                        void handleDispatchTransition(
                                          selectedDispatch.id,
                                          'ready',
                                        )
                                      }
                                      disabled={dispatchActionBusy}
                                    >
                                      {dispatchActionBusy ? (
                                        <RefreshCw
                                          size={15}
                                          className="cc-refreshing"
                                        />
                                      ) : (
                                        <ClipboardCheck size={15} />
                                      )}
                                      Mark ready
                                    </button>
                                  )}

                                  {selectedDispatch.status === 'ready' && (
                                    <button
                                      type="button"
                                      className="cc-dispatch-primary"
                                      onClick={() =>
                                        void handleDispatchTransition(
                                          selectedDispatch.id,
                                          'start',
                                        )
                                      }
                                      disabled={dispatchActionBusy}
                                    >
                                      {dispatchActionBusy ? (
                                        <RefreshCw
                                          size={15}
                                          className="cc-refreshing"
                                        />
                                      ) : (
                                        <Play size={15} />
                                      )}
                                      Start dispatch
                                    </button>
                                  )}

                                  {selectedDispatch.status === 'in_progress' && (
                                    <span className="cc-pill in_progress">
                                      Dispatch in progress
                                    </span>
                                  )}

                                  {selectedDispatch.status === 'completed' && (
                                    <span className="cc-pill completed">
                                      Dispatch completed
                                    </span>
                                  )}

                                  {selectedDispatch.status === 'cancelled' && (
                                    <span className="cc-pill cancelled">
                                      Dispatch cancelled
                                    </span>
                                  )}
                                </div>

                                <p className="cc-dispatch-help">
                                  Actions follow the backend lifecycle:
                                  Draft -&gt; Optimized -&gt; Ready -&gt; In progress.
                                  Backend validation remains authoritative.
                                </p>
                              </div>
                            </>
                          )}
                        </div>
                      )}
                    </section>
                  </div>
                )}

                <div className="cc-metric-grid compact">
                  {Object.entries(overview?.dispatch_runs_by_status ?? {}).map(
                    ([status, count]) => (
                      <MetricCard
                        key={status}
                        label={titleCase(status).toUpperCase()}
                        value={number(count)}
                        detail="Dispatch runs"
                        icon={Route}
                      />
                    ),
                  )}
                </div>

                <DataTable
                  title="Dispatch runs"
                  rows={dispatchRows}
                  columns={[
                    { key: 'id', label: 'RUN ID' },
                    { key: 'vehicle_id', label: 'VEHICLE ID' },
                    { key: 'status', label: 'STATUS' },
                    { key: 'total_distance_m', label: 'PLANNED DISTANCE (M)' },
                    { key: 'optimization_algorithm', label: 'ALGORITHM' },
                    { key: 'planned_start_at', label: 'PLANNED START' },
                  ]}
                  empty="No dispatch runs were returned by the API."
                />
              </>
            )}

            {view === 'execution' && (
              <>
                <div className="cc-metric-grid compact">
                  <MetricCard
                    label="DISPATCH RUNS"
                    value={number(dispatchDetails.length)}
                    detail={
                      isOperator
                        ? 'Runs assigned to your account'
                        : 'Runs with loaded execution details'
                    }
                    icon={Route}
                    tone="blue"
                  />

                  <MetricCard
                    label="TOTAL STOPS"
                    value={number(totalStops)}
                    detail="Recorded stops across loaded runs"
                    icon={MapPin}
                    tone="purple"
                  />

                  <MetricCard
                    label="COMPLETED STOPS"
                    value={number(completedStops)}
                    detail="Stops marked completed"
                    icon={CheckCircle2}
                    tone="green"
                  />

                  <MetricCard
                    label="REMAINING STOPS"
                    value={number(totalStops - completedStops)}
                    detail="Not yet completed"
                    icon={Clock3}
                    tone="orange"
                  />
                </div>

                {dispatchDetails.length === 0 ? (
                  <section className="cc-panel">
                    <div className="cc-empty">
                      <Route size={22} />
                      {isOperator
                        ? 'No dispatch runs are currently assigned to your account.'
                        : 'No dispatch execution details are available.'}
                    </div>
                  </section>
                ) : (
                  dispatchDetails.map((detail) => (
                    <ExecutionTimeline
                      key={detail.id}
                      detail={detail}
                      operatorMode={isOperator}
                      actionLoading={actionLoading}
                      onStopAction={handleStopAction}
                    />
                  ))
                )}
              </>
            )}

            {view === 'analytics' && !isOperator && (
              <>
                <div className="cc-metric-grid compact">
                  <MetricCard
                    label="COMPLETED RUNS"
                    value={number(routes?.completed_dispatch_runs ?? 0)}
                    detail="Completed dispatch runs"
                    icon={CheckCircle2}
                    tone="green"
                  />

                  <MetricCard
                    label="PLANNED DISTANCE"
                    value={
                      routes?.completed_planned_distance_total_m == null
                        ? '-'
                        : `${number(
                            routes.completed_planned_distance_total_m / 1000,
                            2,
                          )} km`
                    }
                    detail="Sum of completed runs' planned distances"
                    icon={Route}
                  />

                  <MetricCard
                    label="COMPLETED STOPS"
                    value={number(stops?.completed_stops ?? 0)}
                    detail={`${number(stops?.total_stops ?? 0)} total recorded stops`}
                    icon={Package}
                    tone="purple"
                  />

                  <MetricCard
                    label="AVG. SERVICE TIME"
                    value={
                      stops?.average_service_time_s == null
                        ? '-'
                        : `${number(stops.average_service_time_s, 1)} s`
                    }
                    detail="Arrival-to-completion time; not travel time"
                    icon={Clock3}
                    tone="orange"
                  />
                </div>

                <section className="cc-panel cc-chart-panel">
                  <div className="cc-panel-heading">
                    <div>
                      <h3>Operational activity</h3>
                      <p>
                        {trends?.start_date ?? '-'} to {trends?.end_date ?? '-'}
                        {' - '}daily counts
                      </p>
                    </div>
                    <CalendarDays size={18} />
                  </div>

                  <Suspense fallback={<LoadingPanel />}>
                    <AnalyticsChart days={trends?.days ?? []} />
                  </Suspense>
                </section>

                <div className="cc-two-col">
                  <StatusBreakdown
                    title="Stop status"
                    values={stops?.stops_by_status}
                  />

                  <section className="cc-panel">
                    <div className="cc-panel-heading">
                      <div>
                        <h3>Route optimization</h3>
                        <p>Completed-run distance accounting</p>
                      </div>
                      <BarChart3 size={17} />
                    </div>

                    <div className="cc-analytics-list">
                      <div>
                        <span>Runs with planned distance</span>
                        <strong>
                          {number(
                            routes?.completed_runs_with_planned_distance ?? 0,
                          )}
                        </strong>
                      </div>

                      <div>
                        <span>Runs missing planned distance</span>
                        <strong>
                          {number(
                            routes?.completed_runs_missing_planned_distance ?? 0,
                          )}
                        </strong>
                      </div>

                      <div>
                        <span>Average planned distance</span>
                        <strong>
                          {routes?.completed_planned_distance_average_m == null
                            ? '-'
                            : `${number(
                                routes.completed_planned_distance_average_m / 1000,
                                2,
                              )} km`}
                        </strong>
                      </div>

                      <div>
                        <span>Valid recorded service times</span>
                        <strong>
                          {number(
                            stops?.completed_stops_with_valid_service_time ?? 0,
                          )}
                        </strong>
                      </div>
                    </div>

                    <p className="cc-footnote">
                      Distance is the optimizer's planned road distance.
                      Service time is recorded arrival-to-completion duration.
                      Neither represents GPS-measured actual driving
                      performance.
                    </p>
                  </section>
                </div>
              </>
            )}
          </>
        )}
      </section>
    </main>
  )
}
