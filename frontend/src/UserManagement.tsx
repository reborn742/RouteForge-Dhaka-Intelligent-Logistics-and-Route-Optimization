
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { apiGet, apiPatch, apiPost, type AuthUser } from './api'
import './UserManagement.css'

type UserRole = 'admin' | 'dispatcher' | 'operator' | 'viewer'
type VehicleStatus = 'active' | 'inactive' | 'maintenance' | 'retired'

interface ManagedUser {
  id: number
  email: string
  full_name: string
  role: UserRole
  is_active: boolean
}

interface Vehicle {
  id: number
  registration_number: string
  vehicle_type: string
  payload_capacity_kg: number
  status: VehicleStatus
}

interface OperatorAssignment {
  id: number
  user_id: number
  vehicle_id: number
  assigned_at: string
  revoked_at: string | null
}

interface Props {
  currentUser: AuthUser
}

const roles: UserRole[] = ['admin', 'dispatcher', 'operator', 'viewer']

function getErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'An unexpected error occurred.'
}

function formatDate(value: string): string {
  const date = new Date(value)

  if (Number.isNaN(date.getTime())) {
    return value
  }

  return date.toLocaleString('en-US', {
    timeZone: 'Asia/Dhaka',
    month: 'numeric',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    second: '2-digit',
    hour12: true,
  })
}

