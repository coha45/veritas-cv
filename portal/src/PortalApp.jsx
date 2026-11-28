import { useCallback, useEffect, useMemo, useState } from 'react'
import { portalRequest } from './api.js'

const emptyData = { vehicles: [], records: [] }

function formatDate(value) {
  if (!value) return 'Time unavailable'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function Brand({ compact = false }) {
  return (
    <div className={`brand ${compact ? 'brand--compact' : ''}`}>
      <span className="brand-mark">V</span>
      <span className="brand-copy">VERITAS<small>USER PORTAL</small></span>
    </div>
  )
}

function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const isRegister = mode === 'register'

  const submit = async event => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const result = await portalRequest(`/auth/${isRegister ? 'register' : 'login'}`, {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      })
      onAuthenticated(result)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card">
        <Brand />
        <p className="eyebrow">DRIVER RECORDS</p>
        <h1>{isRegister ? 'Create your account' : 'Welcome back'}</h1>
        <p className="auth-intro">
          {isRegister
            ? 'Create an account to register your vehicle plates and view matching Veritas records.'
            : 'Sign in to manage your registered plates and view matching records.'}
        </p>
        {error && <p className="notice notice--error" role="alert">{error}</p>}
        <form className="form-stack" onSubmit={submit}>
          <label className="field">
            <span>Email address</span>
            <input
              type="email"
              autoComplete="email"
              value={email}
              onChange={event => setEmail(event.target.value)}
              maxLength={254}
              required
            />
          </label>
          <label className="field">
            <span>Password</span>
            <input
              type="password"
              autoComplete={isRegister ? 'new-password' : 'current-password'}
              value={password}
              onChange={event => setPassword(event.target.value)}
              minLength={isRegister ? 8 : undefined}
              required
            />
            {isRegister && <small>Use at least 8 characters.</small>}
          </label>
          <button className="button button--primary button--wide" disabled={busy}>
            {busy ? 'Please wait…' : isRegister ? 'Create account' : 'Sign in'}
          </button>
        </form>
        <p className="auth-switch">
          {isRegister ? 'Already have an account?' : 'New to Veritas?'}{' '}
          <button type="button" onClick={() => { setMode(isRegister ? 'login' : 'register'); setError('') }}>
            {isRegister ? 'Sign in' : 'Create an account'}
          </button>
        </p>
        <p className="auth-footnote">Your account and registered plates are stored in Veritas SQLite.</p>
      </section>
    </main>
  )
}

function RecordCard({ record }) {
  return (
    <article className="record-card">
      <div className="record-heading">
        <div>
          <p className="eyebrow">MATCHED PLATE</p>
          <h3>{record.plate_number}</h3>
          <p className="muted">Leanbot {record.id}</p>
        </div>
        <span className="record-time">{formatDate(record.last_seen)}</span>
      </div>
      <div className="record-meta">
        <span><small>Last zone</small><b>{record.last_zone || 'Unknown'}</b></span>
        <span><small>Registered vehicle</small><b>{record.matched_vehicles.join(', ')}</b></span>
      </div>
      <div className="violation-list">
        {record.violations.length
          ? record.violations.map(violation => <span className="tag tag--warning" key={violation}>{String(violation).replaceAll('_', ' ')}</span>)
          : <span className="tag">No violations recorded</span>}
      </div>
      {record.evidence_url && (
        <a className="evidence-link" href={record.evidence_url} target="_blank" rel="noreferrer">
          <img src={record.evidence_url} alt={`Captured plate evidence for ${record.plate_number}`} loading="lazy" />
          <span>View captured plate image</span>
        </a>
      )}
    </article>
  )
}

