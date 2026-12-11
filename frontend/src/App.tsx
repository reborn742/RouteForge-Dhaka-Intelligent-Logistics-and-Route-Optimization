
import {
  lazy,
  Suspense,
  useEffect,
  useState,
  type FormEvent,
} from 'react'
import {
  LayoutDashboard,
  LogOut,
  Route as RouteIcon,
  Users,
} from 'lucide-react'

import {
  apiGet,
  apiPost,
  clearAccessToken,
  getAccessToken,
  setAccessToken,
  AUTH_EXPIRED_EVENT,
  type AuthUser,
  type TokenResponse,
} from './api'

import './ControlCenter.css'
import './Auth.css'

const ControlCenter = lazy(() => import('./ControlCenter'))
const RoutePlanner = lazy(() => import('./RoutePlanner'))
const UserManagement = lazy(() => import('./UserManagement'))

type WorkspaceView = 'overview' | 'route-planner' | 'users'

function ScreenLoading() {
  return (
    <div className="rf-auth-loading" role="status" aria-live="polite">
      <div className="rf-auth-spinner" />
      <p>Loading your RouteForge workspace...</p>
    </div>
  )
}

function App() {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [view, setView] = useState<WorkspaceView>('overview')

  const [isCheckingSession, setIsCheckingSession] = useState(true)
  const [isLoggingIn, setIsLoggingIn] = useState(false)

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let isMounted = true

    const handleAuthExpired = () => {
      clearAccessToken()

      if (isMounted) {
        setUser(null)
        setView('overview')
        setPassword('')
        setError('Your session has expired. Please sign in again.')
      }
    }

    window.addEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired)

    const restoreSession = async () => {
      if (!getAccessToken()) {
        if (isMounted) {
          setIsCheckingSession(false)
        }
        return
      }

      try {
        const currentUser = await apiGet<AuthUser>('/auth/me')

        if (isMounted) {
          setUser(currentUser)
        }
      } catch {
        clearAccessToken()

        if (isMounted) {
          setUser(null)
        }
      } finally {
        if (isMounted) {
          setIsCheckingSession(false)
        }
      }
    }

    void restoreSession()

    return () => {
      isMounted = false
      window.removeEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired)
    }
  }, [])

  const handleLogin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    setError('')
    setIsLoggingIn(true)

    try {
      const credentials = new URLSearchParams()
      credentials.set('username', email.trim())
      credentials.set('password', password)

      const token = await apiPost<TokenResponse>(
        '/auth/token',
        credentials,
      )

      if (!token.access_token) {
        throw new Error('The server did not return an access token.')
      }

      setAccessToken(token.access_token)

      const authenticatedUser = await apiGet<AuthUser>('/auth/me')

      setUser(authenticatedUser)
      setPassword('')
      setView('overview')
    } catch (err) {
      clearAccessToken()

      setError(
        err instanceof Error
          ? err.message
          : 'Unable to sign in. Please check your credentials.',
      )
    } finally {
      setIsLoggingIn(false)
    }
  }

  const handleLogout = () => {
    clearAccessToken()
    setUser(null)
    setView('overview')
    setPassword('')
    setError('')
  }

  if (isCheckingSession) {
    return (
      <div className="rf-auth-loading">
        <div className="rf-auth-spinner" />
        <p>Restoring your RouteForge session...</p>
      </div>
    )
  }

  if (!user) {
    return (
      <main className="rf-auth-page">
        <section className="rf-auth-panel">
          <div className="rf-auth-brand">
            <span className="rf-shell-mark">RF</span>
            <span>
              ROUTE<span>FORGE</span>
            </span>
          </div>

          <div className="rf-auth-heading">
            <p className="rf-auth-eyebrow">DHAKA LOGISTICS PLATFORM</p>
            <h1>Welcome back</h1>
            <p>Sign in to access your RouteForge workspace.</p>
          </div>

          <form className="rf-auth-form" onSubmit={handleLogin}>
            <label htmlFor="rf-email">Email address</label>
            <input
              id="rf-email"
              type="email"
              autoComplete="username"
              placeholder="you@company.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
              disabled={isLoggingIn}
            />

            <label htmlFor="rf-password">Password</label>
            <input
              id="rf-password"
              type="password"
              autoComplete="current-password"
              placeholder="Enter your password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              disabled={isLoggingIn}
            />

            {error && (
              <div className="rf-auth-error" role="alert">
                {error}
              </div>
            )}

            <button
              className="rf-auth-submit"
              type="submit"
              disabled={isLoggingIn}
            >
              {isLoggingIn ? 'Signing in...' : 'Sign in'}
            </button>
          </form>

          <p className="rf-auth-footer">
            RouteForge · Dhaka, Bangladesh
          </p>
        </section>
      </main>
    )
  }

  const canUseRoutePlanner =
    user.role === 'admin' || user.role === 'dispatcher'

  const canManageUsers = user.role === 'admin'

  return (
    <div className="rf-shell">
      <nav className="rf-shell-nav" aria-label="Main navigation">
        <div className="rf-shell-brand">
          <span className="rf-shell-mark">RF</span>
          <span>
            ROUTE<span>FORGE</span>
          </span>
        </div>

        <div className="rf-shell-links">
          <button
            type="button"
            className={view === 'overview' ? 'active' : ''}
            onClick={() => setView('overview')}
          >
            <LayoutDashboard size={16} />
            Control Center
          </button>

          {canUseRoutePlanner && (
            <button
              type="button"
              className={view === 'route-planner' ? 'active' : ''}
              onClick={() => setView('route-planner')}
            >
              <RouteIcon size={16} />
              Route Planner
            </button>
          )}

          {canManageUsers && (
            <button
              type="button"
              className={view === 'users' ? 'active' : ''}
              onClick={() => setView('users')}
            >
              <Users size={16} />
              User Management
            </button>
          )}
        </div>

        <div className="rf-shell-account">
          <div className="rf-shell-user">
            <span>{user.full_name}</span>
            <small>{user.role}</small>
          </div>

          <button
            type="button"
            className="rf-shell-logout"
            onClick={handleLogout}
            aria-label="Sign out"
            title="Sign out"
          >
            <LogOut size={16} />
          </button>
        </div>

        <span className="rf-shell-area">DHAKA · BANGLADESH</span>
      </nav>

      <Suspense fallback={<ScreenLoading />}>
        {view === 'users' && canManageUsers ? (
          <UserManagement currentUser={user} />
        ) : view === 'route-planner' && canUseRoutePlanner ? (
          <RoutePlanner />
        ) : (
          <ControlCenter
            user={user}
            onOpenRoutePlanner={() => setView('route-planner')}
          />
        )}
      </Suspense>
    </div>
  )
}

export default App
