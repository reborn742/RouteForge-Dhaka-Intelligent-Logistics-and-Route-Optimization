
import { useCallback, useEffect, useMemo, useState } from 'react'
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
} from 'lucide-react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

const API_BASE = '/api/v1'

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
  total_distance_m: number | null
  estimated_duration_s: number | null
  optimization_algorithm: string | null
  optimized_at: string | null
  created_at: string
  updated_at: string
  assignments: DispatchAssignment[]
  stops: DispatchStop[]
}

interface Props {
  onOpenRoutePlanner: () => void
}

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
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'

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
  if (value === null || value === undefined || value === '') return '—'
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

async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`)

  if (!response.ok) {
    let detail = `Request failed (${response.status})`

    try {
      const body = await response.json() as {
        detail?: unknown
      }

      if (typeof body.detail === 'string') {
        detail = body.detail
      } else if (Array.isArray(body.detail)) {
        detail = body.detail.map((item) => {
          if (
            item &&
            typeof item === 'object' &&
            'msg' in item
          ) {
            return String(
              (item as { msg: unknown }).msg,
            )
          }

          return 'Invalid request'
        }).join('; ')
      }
    } catch {
      // Keep the HTTP status message.
    }

    throw new Error(detail)
  }

  return response.json() as Promise<T>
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
        <span className="cc-panel-total">
          {number(total)}
        </span>
      </div>

      {entries.length === 0 ? (
        <p className="cc-muted">
          No status data returned.
        </p>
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
                    width: `${
                      total ? (count / total) * 100 : 0
                    }%`,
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
      Loading live operational data…
    </div>
  )
}

function ExecutionTimeline({
  detail,
}: {
  detail: DispatchDetail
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

  return (
    <section className="cc-panel cc-execution-panel">
      <div className="cc-panel-heading">
        <div>
          <h3>Dispatch run #{detail.id}</h3>
          <p>
            Vehicle #{detail.vehicle_id}
            {' · '}
            {titleCase(detail.status)}
          </p>
        </div>

        <span
          className={`cc-pill ${detail.status}`}
        >
          {titleCase(detail.status)}
        </span>
      </div>

      <div className="cc-execution-summary">
        <div>
          <span>Planned distance</span>
          <strong>
            {detail.total_distance_m == null
              ? '—'
              : `${number(detail.total_distance_m / 1000, 2)} km`}
          </strong>
        </div>

        <div>
          <span>Assignments</span>
          <strong>
            {number(detail.assignments?.length ?? 0)}
          </strong>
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

            return (
              <article
                className="cc-timeline-item"
                key={stop.id}
              >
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

                      <h4>
                        {titleCase(stop.stop_type)}
                      </h4>
                    </div>

                    <span
                      className={`cc-pill ${stop.status}`}
                    >
                      {titleCase(stop.status)}
                    </span>
                  </div>

                  <p className="cc-timeline-address">
                    <MapPin size={14} />
                    {stop.address}
                  </p>

                  <div className="cc-stop-metadata">
                    <span>
                      Assignment #{stop.assignment_id}
                    </span>
                    <span>
                      Stop #{stop.id}
                    </span>
                    <span>
                      {number(stop.latitude, 5)},
                      {' '}
                      {number(stop.longitude, 5)}
                    </span>
                  </div>

                  <div className="cc-stop-times">
                    <div>
                      <Clock3 size={14} />
                      <span>Arrived</span>
                      <strong>
                        {formatDateTime(stop.arrived_at)}
                      </strong>
                    </div>

                    <div>
                      <CheckCircle2 size={14} />
                      <span>Completed</span>
                      <strong>
                        {formatDateTime(stop.completed_at)}
                      </strong>
                    </div>

                    <div>
                      <Activity size={14} />
                      <span>Service time</span>
                      <strong>
                        {formatDuration(
                          stop.arrived_at,
                          stop.completed_at,
                        )}
                      </strong>
                    </div>
                  </div>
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
          <p className="cc-muted">
            No assignments recorded.
          </p>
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
                      <span
                        className={`cc-pill ${assignment.status}`}
                      >
                        {titleCase(assignment.status)}
                      </span>
                    </td>
                    <td>
                      {formatDateTime(assignment.assigned_at)}
                    </td>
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
  onOpenRoutePlanner,
}: Props) {
  const [view, setView] = useState<View>('overview')

  const [overview, setOverview] =
    useState<OverviewData | null>(null)

  const [routes, setRoutes] =
    useState<RouteAnalytics | null>(null)

  const [stops, setStops] =
    useState<StopAnalytics | null>(null)

  const [trends, setTrends] =
    useState<TrendsData | null>(null)

  const [vehicles, setVehicles] = useState<Row[]>([])
  const [deliveries, setDeliveries] = useState<Row[]>([])
  const [dispatchRuns, setDispatchRuns] = useState<Row[]>([])

  const [dispatchDetails, setDispatchDetails] =
    useState<DispatchDetail[]>([])

  const [loading, setLoading] = useState(true)
  const [errors, setErrors] = useState<string[]>([])
  const [lastUpdated, setLastUpdated] =
    useState<string | null>(null)

  const loadData = useCallback(async () => {
    setLoading(true)
    setErrors([])

    const failures: string[] = []

    const jobs = await Promise.allSettled([
      apiGet<OverviewData>('/analytics/overview'),
      apiGet<RouteAnalytics>('/analytics/routes'),
      apiGet<StopAnalytics>('/analytics/stops'),
      apiGet<TrendsData>('/analytics/trends'),
      apiGet<unknown>('/fleet/vehicles?limit=100&offset=0'),
      apiGet<unknown>('/deliveries?limit=100&offset=0'),
      apiGet<unknown>('/dispatch/runs?limit=100&offset=0'),
    ])

    if (jobs[0].status === 'fulfilled') {
      setOverview(jobs[0].value)
    } else {
      failures.push(
        `Overview analytics: ${String(jobs[0].reason)}`,
      )
    }

    if (jobs[1].status === 'fulfilled') {
      setRoutes(jobs[1].value)
    } else {
      failures.push(
        `Route analytics: ${String(jobs[1].reason)}`,
      )
    }

    if (jobs[2].status === 'fulfilled') {
      setStops(jobs[2].value)
    } else {
      failures.push(
        `Stop analytics: ${String(jobs[2].reason)}`,
      )
    }

    if (jobs[3].status === 'fulfilled') {
      setTrends(jobs[3].value)
    } else {
      failures.push(
        `Trend analytics: ${String(jobs[3].reason)}`,
      )
    }

    if (jobs[4].status === 'fulfilled') {
      setVehicles(extractRows(jobs[4].value))
    } else {
      failures.push(`Fleet: ${String(jobs[4].reason)}`)
    }

    if (jobs[5].status === 'fulfilled') {
      setDeliveries(extractRows(jobs[5].value))
    } else {
      failures.push(`Deliveries: ${String(jobs[5].reason)}`)
    }

    if (jobs[6].status === 'fulfilled') {
      const runs = extractRows(jobs[6].value)
      setDispatchRuns(runs)

      const detailJobs = await Promise.allSettled(
        runs
          .filter(
            (run) =>
              typeof run.id === 'number' ||
              typeof run.id === 'string',
          )
          .map((run) =>
            apiGet<DispatchDetail>(
              `/dispatch/runs/${encodeURIComponent(String(run.id))}`,
            ),
          ),
      )

      const details: DispatchDetail[] = []

      detailJobs.forEach((job, index) => {
        if (job.status === 'fulfilled') {
          details.push(job.value)
        } else {
          failures.push(
            `Dispatch detail #${String(runs[index]?.id)}: ${
              job.reason instanceof Error
                ? job.reason.message
                : 'Unable to load details'
            }`,
          )
        }
      })

      setDispatchDetails(details)
    } else {
      setDispatchRuns([])
      setDispatchDetails([])
      failures.push(`Dispatch runs: ${String(jobs[6].reason)}`)
    }

    setErrors(failures)
    setLastUpdated(new Date().toLocaleTimeString())
    setLoading(false)
  }, [])

  useEffect(() => {
    void loadData()
  }, [loadData])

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

  const pendingDeliveries =
    overview?.deliveries_by_status?.pending ?? 0

  const activeRuns =
    (overview?.dispatch_runs_by_status?.ready ?? 0) +
    (overview?.dispatch_runs_by_status?.in_progress ?? 0)

  const activeVehicles = overview?.active_vehicles ?? 0

  const title =
    navigation.find((item) => item.id === view)?.label ??
    'Overview'

  const completedStops = dispatchDetails.reduce(
    (sum, detail) =>
      sum +
      detail.stops.filter(
        (stop) => stop.status === 'completed',
      ).length,
    0,
  )

  const totalStops = dispatchDetails.reduce(
    (sum, detail) => sum + detail.stops.length,
    0,
  )

  return (
    <main className="cc-app">
      <aside className="cc-sidebar">
        <div className="cc-sidebar-label">OPERATIONS</div>

        <div className="cc-nav-list">
          {navigation.map(({ id, label, icon: Icon }) => (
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
            Dhaka operating area
            <br />
            DNCC + DSCC
          </p>

          <button
            type="button"
            onClick={onOpenRoutePlanner}
          >
            <Route size={15} />
            Open route planner
          </button>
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
              Operational data from your local RouteForge backend.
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
              <strong>
                Some data could not be loaded.
              </strong>
              {errors.map((message) => (
                <p key={message}>{message}</p>
              ))}
            </div>
          </div>
        )}

        {loading && !overview ? (
          <LoadingPanel />
        ) : (
          <>
            {view === 'overview' && (
              <>
                <div className="cc-metric-grid">
                  <MetricCard
                    label="ACTIVE VEHICLES"
                    value={number(activeVehicles)}
                    detail={`${
                      number(
                        overview?.vehicles_by_status?.maintenance ?? 0,
                      )
                    } in maintenance`}
                    icon={Truck}
                    tone="blue"
                  />

                  <MetricCard
                    label="PENDING DELIVERIES"
                    value={number(pendingDeliveries)}
                    detail={`${
                      number(
                        overview?.deliveries_by_status?.in_transit ?? 0,
                      )
                    } currently in transit`}
                    icon={Package}
                    tone="orange"
                  />

                  <MetricCard
                    label="ACTIVE DISPATCH RUNS"
                    value={number(activeRuns)}
                    detail={`${
                      number(
                        overview?.dispatch_runs_by_status?.completed ?? 0,
                      )
                    } completed runs`}
                    icon={Route}
                    tone="green"
                  />

                  <MetricCard
                    label="FLEET UTILIZATION"
                    value={
                      overview?.fleet_utilization_percent == null
                        ? '—'
                        : `${number(
                            overview.fleet_utilization_percent,
                            1,
                          )}%`
                    }
                    detail={`${
                      number(
                        overview?.vehicles_on_active_dispatch ?? 0,
                      )
                    } active vehicles on dispatch`}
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

            {view === 'fleet' && (
              <>
                <div className="cc-metric-grid compact">
                  <MetricCard
                    label="ACTIVE"
                    value={number(
                      overview?.vehicles_by_status?.active ?? 0,
                    )}
                    detail="Active vehicle records"
                    icon={Truck}
                  />

                  <MetricCard
                    label="INACTIVE"
                    value={number(
                      overview?.vehicles_by_status?.inactive ?? 0,
                    )}
                    detail="Not currently active"
                    icon={Clock3}
                    tone="orange"
                  />

                  <MetricCard
                    label="MAINTENANCE"
                    value={number(
                      overview?.vehicles_by_status?.maintenance ?? 0,
                    )}
                    detail="Under maintenance"
                    icon={AlertCircle}
                    tone="purple"
                  />

                  <MetricCard
                    label="RETIRED"
                    value={number(
                      overview?.vehicles_by_status?.retired ?? 0,
                    )}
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
                    {
                      key: 'registration_number',
                      label: 'REGISTRATION',
                    },
                    { key: 'vehicle_type', label: 'TYPE' },
                    {
                      key: 'payload_capacity_kg',
                      label: 'CAPACITY (KG)',
                    },
                    { key: 'status', label: 'STATUS' },
                  ]}
                  empty="No vehicle records were returned by the API."
                />
              </>
            )}

            {view === 'deliveries' && (
              <>
                <div className="cc-metric-grid compact">
                  {Object.entries(
                    overview?.deliveries_by_status ?? {},
                  ).map(([status, count]) => (
                    <MetricCard
                      key={status}
                      label={titleCase(status).toUpperCase()}
                      value={number(count)}
                      detail="Delivery records"
                      icon={Package}
                    />
                  ))}
                </div>

                <DataTable
                  title="Delivery requests"
                  rows={deliveryRows}
                  columns={[
                    { key: 'id', label: 'ID' },
                    {
                      key: 'reference_code',
                      label: 'REFERENCE',
                    },
                    {
                      key: 'pickup_address',
                      label: 'PICKUP',
                    },
                    {
                      key: 'delivery_address',
                      label: 'DESTINATION',
                    },
                    {
                      key: 'weight_kg',
                      label: 'WEIGHT (KG)',
                    },
                    { key: 'priority', label: 'PRIORITY' },
                    { key: 'status', label: 'STATUS' },
                  ]}
                  empty="No delivery records were returned by the API."
                />
              </>
            )}

            {view === 'dispatch' && (
              <>
                <div className="cc-metric-grid compact">
                  {Object.entries(
                    overview?.dispatch_runs_by_status ?? {},
                  ).map(([status, count]) => (
                    <MetricCard
                      key={status}
                      label={titleCase(status).toUpperCase()}
                      value={number(count)}
                      detail="Dispatch runs"
                      icon={Route}
                    />
                  ))}
                </div>

                <DataTable
                  title="Dispatch runs"
                  rows={dispatchRows}
                  columns={[
                    { key: 'id', label: 'RUN ID' },
                    {
                      key: 'vehicle_id',
                      label: 'VEHICLE ID',
                    },
                    { key: 'status', label: 'STATUS' },
                    {
                      key: 'total_distance_m',
                      label: 'PLANNED DISTANCE (M)',
                    },
                    {
                      key: 'optimization_algorithm',
                      label: 'ALGORITHM',
                    },
                    {
                      key: 'planned_start_at',
                      label: 'PLANNED START',
                    },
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
                    detail="Runs with loaded execution details"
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
                      No dispatch execution details are available.
                    </div>
                  </section>
                ) : (
                  dispatchDetails.map((detail) => (
                    <ExecutionTimeline
                      key={detail.id}
                      detail={detail}
                    />
                  ))
                )}
              </>
            )}

            {view === 'analytics' && (
              <>
                <div className="cc-metric-grid compact">
                  <MetricCard
                    label="COMPLETED RUNS"
                    value={number(
                      routes?.completed_dispatch_runs ?? 0,
                    )}
                    detail="Completed dispatch runs"
                    icon={CheckCircle2}
                    tone="green"
                  />

                  <MetricCard
                    label="PLANNED DISTANCE"
                    value={
                      routes?.completed_planned_distance_total_m == null
                        ? '—'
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
                    detail={`${number(
                      stops?.total_stops ?? 0,
                    )} total recorded stops`}
                    icon={Package}
                    tone="purple"
                  />

                  <MetricCard
                    label="AVG. SERVICE TIME"
                    value={
                      stops?.average_service_time_s == null
                        ? '—'
                        : `${number(
                            stops.average_service_time_s,
                            1,
                          )} s`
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
                        {trends?.start_date ?? '—'} to{' '}
                        {trends?.end_date ?? '—'} · daily counts
                      </p>
                    </div>
                    <CalendarDays size={18} />
                  </div>

                  {trends?.days?.length ? (
                    <div className="cc-chart">
                      <ResponsiveContainer
                        width="100%"
                        height="100%"
                      >
                        <LineChart data={trends.days}>
                          <CartesianGrid
                            stroke="#263449"
                            strokeDasharray="3 3"
                          />

                          <XAxis
                            dataKey="date"
                            tick={{
                              fill: '#8292a8',
                              fontSize: 10,
                            }}
                            tickFormatter={(value: string) =>
                              value.slice(5)
                            }
                          />

                          <YAxis
                            allowDecimals={false}
                            tick={{
                              fill: '#8292a8',
                              fontSize: 10,
                            }}
                          />

                          <Tooltip
                            contentStyle={{
                              background: '#111b29',
                              border: '1px solid #34445a',
                              borderRadius: 6,
                              color: '#e6eef8',
                            }}
                          />

                          <Line
                            type="monotone"
                            dataKey="dispatches_created"
                            name="Dispatches created"
                            stroke="#58baff"
                            strokeWidth={2}
                            dot={false}
                          />

                          <Line
                            type="monotone"
                            dataKey="deliveries_created"
                            name="Deliveries created"
                            stroke="#31c99b"
                            strokeWidth={2}
                            dot={false}
                          />

                          <Line
                            type="monotone"
                            dataKey="stops_completed"
                            name="Stops completed"
                            stroke="#f1a45c"
                            strokeWidth={2}
                            dot={false}
                          />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <div className="cc-empty">
                      No trend data returned.
                    </div>
                  )}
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
                        <p>
                          Completed-run distance accounting
                        </p>
                      </div>
                      <BarChart3 size={17} />
                    </div>

                    <div className="cc-analytics-list">
                      <div>
                        <span>
                          Runs with planned distance
                        </span>
                        <strong>
                          {number(
                            routes?.completed_runs_with_planned_distance ?? 0,
                          )}
                        </strong>
                      </div>

                      <div>
                        <span>
                          Runs missing planned distance
                        </span>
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
                            ? '—'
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
                      Distance is the optimizer's planned road
                      distance. Service time is recorded
                      arrival-to-completion duration. Neither
                      represents GPS-measured actual driving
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
