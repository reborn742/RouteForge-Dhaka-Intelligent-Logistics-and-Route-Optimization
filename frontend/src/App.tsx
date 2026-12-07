
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  Activity,
  ArrowDownUp,
  Clock3,
  Crosshair,
  GitBranch,
  MapPin,
  Navigation,
  Route,
  Search,
  ShieldCheck,
  Sparkles,
  Target,
  X,
  Zap,
} from 'lucide-react'
import {
  CircleMarker,
  MapContainer,
  Polyline,
  Popup,
  TileLayer,
  useMap,
  useMapEvents,
} from 'react-leaflet'
import type { LatLngExpression } from 'leaflet'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import './App.css'

type Algorithm = 'dijkstra' | 'astar' | 'both'
type LocationSlot = 'origin' | 'destination'

interface Coordinate {
  latitude: number
  longitude: number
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

interface SelectedLocation {
  label: string
  displayName: string
  coordinate: Coordinate
  isRoutable: boolean | null
  source: 'search' | 'map'
}

interface LocationSearchResponse {
  query: string
  results: PlaceResult[]
  network_coverage: string
  attribution: string
  attribution_url: string
}

interface AlgorithmResult {
  algorithm: 'Dijkstra' | 'A*'
  distance_m: number
  distance_km: number
  execution_time_ms: number
  explored_nodes: number
  path_node_count: number
  geometry: {
    type: 'LineString'
    coordinates: [number, number][]
  }
}

interface SnappedLocation {
  requested: Coordinate
  node_id: string
  snapped_coordinate: Coordinate
  snapping_distance_m: number
}

interface RoutingResponse {
  network: {
    source: string
    attribution: string
    attribution_url: string
    nodes: number
    directed_edges: number
    crs: string
  }
  origin: SnappedLocation
  destination: SnappedLocation
  algorithm_results: AlgorithmResult[]
}

const API_BASE = '/api/v1'
const DHAKA_CENTER: LatLngExpression = [23.7806, 90.407]

function formatNumber(value: number, digits = 2) {
  return new Intl.NumberFormat('en-US', {
    maximumFractionDigits: digits,
  }).format(value)
}

function toSelectedLocation(place: PlaceResult): SelectedLocation {
  return {
    label: place.name,
    displayName: place.display_name,
    coordinate: {
      latitude: place.latitude,
      longitude: place.longitude,
    },
    isRoutable: place.is_routable,
    source: 'search',
  }
}

async function readApiError(response: Response): Promise<string> {
  try {
    const body: { detail?: unknown } = await response.json()

    if (typeof body.detail === 'string') {
      return body.detail
    }

    if (Array.isArray(body.detail)) {
      return body.detail
        .map((item) =>
          typeof item?.msg === 'string' ? item.msg : 'Invalid request',
        )
        .join('; ')
    }
  } catch {
    // The response may not contain JSON.
  }

  return `Request failed with status ${response.status}.`
}

function MapViewport({
  positions,
}: {
  positions: LatLngExpression[]
}) {
  const map = useMap()

  useEffect(() => {
    if (positions.length > 1) {
      map.fitBounds(L.latLngBounds(positions), {
        padding: [45, 45],
        maxZoom: 16,
      })
    } else if (positions.length === 1) {
      map.setView(positions[0], 15)
    }
  }, [map, positions])

  return null
}

function MapClickPicker({
  enabled,
  onPick,
}: {
  enabled: boolean
  onPick: (latitude: number, longitude: number) => void
}) {
  useMapEvents({
    click(event) {
      if (enabled) {
        onPick(event.latlng.lat, event.latlng.lng)
      }
    },
  })

  return null
}

function LocationSearchField({
  slot,
  selected,
  onSelect,
  onClear,
}: {
  slot: LocationSlot
  selected: SelectedLocation | null
  onSelect: (location: SelectedLocation) => void
  onClear: () => void
}) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<PlaceResult[]>([])
  const [searching, setSearching] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const isOrigin = slot === 'origin'

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const normalizedQuery = query.trim()

    if (normalizedQuery.length < 3) {
      setError('Enter at least three characters.')
      return
    }

    setSearching(true)
    setError(null)
    setResults([])

