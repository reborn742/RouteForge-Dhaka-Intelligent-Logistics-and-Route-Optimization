import { useState } from 'react'
import { LayoutDashboard, Route as RouteIcon } from 'lucide-react'
import ControlCenter from './ControlCenter'
import RoutePlanner from './RoutePlanner'
import './ControlCenter.css'

type WorkspaceView = 'overview' | 'route-planner'

function App() {
  const [view, setView] = useState<WorkspaceView>('overview')

  return (
    <div className="rf-shell">
      <nav className="rf-shell-nav" aria-label="Main navigation">
        <div className="rf-shell-brand">
          <span className="rf-shell-mark">RF</span>
          <span>ROUTE<span>FORGE</span></span>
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
          <button
            type="button"
            className={view === 'route-planner' ? 'active' : ''}
            onClick={() => setView('route-planner')}
          >
            <RouteIcon size={16} />
            Route Planner
          </button>
        </div>

        <span className="rf-shell-area">DHAKA · BANGLADESH</span>
      </nav>

      {view === 'overview' ? (
        <ControlCenter onOpenRoutePlanner={() => setView('route-planner')} />
      ) : (
        <RoutePlanner />
      )}
    </div>
  )
}

export default App
