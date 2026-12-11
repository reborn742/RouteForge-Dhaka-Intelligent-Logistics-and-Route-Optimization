import { lazy, Suspense, useMemo, useState } from 'react'
import {
  AlertCircle,
  CheckCircle2,
  Clock3,
  Edit3,
  Package,
  Plus,
  RefreshCw,
  X,
} from 'lucide-react'
import { apiPatch, apiPost } from './api'
import type { PlaceResult } from './DeliveryLocationSearch'

const DeliveryLocationSearch = lazy(() => import('./DeliveryLocationSearch'))

interface Delivery {
  id: number
  reference_code: string
  pickup_address: string
  delivery_address: string
  pickup_latitude: number
  pickup_longitude: number
  delivery_latitude: number
  delivery_longitude: number
  weight_kg: number
  priority: number
  status: 'pending' | 'in_transit' | 'delivered' | 'cancelled'
  delivery_window_start?: string | null
  delivery_window_end?: string | null
}

interface Props {
  deliveries: Record<string, unknown>[]
  canManage: boolean
  onRefresh: () => Promise<void>
}

type FormMode = 'create' | 'edit'

interface DeliveryForm {
  reference_code: string
  pickup_address: string
  pickup_latitude: number | null
  pickup_longitude: number | null
  delivery_address: string
  delivery_latitude: number | null
  delivery_longitude: number | null
  weight_kg: string
  priority: string
  delivery_window_start: string
  delivery_window_end: string
}

const emptyForm: DeliveryForm = {
  reference_code: '',
  pickup_address: '',
  pickup_latitude: null,
  pickup_longitude: null,
  delivery_address: '',
  delivery_latitude: null,
  delivery_longitude: null,
  weight_kg: '',
  priority: '3',
  delivery_window_start: '',
  delivery_window_end: '',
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

function titleCase(value: string): string {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (letter) =>
    letter.toUpperCase(),
  )
}

function toLocalDateTime(value?: string | null): string {
  if (!value) return ''

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''

  const pad = (part: number) => String(part).padStart(2, '0')

  return [
    date.getFullYear(),
    '-',
    pad(date.getMonth() + 1),
    '-',
    pad(date.getDate()),
    'T',
    pad(date.getHours()),
    ':',
    pad(date.getMinutes()),
  ].join('')
}

function toUtcIso(value: string): string | null {
  if (!value.trim()) return null

  const date = new Date(value)

  if (Number.isNaN(date.getTime())) {
    throw new Error('A delivery window contains an invalid date or time.')
  }

  return date.toISOString()
}