function PortalDashboard({ user, token, onSignOut }) {
  const [data, setData] = useState(emptyData)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [plateNumber, setPlateNumber] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [activeView, setActiveView] = useState('records')

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [vehiclesResult, recordsResult] = await Promise.all([
        portalRequest('/me/vehicles', { token }),
        portalRequest('/me/records', { token }),
      ])
      setData({ vehicles: vehiclesResult.vehicles, records: recordsResult.records })
    } catch (requestError) {
      setError(requestError.message)
      if (requestError.message.toLowerCase().includes('session')) onSignOut()
    } finally {
      setLoading(false)
    }
  }, [token, onSignOut])

  useEffect(() => { refresh() }, [refresh])

  const countsByPlate = useMemo(() => {
    const counts = new Map()
    for (const record of data.records) {
      for (const plate of record.matched_vehicles) {
        counts.set(plate, (counts.get(plate) || 0) + 1)
      }
    }
    return counts
  }, [data.records])

  const addVehicle = async event => {
    event.preventDefault()
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await portalRequest('/me/vehicles', {
        token,
        method: 'POST',
        body: JSON.stringify({ plate_number: plateNumber }),
      })
      setPlateNumber('')
      setNotice('Vehicle plate registered. Matching records are shown below.')
      await refresh()
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  const removeVehicle = async vehicle => {
    setError('')
    setNotice('')
    try {
      await portalRequest(`/me/vehicles/${encodeURIComponent(vehicle.id)}`, {
        token,
        method: 'DELETE',
      })
      setNotice(`Removed ${vehicle.plate_number} from your vehicles.`)
      await refresh()
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  return (
    <div className="portal-shell">
      <aside className="portal-sidebar">
        <Brand compact />
        <div className="account-chip">
          <span className="avatar">{user.email.slice(0, 1).toUpperCase()}</span>
          <span><b>Signed in</b><small>{user.email}</small></span>
        </div>
        <nav className="portal-nav" aria-label="User portal">
          <button className={activeView === 'records' ? 'active' : ''} onClick={() => setActiveView('records')}>
            <span className="nav-symbol">▤</span> Matched records
          </button>
          <button className={activeView === 'vehicles' ? 'active' : ''} onClick={() => setActiveView('vehicles')}>
            <span className="nav-symbol">▰</span> My vehicles
          </button>
        </nav>
        <button className="signout-button" onClick={onSignOut}>Sign out <span>↗</span></button>
      </aside>

      <main className="portal-main">
        <header className="page-header">
          <div>
            <p className="eyebrow">VERITAS USER PORTAL</p>
            <h1>{activeView === 'vehicles' ? 'My vehicles' : 'Matched records'}</h1>
            <p className="muted">Register plate numbers to find matching approved records in the Veritas database.</p>
          </div>
          <button className="button button--quiet" onClick={refresh} disabled={loading}>Refresh</button>
        </header>

        <section className="summary-grid" aria-label="Account summary">
          <article className="summary-card"><span>Registered plates</span><b>{data.vehicles.length}</b><small>On your account</small></article>
          <article className="summary-card"><span>Matching records</span><b>{data.records.length}</b><small>Approved SQLite records</small></article>
          <article className="summary-card"><span>Recorded violations</span><b>{data.records.reduce((total, record) => total + record.violations.length, 0)}</b><small>Across matched records</small></article>
        </section>

        {error && <p className="notice notice--error" role="alert">{error}</p>}
        {notice && <p className="notice notice--success" role="status">{notice}</p>}

        <section className="content-panel">
          {activeView === 'vehicles' ? (
            <>
              <div className="section-heading">
                <div><h2>Registered vehicles</h2><p>Add a plate number to filter the database for matching records.</p></div>
              </div>
              <form className="add-vehicle-form" onSubmit={addVehicle}>
                <label className="field field--grow">
                  <span>License plate number</span>
                  <input value={plateNumber} onChange={event => setPlateNumber(event.target.value)} placeholder="e.g. ABC 1234" maxLength={24} required />
                </label>
                <button className="button button--primary" disabled={busy}>{busy ? 'Adding…' : 'Add vehicle'}</button>
              </form>
              {loading ? <p className="empty-state">Loading vehicles…</p> : data.vehicles.length ? (
                <div className="vehicle-list">
                  {data.vehicles.map(vehicle => (
                    <article className="vehicle-row" key={vehicle.id}>
                      <div className="vehicle-icon">▰</div>
                      <div className="vehicle-details"><b>{vehicle.plate_number}</b><small>{countsByPlate.get(vehicle.plate_number) || 0} matching records</small></div>
                      <button className="text-button" onClick={() => removeVehicle(vehicle)}>Remove</button>
                    </article>
                  ))}
                </div>
              ) : <p className="empty-state">No vehicles registered yet. Add a plate above to start matching records.</p>}
            </>
          ) : (
            <>
              <div className="section-heading">
                <div><h2>Your matching records</h2><p>Records appear when an approved Veritas plate matches one of your vehicles.</p></div>
                <button className="text-button" onClick={() => setActiveView('vehicles')}>Manage vehicles <span>→</span></button>
              </div>
              {loading ? <p className="empty-state">Loading records…</p> : !data.vehicles.length ? (
                <p className="empty-state">Register a vehicle plate to see matching records here.</p>
              ) : data.records.length ? (
                <div className="record-list">{data.records.map(record => <RecordCard key={record.id} record={record} />)}</div>
              ) : <p className="empty-state">No approved records currently match your registered plates.</p>}
            </>
          )}
        </section>
        <footer className="portal-footer">Veritas · Local records from the server database</footer>
      </main>
    </div>
  )
}

export default function PortalApp() {
  const [token, setToken] = useState(() => sessionStorage.getItem('veritas-user-token') || '')
  const [user, setUser] = useState(null)
  const [checkingSession, setCheckingSession] = useState(Boolean(token))

  const signOut = useCallback(async () => {
    const currentToken = token
    sessionStorage.removeItem('veritas-user-token')
    setToken('')
    setUser(null)
    setCheckingSession(false)
    if (currentToken) {
      try { await portalRequest('/auth/logout', { token: currentToken, method: 'POST' }) } catch { /* Local sign-out still completes. */ }
    }
  }, [token])

  useEffect(() => {
    if (!token) return
    let active = true
    portalRequest('/me', { token })
      .then(result => { if (active) setUser(result.user) })
      .catch(() => {
        sessionStorage.removeItem('veritas-user-token')
        if (active) setToken('')
      })
      .finally(() => { if (active) setCheckingSession(false) })
    return () => { active = false }
  }, [token])

  const onAuthenticated = result => {
    sessionStorage.setItem('veritas-user-token', result.token)
    setToken(result.token)
    setUser(result.user)
  }

  if (checkingSession) return <main className="auth-page"><p className="muted">Checking your session…</p></main>
  return user && token
    ? <PortalDashboard user={user} token={token} onSignOut={signOut} />
    : <AuthScreen onAuthenticated={onAuthenticated} />
}
