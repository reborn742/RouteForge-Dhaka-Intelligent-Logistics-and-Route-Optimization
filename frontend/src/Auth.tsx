
import { useState, type FormEvent } from 'react'
import { LockKeyhole, LogIn, Route } from 'lucide-react'
import './Auth.css'

interface AuthProps {
  onLogin: (email: string, password: string) => Promise<void>
}

function Auth({ onLogin }: AuthProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setLoading(true)

    try {
      await onLogin(email, password)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to sign in. Please try again.',
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="rf-auth-page">
      <section className="rf-auth-panel">
        <div className="rf-auth-brand">
          <span className="rf-auth-mark">RF</span>
          <span>
            ROUTE<span className="rf-auth-brand-accent">FORGE</span>
          </span>
        </div>

        <div className="rf-auth-heading">
          <div className="rf-auth-icon">
            <Route size={22} />
          </div>
          <h1>Welcome back</h1>
          <p>Sign in to access your RouteForge workspace.</p>
        </div>

        <form className="rf-auth-form" onSubmit={handleSubmit}>
          <label htmlFor="rf-auth-email">Email address</label>
          <input
            id="rf-auth-email"
            type="email"
            autoComplete="username"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@company.com"
            required
            disabled={loading}
          />

          <label htmlFor="rf-auth-password">Password</label>
          <div className="rf-auth-password">
            <LockKeyhole size={17} />
            <input
              id="rf-auth-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Enter your password"
              required
              disabled={loading}
            />
          </div>

          {error && (
            <div className="rf-auth-error" role="alert">
              {error}
            </div>
          )}

          <button type="submit" disabled={loading}>
            <LogIn size={17} />
            {loading ? 'Signing in...' : 'Sign in'}
          </button>
        </form>

        <p className="rf-auth-footer">
          RouteForge · Dhaka Operations
        </p>
      </section>
    </main>
  )
}

export default Auth