    try {
      const params = new URLSearchParams({
        q: normalizedQuery,
      })

      const response = await fetch(
        `${API_BASE}/locations/search?${params.toString()}`,
      )

      if (!response.ok) {
        throw new Error(await readApiError(response))
      }

      const body = (await response.json()) as LocationSearchResponse

      setResults(body.results)

      if (body.results.length === 0) {
        setError(
          'No matching places were found inside the Dhaka operating area.',
        )
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to search for this place.',
      )
    } finally {
      setSearching(false)
    }
  }

  function choose(place: PlaceResult) {
    onSelect(toSelectedLocation(place))
    setQuery('')
    setResults([])
    setError(null)
  }

  return (
    <section className="rf-location-card">
      <div className="rf-location-heading">
        <span
          className={`rf-location-icon ${
            isOrigin ? 'rf-origin' : 'rf-destination'
          }`}
        >
          {isOrigin ? <Crosshair size={16} /> : <MapPin size={16} />}
        </span>

        <div>
          <strong>
            {isOrigin ? 'PICKUP LOCATION' : 'DELIVERY LOCATION'}
          </strong>
          <span>
            {isOrigin
              ? 'Where should the journey start?'
              : 'Where should the journey end?'}
          </span>
        </div>
      </div>

      {selected ? (
        <div className="rf-selected-place">
          <div className="rf-selected-copy">
            <strong>{selected.label}</strong>
            <span>{selected.displayName}</span>

            <small
              className={
                selected.isRoutable === false
                  ? 'rf-unsupported'
                  : 'rf-supported'
              }
            >
              {selected.isRoutable === true
                ? 'Within current road-network snapping limit'
                : selected.isRoutable === false
                  ? 'Too far from the current road network'
                  : 'Map location — operating-area validation pending'}
            </small>
          </div>

          <button
            type="button"
            className="rf-icon-button"
            aria-label={`Clear ${slot}`}
            onClick={onClear}
          >
            <X size={16} />
          </button>
        </div>
      ) : (
        <form className="rf-search-form" onSubmit={search}>
          <label
            className="rf-sr-only"
            htmlFor={`${slot}-search`}
          >
            Search {slot === 'origin' ? 'pickup' : 'delivery'} location
          </label>

          <input
            id={`${slot}-search`}
            type="search"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value)
              setError(null)
            }}
            placeholder="Search a place or street address"
            maxLength={200}
            autoComplete="off"
          />

          <button
            type="submit"
            disabled={searching || query.trim().length < 3}
          >
            {searching ? (
              <span className="rf-spinner" />
            ) : (
              <Search size={16} />
            )}

            <span>{searching ? 'Searching' : 'Search'}</span>
          </button>
        </form>
      )}

      {error && (
        <p className="rf-search-message" role="status">
          {error}
        </p>
      )}

      {results.length > 0 && (
        <div className="rf-search-results" role="list">
          {results.map((place) => (
            <button
              type="button"
              role="listitem"
              key={place.id}
              className="rf-search-result"
              onClick={() => choose(place)}
            >
              <span className="rf-result-pin">
                <MapPin size={15} />
              </span>

              <span className="rf-result-copy">
                <strong>{place.name}</strong>
                <small>{place.display_name}</small>

                <em
                  className={
                    place.is_routable
                      ? 'rf-supported'
                      : 'rf-unsupported'
                  }
                >
                  {place.is_routable
                    ? `Road access · ${formatNumber(
                        place.nearest_road_distance_m,
                        0,
                      )} m from nearest road node`
                    : 'Outside the current road-snapping limit'}
                </em>
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  )
}

function App() {
  const [origin, setOrigin] = useState<SelectedLocation | null>(null)
  const [destination, setDestination] =
    useState<SelectedLocation | null>(null)

  const [activeMapSlot, setActiveMapSlot] =
    useState<LocationSlot | null>(null)

  const [algorithm, setAlgorithm] = useState<Algorithm>('both')

  const [displayAlgorithm, setDisplayAlgorithm] =
    useState<'Dijkstra' | 'A*'>('Dijkstra')

  const [result, setResult] = useState<RoutingResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function selectLocation(
    slot: LocationSlot,
    location: SelectedLocation,
  ) {
    if (slot === 'origin') {
      setOrigin(location)
    } else {
      setDestination(location)
    }

    setResult(null)
    setError(null)
    setActiveMapSlot(null)
  }

  function selectMapPoint(latitude: number, longitude: number) {
    if (!activeMapSlot) {
      return
    }

    const location: SelectedLocation = {
      label: 'Selected map location',
      displayName: `${latitude.toFixed(6)}, ${longitude.toFixed(6)}`,
      coordinate: {
        latitude,
        longitude,
      },
      isRoutable: null,
      source: 'map',
    }

    selectLocation(activeMapSlot, location)
  }

  function swapLocations() {
    setOrigin(destination)
    setDestination(origin)
    setResult(null)
    setError(null)
  }

  function clearLocations() {
    setOrigin(null)
    setDestination(null)
    setResult(null)
    setError(null)
    setActiveMapSlot(null)
  }

  async function calculateRoute() {
    if (!origin || !destination) {
      setError(
        'Choose both a pickup and a delivery location first.',
      )
      return
    }

    if (
      origin.isRoutable === false ||
      destination.isRoutable === false
    ) {
      setError(
        'One or both locations are outside the road-network snapping limit.',
      )
      return
    }

    setLoading(true)
    setError(null)
    setResult(null)

    try {
      const response = await fetch(
        `${API_BASE}/routing/shortest-path`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            origin: origin.coordinate,
            destination: destination.coordinate,
            algorithm,
          }),
        },
      )

      if (!response.ok) {
        throw new Error(await readApiError(response))
      }

      const body = (await response.json()) as RoutingResponse

      if (!body.algorithm_results?.length) {
        throw new Error(
          'The routing service returned no algorithm results.',
        )
      }

      setResult(body)

      setDisplayAlgorithm(
        body.algorithm_results.some(
          (item) => item.algorithm === 'Dijkstra',
        )
          ? 'Dijkstra'
          : 'A*',
      )
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to connect to the RouteForge routing service.',
      )
    } finally {
      setLoading(false)
    }
  }

  const dijkstra = result?.algorithm_results.find(
    (item) => item.algorithm === 'Dijkstra',
  )

  const astar = result?.algorithm_results.find(
    (item) => item.algorithm === 'A*',
  )

  const selectedResult =
    result?.algorithm_results.find(
      (item) => item.algorithm === displayAlgorithm,
    ) ?? result?.algorithm_results[0]

  const exploredReduction =
    dijkstra && astar && dijkstra.explored_nodes > 0
      ? ((dijkstra.explored_nodes - astar.explored_nodes) /
          dijkstra.explored_nodes) *
        100
      : null

  const mapPositions = useMemo<LatLngExpression[]>(() => {
    if (selectedResult) {
      return selectedResult.geometry.coordinates.map(
        ([longitude, latitude]) =>
          [latitude, longitude] as LatLngExpression,
      )
    }

    const positions: LatLngExpression[] = []

    if (origin) {
      positions.push([
        origin.coordinate.latitude,
        origin.coordinate.longitude,
      ])
    }

    if (destination) {
      positions.push([
        destination.coordinate.latitude,
        destination.coordinate.longitude,
      ])
    }

    return positions
  }, [selectedResult, origin, destination])

  const routePositions: LatLngExpression[] =
    selectedResult?.geometry.coordinates.map(
      ([longitude, latitude]) =>
        [latitude, longitude] as LatLngExpression,
    ) ?? []

  return (
    <main className="rf-app">
      <header className="rf-topbar">
        <div className="rf-brand">
          <div className="rf-brand-mark">
            <Route size={23} strokeWidth={2.4} />
          </div>

          <div>
            <div className="rf-brand-name">
              ROUTE<span>FORGE</span>
            </div>
            <div className="rf-brand-subtitle">
              INTELLIGENT LOGISTICS
            </div>
          </div>
        </div>

        <div className="rf-topbar-center">
          <span className="rf-status-dot" />
          ROUTING ENGINE
          <span className="rf-status-label">LOCAL API</span>
        </div>

        <div className="rf-topbar-right">
          <div className="rf-environment">
            <span>OPERATING AREA</span>
            <strong>DHAKA · BANGLADESH</strong>
          </div>

          <div className="rf-avatar">RF</div>
        </div>
      </header>

      <div className="rf-workspace">
        <aside className="rf-sidebar">
          <div className="rf-sidebar-heading">
            ROUTE PLANNER
          </div>

          <p className="rf-sidebar-intro">
            Search real places or select locations directly on the
            Dhaka map.
          </p>

          {/* Location searches are independent forms.
              They are deliberately NOT nested inside another form. */}
          <div className="rf-route-form">
            <LocationSearchField
              slot="origin"
              selected={origin}
              onSelect={(location) =>
                selectLocation('origin', location)
              }
              onClear={() => {
                setOrigin(null)
                setResult(null)
                setError(null)
              }}
            />

            <div className="rf-swap-row">
              <span />

              <button
                type="button"
                className="rf-swap-button"
                onClick={swapLocations}
                disabled={!origin && !destination}
              >
                <ArrowDownUp size={15} />
                Swap locations
              </button>

              <span />
            </div>

            <LocationSearchField
              slot="destination"
              selected={destination}
              onSelect={(location) =>
                selectLocation('destination', location)
              }
              onClear={() => {
                setDestination(null)
                setResult(null)
                setError(null)
              }}
            />

            <div className="rf-map-pick">
              <div className="rf-section-label">
                OR SELECT ON THE MAP
              </div>

              <div className="rf-map-pick-actions">
                <button
                  type="button"
                  className={
                    activeMapSlot === 'origin' ? 'active' : ''
                  }
                  onClick={() =>
                    setActiveMapSlot(
                      activeMapSlot === 'origin'
                        ? null
                        : 'origin',
                    )
                  }
                >
                  <Crosshair size={15} />
                  Pickup
                </button>

                <button
                  type="button"
                  className={
                    activeMapSlot === 'destination'
                      ? 'active'
                      : ''
                  }
                  onClick={() =>
                    setActiveMapSlot(
                      activeMapSlot === 'destination'
                        ? null
                        : 'destination',
                    )
                  }
                >
                  <MapPin size={15} />
                  Delivery
                </button>
              </div>

              {activeMapSlot && (
                <p className="rf-map-instruction">
                  Click the map to set the{' '}
                  {activeMapSlot === 'origin'
                    ? 'pickup'
                    : 'delivery'}{' '}
                  location. The backend will validate the operating
                  boundary.
                </p>
              )}
            </div>

            <div className="rf-divider" />

            <div className="rf-section-label">
              ROUTE ALGORITHM
            </div>

            <div className="rf-algorithms">
              {(
                [
                  ['both', 'Compare both'],
                  ['dijkstra', 'Dijkstra'],
                  ['astar', 'A* Search'],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  className={
                    algorithm === value ? 'selected' : ''
                  }
                  onClick={() => setAlgorithm(value)}
                >
                  <span className="rf-radio">
                    {algorithm === value && <span />}
                  </span>
                  {label}
                </button>
              ))}
            </div>

            <button
              type="button"
              className="rf-calculate"
              onClick={() => void calculateRoute()}
              disabled={
                loading ||
                !origin ||
                !destination ||
                origin.isRoutable === false ||
                destination.isRoutable === false
              }
            >
              {loading ? (
                <>
                  <span className="rf-spinner" />
                  CALCULATING ROUTE
                </>
              ) : (
                <>
                  <Zap size={17} />
                  FIND ROUTE
                </>
              )}
            </button>

            <button
              type="button"
              className="rf-clear-button"
              onClick={clearLocations}
              disabled={!origin && !destination && !result}
            >
              Clear planner
            </button>
          </div>

          <div className="rf-coverage-card">
            <div>
              <ShieldCheck size={17} />
              <strong>OPERATING AREA</strong>
            </div>

            <p>Dhaka North + South City Corporation</p>

            <small>
              Road routing uses the locally downloaded OpenStreetMap
              road network. Map selections are validated by the
              routing API.
            </small>
          </div>
        </aside>

        <section className="rf-main">
          <div className="rf-page-heading">
            <div>
              <div className="rf-eyebrow">
                <span />
                INTELLIGENT ROUTING SYSTEM
              </div>

              <h1>Route optimizer</h1>

              <p>
                Calculate and compare road routes inside the Dhaka
                operating area.
              </p>
            </div>

            <div className="rf-network-status">
              <span className="rf-status-dot" />
              DHAKA ROAD NETWORK
            </div>
          </div>

          {error && (
            <div className="rf-error-banner" role="alert">
              <ShieldCheck size={18} />
              <span>{error}</span>
            </div>
          )}

          <div className="rf-map-instruction-bar">
            <Navigation size={16} />

            {activeMapSlot
              ? `Map selection active: click to set ${
                  activeMapSlot === 'origin'
                    ? 'pickup'
                    : 'delivery'
                }.`
              : 'Search for a Dhaka address or select a pickup/delivery point on the map.'}
          </div>

          <div className="rf-content-grid">
            <section className="rf-panel rf-map-panel">
              <div className="rf-panel-header">
                <div>
                  <div className="rf-panel-title">
                    <MapPin size={17} />
                    DHAKA ROAD NETWORK
                  </div>

                  <div className="rf-panel-subtitle">
                    Dhaka North and South City Corporation ·
                    OpenStreetMap
                  </div>
                </div>

                <div className="rf-map-tag">
                  <span className="rf-status-dot" />
                  {result
                    ? 'ROUTE COMPUTED'
                    : activeMapSlot
                      ? 'SELECT LOCATION'
                      : 'READY'}
                </div>
              </div>

              <div
                className={`rf-map-container ${
                  activeMapSlot ? 'rf-map-selecting' : ''
                }`}
              >
                <MapContainer
                  center={DHAKA_CENTER}
                  zoom={12}
                  scrollWheelZoom
                  className="rf-map"
                >
                  <TileLayer
                    attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                  />

                  <MapClickPicker
                    enabled={activeMapSlot !== null}
                    onPick={selectMapPoint}
                  />

                  {mapPositions.length > 0 && (
                    <MapViewport positions={mapPositions} />
                  )}

                  {selectedResult &&
                    routePositions.length > 1 && (
                      <Polyline
                        positions={routePositions}
                        pathOptions={{
                          color: '#46b9ff',
                          weight: 6,
                          opacity: 0.9,
                        }}
                      />
                    )}

                  {origin && (
                    <CircleMarker
                      center={[
                        origin.coordinate.latitude,
                        origin.coordinate.longitude,
                      ]}
                      radius={8}
                      pathOptions={{
                        color: '#ffffff',
                        weight: 2,
                        fillColor: '#20c997',
                        fillOpacity: 1,
                      }}
                    >
                      <Popup>
                        <strong>Pickup</strong>
                        <br />
                        {origin.label}
                      </Popup>
                    </CircleMarker>
                  )}

                  {destination && (
                    <CircleMarker
                      center={[
                        destination.coordinate.latitude,
                        destination.coordinate.longitude,
                      ]}
                      radius={8}
                      pathOptions={{
                        color: '#ffffff',
                        weight: 2,
                        fillColor: '#f47b65',
                        fillOpacity: 1,
                      }}
                    >
                      <Popup>
                        <strong>Delivery</strong>
                        <br />
                        {destination.label}
                      </Popup>
                    </CircleMarker>
                  )}
                </MapContainer>

                {!origin && !destination && (
                  <div className="rf-map-empty">
                    <div className="rf-placeholder-icon">
                      <Route size={25} />
                    </div>

                    <strong>
                      Choose your pickup and delivery
                    </strong>

                    <span>
                      Search for places or select points directly on
                      the map.
                    </span>
                  </div>
                )}
              </div>

              <div className="rf-map-legend">
                <div>
                  <span className="rf-legend-dot rf-origin-dot" />
                  Pickup
                </div>

                <div>
                  <span className="rf-legend-dot rf-destination-dot" />
                  Delivery
                </div>

                <div>
                  <span className="rf-legend-line" />
                  Computed road path
                </div>

                <span className="rf-legend-source">
                  OSM map tiles
                </span>
              </div>
            </section>

            <section className="rf-panel rf-comparison-panel">
              <div className="rf-panel-header">
                <div>
                  <div className="rf-panel-title">
                    <Activity size={17} />
                    ALGORITHM BENCHMARK
                  </div>

                  <div className="rf-panel-subtitle">
                    Measurements returned by the routing API
                  </div>
                </div>

                <span className="rf-benchmark-tag">
                  LATEST RUN
                </span>
              </div>

              {!result ? (
                <div className="rf-empty-comparison">
                  <div className="rf-placeholder-icon">
                    <GitBranch size={23} />
                  </div>

                  <strong>Awaiting route calculation</strong>

                  <span>
                    Choose two supported locations to see algorithm
                    results.
                  </span>
                </div>
              ) : (
                <div className="rf-comparison-content">
                  {result.algorithm_results.map((item) => (
                    <button
                      type="button"
                      className={`rf-algorithm-result ${
                        displayAlgorithm === item.algorithm
                          ? 'active'
                          : ''
                      }`}
                      key={item.algorithm}
                      onClick={() =>
                        setDisplayAlgorithm(item.algorithm)
                      }
                    >
                      <span className="rf-result-heading">
                        <strong>{item.algorithm}</strong>
                        <span>
                          {formatNumber(item.distance_km, 3)} km
                        </span>
                      </span>

                      <span className="rf-result-stat">
                        <span>
                          <Clock3 size={14} />
                          Execution
                        </span>
                        <strong>
                          {formatNumber(
                            item.execution_time_ms,
                            3,
                          )}{' '}
                          ms
                        </strong>
                      </span>

                      <span className="rf-result-stat">
                        <span>
                          <Search size={14} />
                          Explored nodes
                        </span>
                        <strong>
                          {formatNumber(item.explored_nodes, 0)}
                        </strong>
                      </span>

                      <span className="rf-result-stat">
                        <span>
                          <GitBranch size={14} />
                          Path nodes
                        </span>
                        <strong>
                          {formatNumber(item.path_node_count, 0)}
                        </strong>
                      </span>

                      <span className="rf-show-route">
                        {displayAlgorithm === item.algorithm
                          ? 'DISPLAYING ON MAP'
                          : 'SHOW THIS ROUTE'}
                      </span>
                    </button>
                  ))}

                  {exploredReduction !== null && (
                    <div className="rf-insight-card">
                      <Sparkles size={17} />

                      <div>
                        <strong>
                          {formatNumber(exploredReduction, 1)}%
                          fewer explored nodes
                        </strong>

                        <span>
                          A* compared with Dijkstra for this request.
                          This is an observed result, not a guaranteed
                          performance improvement.
                        </span>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </section>
          </div>

          <section className="rf-panel rf-details-panel">
            <div className="rf-panel-header">
              <div>
                <div className="rf-panel-title">
                  <Target size={17} />
                  ROUTING DETAILS
                </div>

                <div className="rf-panel-subtitle">
                  Road snapping and network metadata
                </div>
              </div>

              {result && (
                <span className="rf-success-label">
                  <span className="rf-status-dot" />
                  REQUEST SUCCESSFUL
                </span>
              )}
            </div>

            {result ? (
              <div className="rf-details-grid">
                <div className="rf-detail-item">
                  <span>PICKUP ROAD SNAP</span>

                  <strong>
                    {formatNumber(
                      result.origin.snapping_distance_m,
                      1,
                    )}{' '}
                    m
                  </strong>

                  <small>
                    Road node {result.origin.node_id}
                  </small>
                </div>

                <div className="rf-detail-item">
                  <span>DELIVERY ROAD SNAP</span>

                  <strong>
                    {formatNumber(
                      result.destination.snapping_distance_m,
                      1,
                    )}{' '}
                    m
                  </strong>

                  <small>
                    Road node {result.destination.node_id}
                  </small>
                </div>

                <div className="rf-detail-item">
                  <span>ROAD NETWORK</span>

                  <strong>
                    {formatNumber(result.network.nodes, 0)} nodes
                  </strong>

                  <small>
                    {formatNumber(
                      result.network.directed_edges,
                      0,
                    )}{' '}
                    directed edges
                  </small>
                </div>

                <div className="rf-detail-item">
                  <span>DATA SOURCE</span>

                  <strong>{result.network.source}</strong>

                  <small>{result.network.crs}</small>
                </div>
              </div>
            ) : (
              <div className="rf-details-empty">
                Route and road-snapping details will appear after a
                successful calculation.
              </div>
            )}
          </section>

          <footer className="rf-footer">
            <span>
              ROUTEFORGE <span>/</span> ROUTING ENGINE
            </span>

            <a
              href="https://www.openstreetmap.org/copyright"
              target="_blank"
              rel="noreferrer"
            >
              © OpenStreetMap contributors
            </a>

            <span>LOCAL DEVELOPMENT BUILD</span>
          </footer>
        </section>
      </div>
    </main>
  )
}

export default App
