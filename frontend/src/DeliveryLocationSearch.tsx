import { useState } from 'react'
import {
  CheckCircle2,
  RefreshCw,
  Search,
} from 'lucide-react'
import { apiGet } from './api'

export interface PlaceResult {
  id: string
  name: string
  display_name: string
  latitude: number
  longitude: number
  is_routable: boolean
}

interface LocationSearchResponse {
  results: PlaceResult[]
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function formatNumber(value: unknown, digits = 1): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '-'
  }

  return new Intl.NumberFormat('en-US', {
    maximumFractionDigits: digits,
  }).format(value)
}

export default function DeliveryLocationSearch({
  label,
  query,
  selected,
  onQueryChange,
  onSelect,
}: {
  label: string
  query: string
  selected: PlaceResult | null
  onQueryChange: (value: string) => void
  onSelect: (place: PlaceResult) => void
}) {
  const [results, setResults] = useState<PlaceResult[]>([])
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)

  const search = async () => {
    const trimmed = query.trim()

    if (trimmed.length < 3) {
      setSearchError('Enter at least 3 characters.')
      setResults([])
      return
    }

    setSearching(true)
    setSearchError(null)
    setResults([])

    try {
      const params = new URLSearchParams({ q: trimmed })
      const response = await apiGet<LocationSearchResponse>(
        `/locations/search?${params.toString()}`,
      )

      setResults(response.results ?? [])

      if (!response.results?.length) {
        setSearchError('No matching Dhaka locations were found.')
      }
    } catch (error) {
      setSearchError(`Location search failed: ${message(error)}`)
    } finally {
      setSearching(false)
    }
  }

  return (
    <div className="dm-location">
      <label className="dm-label">{label}</label>

      <div className="dm-search-row">
        <input
          className="dm-input"
          value={query}
          maxLength={200}
          placeholder="Search a Dhaka location..."
          onChange={(event) => {
            onQueryChange(event.target.value)
            setResults([])
            setSearchError(null)
          }}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              void search()
            }
          }}
        />

        <button
          type="button"
          className="dm-button dm-secondary"
          onClick={() => void search()}
          disabled={searching || query.trim().length < 3}
        >
          {searching ? (
            <RefreshCw size={14} className="dm-spin" />
          ) : (
            <Search size={14} />
          )}
          Search
        </button>
      </div>

      {searchError && <p className="dm-field-error">{searchError}</p>}

      {results.length > 0 && (
        <div className="dm-location-results">
          {results.map((place) => (
            <button
              type="button"
              key={place.id}
              className="dm-location-result"
              onClick={() => {
                onSelect(place)
                setResults([])
                setSearchError(null)
              }}
            >
              <strong>{place.name}</strong>
              <span>{place.display_name}</span>
              <small className={place.is_routable ? 'dm-good' : 'dm-bad'}>
                {place.is_routable
                  ? 'Routable location'
                  : 'Outside routable road coverage'}
              </small>
            </button>
          ))}
        </div>
      )}

      {selected && (
        <div className="dm-selected-location">
          <CheckCircle2 size={15} />
          <span>
            <strong>{selected.name}</strong>
            {' - '}
            {formatNumber(selected.latitude, 5)},{' '}
            {formatNumber(selected.longitude, 5)}
          </span>
        </div>
      )}
    </div>
  )
}