export default function DeliveryManagement({
  deliveries,
  canManage,
  onRefresh,
}: Props) {
  const [mode, setMode] = useState<FormMode>('create')
  const [formOpen, setFormOpen] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [form, setForm] = useState<DeliveryForm>(emptyForm)

  const [pickupQuery, setPickupQuery] = useState('')
  const [pickupSelected, setPickupSelected] = useState<PlaceResult | null>(null)
  const [destinationQuery, setDestinationQuery] = useState('')
  const [destinationSelected, setDestinationSelected] =
    useState<PlaceResult | null>(null)

  const [saving, setSaving] = useState(false)
  const [statusBusy, setStatusBusy] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [searchText, setSearchText] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [priorityFilter, setPriorityFilter] = useState('all')

  const records = useMemo(
    () => deliveries as unknown as Delivery[],
    [deliveries],
  )

  const filtered = useMemo(() => {
    const query = searchText.trim().toLowerCase()

    return records.filter((delivery) => {
      const matchesText =
        !query ||
        String(delivery.reference_code ?? '').toLowerCase().includes(query) ||
        String(delivery.pickup_address ?? '').toLowerCase().includes(query) ||
        String(delivery.delivery_address ?? '').toLowerCase().includes(query) ||
        String(delivery.id).includes(query)

      const matchesStatus =
        statusFilter === 'all' || delivery.status === statusFilter

      const matchesPriority =
        priorityFilter === 'all' ||
        String(delivery.priority) === priorityFilter

      return matchesText && matchesStatus && matchesPriority
    })
  }, [records, searchText, statusFilter, priorityFilter])

  const updateForm = <K extends keyof DeliveryForm>(
    key: K,
    value: DeliveryForm[K],
  ) => {
    setForm((current) => ({ ...current, [key]: value }))
  }

  const resetForm = () => {
    setForm(emptyForm)
    setPickupQuery('')
    setPickupSelected(null)
    setDestinationQuery('')
    setDestinationSelected(null)
    setEditingId(null)
    setMode('create')
    setFormOpen(false)
    setError(null)
  }

  const openCreate = () => {
    resetForm()
    setMode('create')
    setFormOpen(true)
    setNotice(null)
  }

  const openEdit = (delivery: Delivery) => {
    setMode('edit')
    setEditingId(delivery.id)

    setForm({
      reference_code: delivery.reference_code,
      pickup_address: delivery.pickup_address,
      pickup_latitude: delivery.pickup_latitude,
      pickup_longitude: delivery.pickup_longitude,
      delivery_address: delivery.delivery_address,
      delivery_latitude: delivery.delivery_latitude,
      delivery_longitude: delivery.delivery_longitude,
      weight_kg: String(delivery.weight_kg),
      priority: String(delivery.priority),
      delivery_window_start: toLocalDateTime(
        delivery.delivery_window_start,
      ),
      delivery_window_end: toLocalDateTime(delivery.delivery_window_end),
    })

    setPickupQuery(delivery.pickup_address)
    setDestinationQuery(delivery.delivery_address)
    setPickupSelected(null)
    setDestinationSelected(null)
    setFormOpen(true)
    setError(null)
    setNotice(null)
  }

  const saveDelivery = async () => {
    if (!canManage || saving) return

    setError(null)
    setNotice(null)

    const reference = form.reference_code.trim()
    const weight = Number(form.weight_kg)
    const priority = Number(form.priority)

    if (!reference) {
      setError('Enter a delivery reference.')
      return
    }

    if (reference.length > 40) {
      setError('Reference code cannot exceed 40 characters.')
      return
    }

    if (!Number.isFinite(weight) || weight <= 0) {
      setError('Weight must be a number greater than zero.')
      return
    }

    if (!Number.isInteger(priority) || priority < 1 || priority > 5) {
      setError('Priority must be an integer from 1 to 5.')
      return
    }

    const pickupAddress =
      pickupSelected?.display_name ?? form.pickup_address.trim()
    const deliveryAddress =
      destinationSelected?.display_name ?? form.delivery_address.trim()

    const pickupLatitude =
      pickupSelected?.latitude ?? form.pickup_latitude
    const pickupLongitude =
      pickupSelected?.longitude ?? form.pickup_longitude
    const deliveryLatitude =
      destinationSelected?.latitude ?? form.delivery_latitude
    const deliveryLongitude =
      destinationSelected?.longitude ?? form.delivery_longitude

    if (
      !pickupAddress ||
      pickupLatitude === null ||
      pickupLongitude === null
    ) {
      setError('Search for and select a pickup location.')
      return
    }

    if (
      !deliveryAddress ||
      deliveryLatitude === null ||
      deliveryLongitude === null
    ) {
      setError('Search for and select a destination location.')
      return
    }

    if (pickupAddress.length > 500 || deliveryAddress.length > 500) {
      setError('Location addresses cannot exceed 500 characters.')
      return
    }

    const coordinates = [
      pickupLatitude,
      pickupLongitude,
      deliveryLatitude,
      deliveryLongitude,
    ]

    if (!coordinates.every(Number.isFinite)) {
      setError('The selected locations contain invalid coordinates.')
      return
    }

    if (
      pickupLatitude < -90 ||
      pickupLatitude > 90 ||
      deliveryLatitude < -90 ||
      deliveryLatitude > 90 ||
      pickupLongitude < -180 ||
      pickupLongitude > 180 ||
      deliveryLongitude < -180 ||
      deliveryLongitude > 180
    ) {
      setError('The selected locations contain out-of-range coordinates.')
      return
    }

    if (
      (pickupSelected && !pickupSelected.is_routable) ||
      (destinationSelected && !destinationSelected.is_routable)
    ) {
      setError('Choose locations within routable Dhaka road coverage.')
      return
    }

    let windowStart: string | null
    let windowEnd: string | null

    try {
      windowStart = toUtcIso(form.delivery_window_start)
      windowEnd = toUtcIso(form.delivery_window_end)
    } catch (dateError) {
      setError(message(dateError))
      return
    }

    if (
      windowStart &&
      windowEnd &&
      new Date(windowEnd).getTime() < new Date(windowStart).getTime()
    ) {
      setError('Delivery window end cannot be earlier than its start.')
      return
    }

    const commonBody = {
      pickup_address: pickupAddress,
      pickup_latitude: pickupLatitude,
      pickup_longitude: pickupLongitude,
      delivery_address: deliveryAddress,
      delivery_latitude: deliveryLatitude,
      delivery_longitude: deliveryLongitude,
      weight_kg: weight,
      priority,
    }

    setSaving(true)

    try {
      if (mode === 'create') {
        const createBody: Record<string, unknown> = {
          reference_code: reference,
          ...commonBody,
        }

        if (windowStart) {
          createBody.delivery_window_start = windowStart
        }

        if (windowEnd) {
          createBody.delivery_window_end = windowEnd
        }

        await apiPost('/deliveries', createBody)
        setNotice('Delivery created successfully.')
      } else {
        if (editingId === null) {
          throw new Error('No delivery is selected for editing.')
        }

        const updateBody: Record<string, unknown> = {
          ...commonBody,
        }

        // The backend rejects explicit null values on updates.
        // Blank fields are omitted, so existing window values remain unchanged.
        if (windowStart) {
          updateBody.delivery_window_start = windowStart
        }

        if (windowEnd) {
          updateBody.delivery_window_end = windowEnd
        }

        await apiPatch(`/deliveries/${editingId}`, updateBody)
        setNotice(`Delivery #${editingId} updated successfully.`)
      }

      resetForm()
      await onRefresh()
    } catch (saveError) {
      setError(
        `Unable to ${mode === 'create' ? 'create' : 'update'} delivery: ${message(saveError)}`,
      )
    } finally {
      setSaving(false)
    }
  }

  const changeStatus = async (
    delivery: Delivery,
    nextStatus: 'in_transit' | 'delivered' | 'cancelled',
  ) => {
    if (!canManage || statusBusy !== null) return

    const actionLabel =
      nextStatus === 'in_transit'
        ? 'mark this delivery in transit'
        : nextStatus === 'delivered'
          ? 'mark this delivery delivered'
          : 'cancel this delivery'

    if (!window.confirm(`Are you sure you want to ${actionLabel}?`)) {
      return
    }

    setStatusBusy(delivery.id)
    setError(null)
    setNotice(null)

    try {
      await apiPatch(`/deliveries/${delivery.id}/status`, {
        status: nextStatus,
      })

      setNotice(
        `Delivery #${delivery.id} status changed to ${titleCase(nextStatus)}.`,
      )

      await onRefresh()
    } catch (statusError) {
      setError(
        `Unable to change delivery #${delivery.id}: ${message(statusError)}. If it is assigned to an active dispatch, its status must be updated through stop execution.`,
      )
    } finally {
      setStatusBusy(null)
    }
  }

  return (
    <section className="dm-root">
      <style>{`
        .dm-root { display:grid; gap:16px; color:#e6eef8; }
        .dm-toolbar { display:flex; flex-wrap:wrap; align-items:center; gap:10px; }
        .dm-toolbar > input { flex:1; min-width:190px; }
        .dm-input, .dm-select {
          width:100%; min-height:40px; box-sizing:border-box; padding:9px 11px;
          color:#e6eef8; background:#0b1420; border:1px solid #34445a;
          border-radius:7px; outline:none;
        }
        .dm-input:focus, .dm-select:focus { border-color:#58baff; }
        .dm-label { display:block; margin-bottom:7px; color:#aab9cb; font-size:11px;
          font-weight:700; letter-spacing:.05em; text-transform:uppercase; }
        .dm-button { display:inline-flex; align-items:center; justify-content:center;
          gap:7px; min-height:36px; padding:7px 11px; color:#eaf4ff;
          background:#17659b; border:1px solid #287fb8; border-radius:7px;
          font-size:12px; font-weight:700; cursor:pointer; }
        .dm-secondary { background:#172538; border-color:#3b506b; }
        .dm-danger { background:#321b20; border-color:#714047; color:#ffb0a8; }
        .dm-button:disabled { opacity:.45; cursor:not-allowed; }
        .dm-form { display:grid; gap:16px; padding:16px; background:#0d1724;
          border:1px solid #34445a; border-radius:9px; }
        .dm-form-heading { display:flex; justify-content:space-between; gap:10px; align-items:center; }
        .dm-form-heading h3 { margin:0; font-size:16px; }
        .dm-form-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; }
        .dm-field { min-width:0; }
        .dm-location { display:grid; gap:8px; }
        .dm-search-row { display:flex; gap:8px; }
        .dm-search-row .dm-input { min-width:0; flex:1; }
        .dm-location-results { display:grid; gap:7px; margin-top:5px; }
        .dm-location-result { display:grid; gap:4px; padding:10px 12px; text-align:left;
          color:#dce7f4; background:#0b1420; border:1px solid #29394d;
          border-radius:7px; cursor:pointer; }
        .dm-location-result:hover { border-color:#58baff; background:#122338; }
        .dm-location-result span, .dm-location-result small { color:#8292a8; font-size:11px; }
        .dm-good { color:#45d6a5 !important; } .dm-bad { color:#f0a45e !important; }
        .dm-selected-location { display:flex; gap:8px; align-items:center; padding:9px;
          color:#45d6a5; background:#10251f; border:1px solid #245342;
          border-radius:7px; font-size:12px; }
        .dm-field-error { margin:0; color:#ffaaa3; font-size:12px; }
        .dm-notice, .dm-error { display:flex; gap:9px; align-items:flex-start;
          padding:11px 13px; border-radius:7px; font-size:13px; }
        .dm-notice { color:#7ce0b9; background:#10251f; border:1px solid #245342; }
        .dm-error { color:#ffb0a8; background:#321b20; border:1px solid #714047; }
        .dm-table-wrap { overflow-x:auto; }
        .dm-table { width:100%; border-collapse:collapse; min-width:850px; }
        .dm-table th { padding:11px 10px; color:#8292a8; text-align:left;
          font-size:10px; letter-spacing:.06em; border-bottom:1px solid #29394d; }
        .dm-table td { padding:12px 10px; color:#dce7f4; font-size:12px;
          border-bottom:1px solid #202e40; vertical-align:middle; }
        .dm-table tr:last-child td { border-bottom:0; }
        .dm-address { max-width:220px; white-space:normal; line-height:1.45; }
        .dm-status { display:inline-flex; padding:4px 8px; border-radius:20px;
          color:#c8d8e9; background:#263449; font-size:10px; font-weight:700; }
        .dm-status.pending { color:#f5c27b; background:#392c1b; }
        .dm-status.in_transit { color:#8bc8ff; background:#172f48; }
        .dm-status.delivered { color:#75dfb5; background:#15352c; }
        .dm-status.cancelled { color:#ffaaa3; background:#3a2024; }
        .dm-actions { display:flex; flex-wrap:wrap; gap:6px; }
        .dm-actions .dm-button { min-height:29px; padding:5px 8px; font-size:10px; }
        .dm-empty { padding:28px 12px; color:#8292a8; text-align:center; }
        .dm-count { color:#8292a8; font-size:12px; margin-left:auto; }
        .dm-spin { animation:dm-spin 1s linear infinite; }
        @keyframes dm-spin { to { transform:rotate(360deg); } }
        @media(max-width:760px) {
          .dm-form-grid { grid-template-columns:1fr; }
          .dm-toolbar { align-items:stretch; }
          .dm-count { width:100%; margin-left:0; }
        }
      `}</style>

      {error && (
        <div className="dm-error" role="alert">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div className="dm-notice" role="status">
          <CheckCircle2 size={16} />
          <span>{notice}</span>
        </div>
      )}

      {formOpen && (
        <div className="dm-form">
          <div className="dm-form-heading">
            <h3>
              {mode === 'create'
                ? 'Create delivery'
                : `Edit delivery #${editingId}`}
            </h3>

            <button
              type="button"
              className="dm-button dm-secondary"
              onClick={resetForm}
              disabled={saving}
              aria-label="Close delivery form"
            >
              <X size={15} />
            </button>
          </div>

          <div className="dm-form-grid">
            <div className="dm-field">
              <label className="dm-label" htmlFor="dm-reference">
                Reference code
              </label>
              <input
                id="dm-reference"
                className="dm-input"
                value={form.reference_code}
                maxLength={40}
                disabled={mode === 'edit'}
                onChange={(event) =>
                  updateForm('reference_code', event.target.value)
                }
                placeholder="e.g. RF-DELIVERY-001"
              />
            </div>

            <div className="dm-field">
              <label className="dm-label" htmlFor="dm-weight">
                Weight (kg)
              </label>
              <input
                id="dm-weight"
                className="dm-input"
                type="number"
                min="0.001"
                step="0.001"
                value={form.weight_kg}
                onChange={(event) =>
                  updateForm('weight_kg', event.target.value)
                }
                placeholder="100"
              />
            </div>

            <div className="dm-field">
              <label className="dm-label" htmlFor="dm-priority">
                Priority
              </label>
              <select
                id="dm-priority"
                className="dm-select"
                value={form.priority}
                onChange={(event) =>
                  updateForm('priority', event.target.value)
                }
              >
                <option value="1">1 - Lowest</option>
                <option value="2">2 - Low</option>
                <option value="3">3 - Normal</option>
                <option value="4">4 - High</option>
                <option value="5">5 - Highest</option>
              </select>
            </div>
          </div>

          <div className="dm-form-grid">
            <Suspense
              fallback={
                <p className="dm-field-error" role="status">
                  Loading location search...
                </p>
              }
            >
              <DeliveryLocationSearch
                label="Pickup location"
                query={pickupQuery}
                selected={pickupSelected}
                onQueryChange={(value) => {
                  setPickupQuery(value)
                  setPickupSelected(null)
                  updateForm('pickup_address', '')
                  updateForm('pickup_latitude', null)
                  updateForm('pickup_longitude', null)
                }}
                onSelect={(place) => {
                  setPickupSelected(place)
                  setPickupQuery(place.display_name)
                  updateForm('pickup_address', place.display_name)
                  updateForm('pickup_latitude', place.latitude)
                  updateForm('pickup_longitude', place.longitude)
                }}
              />

              <DeliveryLocationSearch
                label="Destination location"
                query={destinationQuery}
                selected={destinationSelected}
                onQueryChange={(value) => {
                  setDestinationQuery(value)
                  setDestinationSelected(null)
                  updateForm('delivery_address', '')
                  updateForm('delivery_latitude', null)
                  updateForm('delivery_longitude', null)
                }}
                onSelect={(place) => {
                  setDestinationSelected(place)
                  setDestinationQuery(place.display_name)
                  updateForm('delivery_address', place.display_name)
                  updateForm('delivery_latitude', place.latitude)
                  updateForm('delivery_longitude', place.longitude)
                }}
              />
            </Suspense>
          </div>

          <div className="dm-form-grid">
            <div className="dm-field">
              <label className="dm-label" htmlFor="dm-window-start">
                Delivery window start (optional)
              </label>
              <input
                id="dm-window-start"
                className="dm-input"
                type="datetime-local"
                value={form.delivery_window_start}
                onChange={(event) =>
                  updateForm('delivery_window_start', event.target.value)
                }
              />
            </div>

            <div className="dm-field">
              <label className="dm-label" htmlFor="dm-window-end">
                Delivery window end (optional)
              </label>
              <input
                id="dm-window-end"
                className="dm-input"
                type="datetime-local"
                value={form.delivery_window_end}
                onChange={(event) =>
                  updateForm('delivery_window_end', event.target.value)
                }
              />
            </div>
          </div>

          <p className="dm-field-error">
            Locations must be selected from search results. Coordinates are
            supplied by the location service.
            {mode === 'edit' &&
              ' When editing, leave a delivery window blank to keep its existing value. The current API does not support clearing an existing window.'}
          </p>

          <div className="dm-toolbar">
            <button
              type="button"
              className="dm-button"
              onClick={() => void saveDelivery()}
              disabled={saving}
            >
              {saving ? (
                <RefreshCw size={14} className="dm-spin" />
              ) : (
                <CheckCircle2 size={14} />
              )}
              {saving
                ? 'Saving...'
                : mode === 'create'
                  ? 'Create delivery'
                  : 'Save changes'}
            </button>

            <button
              type="button"
              className="dm-button dm-secondary"
              onClick={resetForm}
              disabled={saving}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="dm-toolbar">
        <input
          className="dm-input"
          value={searchText}
          onChange={(event) => setSearchText(event.target.value)}
          placeholder="Search reference, address, or delivery ID..."
        />

        <select
          className="dm-select"
          value={statusFilter}
          onChange={(event) => setStatusFilter(event.target.value)}
          aria-label="Filter by delivery status"
        >
          <option value="all">All statuses</option>
          <option value="pending">Pending</option>
          <option value="in_transit">In transit</option>
          <option value="delivered">Delivered</option>
          <option value="cancelled">Cancelled</option>
        </select>

        <select
          className="dm-select"
          value={priorityFilter}
          onChange={(event) => setPriorityFilter(event.target.value)}
          aria-label="Filter by priority"
        >
          <option value="all">All priorities</option>
          <option value="1">Priority 1</option>
          <option value="2">Priority 2</option>
          <option value="3">Priority 3</option>
          <option value="4">Priority 4</option>
          <option value="5">Priority 5</option>
        </select>

        {canManage && (
          <button
            type="button"
            className="dm-button"
            onClick={openCreate}
          >
            <Plus size={15} />
            New delivery
          </button>
        )}

        <span className="dm-count">
          Showing {filtered.length} of {records.length} loaded records
        </span>
      </div>

      <div className="dm-table-wrap">
        <table className="dm-table">
          <thead>
            <tr>
              <th>ID / REFERENCE</th>
              <th>PICKUP</th>
              <th>DESTINATION</th>
              <th>WEIGHT</th>
              <th>PRIORITY</th>
              <th>STATUS</th>
              {canManage && <th>ACTIONS</th>}
            </tr>
          </thead>

          <tbody>
            {filtered.map((delivery) => (
              <tr key={delivery.id}>
                <td>
                  <strong>#{delivery.id}</strong>
                  <br />
                  {delivery.reference_code}
                </td>

                <td>
                  <div className="dm-address">
                    {delivery.pickup_address}
                  </div>
                </td>

                <td>
                  <div className="dm-address">
                    {delivery.delivery_address}
                  </div>
                </td>

                <td>{formatNumber(delivery.weight_kg)} kg</td>
                <td>{delivery.priority}</td>

                <td>
                  <span className={`dm-status ${delivery.status}`}>
                    {titleCase(delivery.status)}
                  </span>
                </td>

                {canManage && (
                  <td>
                    <div className="dm-actions">
                      {delivery.status === 'pending' && (
                        <>
                          <button
                            type="button"
                            className="dm-button dm-secondary"
                            onClick={() => openEdit(delivery)}
                            title="Edit pending delivery"
                          >
                            <Edit3 size={12} />
                            Edit
                          </button>

                          <button
                            type="button"
                            className="dm-button dm-secondary"
                            disabled={statusBusy !== null}
                            onClick={() =>
                              void changeStatus(delivery, 'in_transit')
                            }
                          >
                            {statusBusy === delivery.id ? (
                              <RefreshCw
                                size={12}
                                className="dm-spin"
                              />
                            ) : (
                              <Clock3 size={12} />
                            )}
                            In transit
                          </button>

                          <button
                            type="button"
                            className="dm-button dm-danger"
                            disabled={statusBusy !== null}
                            onClick={() =>
                              void changeStatus(delivery, 'cancelled')
                            }
                          >
                            Cancel
                          </button>
                        </>
                      )}

                      {delivery.status === 'in_transit' && (
                        <button
                          type="button"
                          className="dm-button"
                          disabled={statusBusy !== null}
                          onClick={() =>
                            void changeStatus(delivery, 'delivered')
                          }
                        >
                          {statusBusy === delivery.id ? (
                            <RefreshCw
                              size={12}
                              className="dm-spin"
                            />
                          ) : (
                            <CheckCircle2 size={12} />
                          )}
                          Delivered
                        </button>
                      )}

                      {['delivered', 'cancelled'].includes(
                        delivery.status,
                      ) && (
                        <span className="dm-field-error">
                          No further actions
                        </span>
                      )}
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>

        {filtered.length === 0 && (
          <div className="dm-empty">
            <Package size={22} />
            <p>No deliveries match the current filters.</p>
          </div>
        )}
      </div>
    </section>
  )
}