function UserManagement({ currentUser }: Props) {
  const [users, setUsers] = useState<ManagedUser[]>([])
  const [vehicles, setVehicles] = useState<Vehicle[]>([])
  const [assignments, setAssignments] = useState<OperatorAssignment[]>([])

  const [isLoading, setIsLoading] = useState(true)
  const [isCreatingUser, setIsCreatingUser] = useState(false)
  const [isCreatingAssignment, setIsCreatingAssignment] = useState(false)
  const [pageError, setPageError] = useState('')
  const [successMessage, setSuccessMessage] = useState('')

  const [newName, setNewName] = useState('')
  const [newEmail, setNewEmail] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [newRole, setNewRole] = useState<UserRole>('viewer')

  const [assignmentUserId, setAssignmentUserId] = useState('')
  const [assignmentVehicleId, setAssignmentVehicleId] = useState('')

  const [passwordUserId, setPasswordUserId] = useState<number | null>(null)
  const [replacementPassword, setReplacementPassword] = useState('')
  const [isResettingPassword, setIsResettingPassword] = useState(false)

  const [busyUserIds, setBusyUserIds] = useState<number[]>([])
  const [busyAssignmentIds, setBusyAssignmentIds] = useState<number[]>([])

  const loadData = useCallback(async (): Promise<boolean> => {
    setIsLoading(true)
    setPageError('')

    try {
      const [userData, vehicleData, assignmentData] = await Promise.all([
        apiGet<ManagedUser[]>('/users?limit=100&offset=0'),
        apiGet<Vehicle[]>('/fleet/vehicles?limit=100&offset=0'),
        apiGet<OperatorAssignment[]>('/operator-assignments?limit=100&offset=0'),
      ])

      setUsers(userData)
      setVehicles(vehicleData)
      setAssignments(assignmentData)

      return true
    } catch (error) {
      setPageError(getErrorMessage(error))
      return false
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadData()
  }, [loadData])

  const showSuccess = (message: string) => {
    setSuccessMessage(message)
    setPageError('')
  }

  const handleCreateUser = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setIsCreatingUser(true)
    setPageError('')
    setSuccessMessage('')

    try {
      await apiPost<ManagedUser>('/users', {
        full_name: newName.trim(),
        email: newEmail.trim(),
        password: newPassword,
        role: newRole,
      })

      setNewName('')
      setNewEmail('')
      setNewPassword('')
      setNewRole('viewer')

      const refreshed = await loadData()

      if (refreshed) {
        showSuccess('User account created successfully.')
      }
    } catch (error) {
      setPageError(getErrorMessage(error))
    } finally {
      setIsCreatingUser(false)
    }
  }

  const handleRoleChange = async (user: ManagedUser, role: UserRole) => {
    if (role === user.role) return

    const confirmed = window.confirm(
      `Change ${user.full_name}'s role from ${user.role} to ${role}? Their existing session will be invalidated.`,
    )

    if (!confirmed) return

    setBusyUserIds((current) => [...current, user.id])
    setPageError('')
    setSuccessMessage('')

    try {
      await apiPatch<ManagedUser>(`/users/${user.id}`, { role })

      const refreshed = await loadData()

      if (refreshed) {
        showSuccess(`${user.full_name}'s role was updated.`)
      }
    } catch (error) {
      setPageError(getErrorMessage(error))
    } finally {
      setBusyUserIds((current) => current.filter((id) => id !== user.id))
    }
  }

  const handleActiveChange = async (user: ManagedUser) => {
    const nextStatus = !user.is_active

    const confirmed = window.confirm(
      `${nextStatus ? 'Activate' : 'Deactivate'} ${user.full_name}'s account?`,
    )

    if (!confirmed) return

    setBusyUserIds((current) => [...current, user.id])
    setPageError('')
    setSuccessMessage('')

    try {
      await apiPatch<ManagedUser>(`/users/${user.id}`, {
        is_active: nextStatus,
      })

      const refreshed = await loadData()

      if (refreshed) {
        showSuccess(
          `${user.full_name}'s account is now ${nextStatus ? 'active' : 'inactive'}.`,
        )
      }
    } catch (error) {
      setPageError(getErrorMessage(error))
    } finally {
      setBusyUserIds((current) => current.filter((id) => id !== user.id))
    }
  }

  const handlePasswordReset = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (passwordUserId === null) return

    setIsResettingPassword(true)
    setPageError('')
    setSuccessMessage('')

    try {
      await apiPost<void>(`/users/${passwordUserId}/password`, {
        new_password: replacementPassword,
      })

      setPasswordUserId(null)
      setReplacementPassword('')
      showSuccess(
        "Password reset successfully. The user's existing sessions have been invalidated.",
      )
    } catch (error) {
      setPageError(getErrorMessage(error))
    } finally {
      setIsResettingPassword(false)
    }
  }

  const handleCreateAssignment = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (!assignmentUserId || !assignmentVehicleId) {
      setPageError('Select both an operator and a vehicle.')
      return
    }

    setIsCreatingAssignment(true)
    setPageError('')
    setSuccessMessage('')

    try {
      await apiPost<OperatorAssignment>('/operator-assignments', {
        user_id: Number(assignmentUserId),
        vehicle_id: Number(assignmentVehicleId),
      })

      setAssignmentUserId('')
      setAssignmentVehicleId('')

      const refreshed = await loadData()

      if (refreshed) {
        showSuccess('Vehicle assigned to operator successfully.')
      }
    } catch (error) {
      setPageError(getErrorMessage(error))
    } finally {
      setIsCreatingAssignment(false)
    }
  }

  const handleRevokeAssignment = async (assignment: OperatorAssignment) => {
    if (!window.confirm('Revoke this operator-to-vehicle assignment?')) return

    setBusyAssignmentIds((current) => [...current, assignment.id])
    setPageError('')
    setSuccessMessage('')

    try {
      await apiPost<OperatorAssignment>(
        `/operator-assignments/${assignment.id}/revoke`,
      )

      const refreshed = await loadData()

      if (refreshed) {
        showSuccess('Operator assignment revoked.')
      }
    } catch (error) {
      setPageError(getErrorMessage(error))
    } finally {
      setBusyAssignmentIds((current) =>
        current.filter((id) => id !== assignment.id),
      )
    }
  }

  const activeOperators = users.filter(
    (user) => user.role === 'operator' && user.is_active,
  )

  const activeVehicles = vehicles.filter(
    (vehicle) => vehicle.status === 'active',
  )

  const activeAssignments = assignments.filter(
    (assignment) => assignment.revoked_at === null,
  )

  const userName = (userId: number) =>
    users.find((user) => user.id === userId)?.full_name ?? `User #${userId}`

  const vehicleName = (vehicleId: number) => {
    const vehicle = vehicles.find((item) => item.id === vehicleId)

    return vehicle
      ? `${vehicle.registration_number} · ${vehicle.vehicle_type}`
      : `Vehicle #${vehicleId}`
  }

  if (currentUser.role !== 'admin') {
    return (
      <main className="rf-admin-page">
        <div className="rf-admin-alert rf-admin-alert-error">
          Administrator access is required to manage users.
        </div>
      </main>
    )
  }

  return (
    <main className="rf-admin-page">
      <header className="rf-admin-header">
        <div>
          <p className="rf-admin-eyebrow">SYSTEM ADMINISTRATION</p>
          <h1>User Management</h1>
          <p>
            Manage accounts, access roles, passwords, and operator vehicle
            assignments.
          </p>
        </div>

        <button
          type="button"
          className="rf-admin-button rf-admin-button-secondary"
          onClick={() => void loadData()}
          disabled={isLoading}
        >
          {isLoading ? 'Refreshing...' : 'Refresh data'}
        </button>
      </header>

      {pageError && (
        <div className="rf-admin-alert rf-admin-alert-error" role="alert">
          {pageError}
        </div>
      )}

      {successMessage && (
        <div className="rf-admin-alert rf-admin-alert-success" role="status">
          {successMessage}
        </div>
      )}

      <section className="rf-admin-stats">
        <article className="rf-admin-stat">
          <span>Total accounts</span>
          <strong>{users.length}</strong>
        </article>

        <article className="rf-admin-stat">
          <span>Active accounts</span>
          <strong>{users.filter((user) => user.is_active).length}</strong>
        </article>

        <article className="rf-admin-stat">
          <span>Active operators</span>
          <strong>{activeOperators.length}</strong>
        </article>

        <article className="rf-admin-stat">
          <span>Active assignments</span>
          <strong>{activeAssignments.length}</strong>
        </article>
      </section>

      <section className="rf-admin-section">
        <div className="rf-admin-section-heading">
          <div>
            <h2>Create user account</h2>
            <p>New accounts are active immediately.</p>
          </div>
        </div>

        <form className="rf-admin-form" onSubmit={handleCreateUser}>
          <label>
            Full name
            <input
              value={newName}
              onChange={(event) => setNewName(event.target.value)}
              minLength={2}
              maxLength={120}
              required
              placeholder="Full name"
              disabled={isCreatingUser}
            />
          </label>

          <label>
            Email address
            <input
              type="email"
              value={newEmail}
              onChange={(event) => setNewEmail(event.target.value)}
              minLength={5}
              maxLength={254}
              required
              placeholder="user@company.com"
              disabled={isCreatingUser}
            />
          </label>

          <label>
            Initial password
            <input
              type="password"
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              minLength={12}
              maxLength={128}
              required
              placeholder="At least 12 characters"
              disabled={isCreatingUser}
              autoComplete="new-password"
            />
          </label>

          <label>
            Role
            <select
              value={newRole}
              onChange={(event) => setNewRole(event.target.value as UserRole)}
              disabled={isCreatingUser}
            >
              {roles.map((role) => (
                <option key={role} value={role}>
                  {role}
                </option>
              ))}
            </select>
          </label>

          <button
            type="submit"
            className="rf-admin-button rf-admin-button-primary"
            disabled={isCreatingUser}
          >
            {isCreatingUser ? 'Creating...' : 'Create account'}
          </button>
        </form>
      </section>

      <section className="rf-admin-section">
        <div className="rf-admin-section-heading">
          <div>
            <h2>User accounts</h2>
            <p>Update account roles, status, and passwords.</p>
          </div>

          <span className="rf-admin-count">{users.length} loaded</span>
        </div>

        {isLoading ? (
          <p className="rf-admin-empty">Loading user accounts...</p>
        ) : users.length === 0 ? (
          <p className="rf-admin-empty">No user accounts found.</p>
        ) : (
          <div className="rf-admin-table-wrap">
            <table className="rf-admin-table">
              <thead>
                <tr>
                  <th>User</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>

              <tbody>
                {users.map((user) => {
                  const isBusy = busyUserIds.includes(user.id)
                  const isCurrentUser = user.id === currentUser.id

                  return (
                    <tr key={user.id}>
                      <td>
                        <strong>{user.full_name}</strong>
                        <small>{user.email}</small>
                        <small>Account #{user.id}</small>
                      </td>

                      <td>
                        <select
                          className="rf-admin-inline-select"
                          value={user.role}
                          onChange={(event) =>
                            void handleRoleChange(
                              user,
                              event.target.value as UserRole,
                            )
                          }
                          disabled={isBusy}
                          aria-label={`Role for ${user.full_name}`}
                        >
                          {roles.map((role) => (
                            <option key={role} value={role}>
                              {role}
                            </option>
                          ))}
                        </select>
                      </td>

                      <td>
                        <span
                          className={`rf-admin-status ${
                            user.is_active ? 'is-active' : 'is-inactive'
                          }`}
                        >
                          {user.is_active ? 'Active' : 'Inactive'}
                        </span>
                      </td>

                      <td>
                        <div className="rf-admin-actions">
                          <button
                            type="button"
                            className="rf-admin-button rf-admin-button-secondary"
                            disabled={isBusy}
                            onClick={() => void handleActiveChange(user)}
                          >
                            {user.is_active ? 'Deactivate' : 'Activate'}
                          </button>

                          <button
                            type="button"
                            className="rf-admin-button rf-admin-button-secondary"
                            onClick={() => {
                              setPasswordUserId(user.id)
                              setReplacementPassword('')
                              setPageError('')
                              setSuccessMessage('')
                            }}
                          >
                            Reset password
                          </button>

                          {isCurrentUser && (
                            <small className="rf-admin-self-label">
                              Current account
                            </small>
                          )}
                        </div>

                        {passwordUserId === user.id && (
                          <form
                            className="rf-admin-password-form"
                            onSubmit={handlePasswordReset}
                          >
                            <input
                              type="password"
                              value={replacementPassword}
                              onChange={(event) =>
                                setReplacementPassword(event.target.value)
                              }
                              minLength={12}
                              maxLength={128}
                              required
                              placeholder="New password (12+ characters)"
                              autoComplete="new-password"
                              disabled={isResettingPassword}
                            />

                            <button
                              type="submit"
                              className="rf-admin-button rf-admin-button-primary"
                              disabled={isResettingPassword}
                            >
                              {isResettingPassword ? 'Saving...' : 'Save'}
                            </button>

                            <button
                              type="button"
                              className="rf-admin-button rf-admin-button-secondary"
                              onClick={() => {
                                setPasswordUserId(null)
                                setReplacementPassword('')
                              }}
                              disabled={isResettingPassword}
                            >
                              Cancel
                            </button>
                          </form>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rf-admin-section">
        <div className="rf-admin-section-heading">
          <div>
            <h2>Operator vehicle assignments</h2>
            <p>Assign active vehicles to active operator accounts.</p>
          </div>
        </div>

        <form
          className="rf-admin-form rf-admin-assignment-form"
          onSubmit={handleCreateAssignment}
        >
          <label>
            Operator
            <select
              value={assignmentUserId}
              onChange={(event) => setAssignmentUserId(event.target.value)}
              required
              disabled={isCreatingAssignment}
            >
              <option value="">Select an operator</option>

              {activeOperators.map((operator) => (
                <option key={operator.id} value={operator.id}>
                  {operator.full_name} · {operator.email}
                </option>
              ))}
            </select>
          </label>

          <label>
            Active vehicle
            <select
              value={assignmentVehicleId}
              onChange={(event) => setAssignmentVehicleId(event.target.value)}
              required
              disabled={isCreatingAssignment}
            >
              <option value="">Select a vehicle</option>

              {activeVehicles.map((vehicle) => (
                <option key={vehicle.id} value={vehicle.id}>
                  {vehicle.registration_number} · {vehicle.vehicle_type}
                </option>
              ))}
            </select>
          </label>

          <button
            type="submit"
            className="rf-admin-button rf-admin-button-primary"
            disabled={
              isCreatingAssignment ||
              activeOperators.length === 0 ||
              activeVehicles.length === 0
            }
          >
            {isCreatingAssignment ? 'Assigning...' : 'Assign vehicle'}
          </button>
        </form>

        {activeOperators.length === 0 && (
          <p className="rf-admin-hint">
            No active operator accounts are available. Create or activate an
            operator account first.
          </p>
        )}

        {activeVehicles.length === 0 && (
          <p className="rf-admin-hint">
            No active vehicles are available for assignment.
          </p>
        )}

        <div className="rf-admin-table-wrap">
          <table className="rf-admin-table">
            <thead>
              <tr>
                <th>Operator</th>
                <th>Vehicle</th>
                <th>Assigned (Bangladesh time)</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>

            <tbody>
              {assignments.map((assignment) => {
                const isActive = assignment.revoked_at === null
                const isBusy = busyAssignmentIds.includes(assignment.id)

                return (
                  <tr key={assignment.id}>
                    <td>{userName(assignment.user_id)}</td>
                    <td>{vehicleName(assignment.vehicle_id)}</td>
                    <td>{formatDate(assignment.assigned_at)}</td>

                    <td>
                      <span
                        className={`rf-admin-status ${
                          isActive ? 'is-active' : 'is-inactive'
                        }`}
                      >
                        {isActive ? 'Active' : 'Revoked'}
                      </span>
                    </td>

                    <td>
                      {isActive ? (
                        <button
                          type="button"
                          className="rf-admin-button rf-admin-button-danger"
                          disabled={isBusy}
                          onClick={() =>
                            void handleRevokeAssignment(assignment)
                          }
                        >
                          {isBusy ? 'Revoking...' : 'Revoke'}
                        </button>
                      ) : (
                        <span className="rf-admin-muted">
                          {assignment.revoked_at
                            ? `Revoked ${formatDate(assignment.revoked_at)}`
                            : '—'}
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}

              {assignments.length === 0 && (
                <tr>
                  <td colSpan={5} className="rf-admin-empty">
                    No operator assignments found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  )
}

export default UserManagement
