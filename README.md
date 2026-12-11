# RouteForge

**Intelligent Logistics. Optimized Decisions.**

RouteForge is a Dhaka-focused logistics and route optimization application. It combines a real OpenStreetMap road network, graph-based routing, fleet and delivery management, dispatch planning, role-based access control, and operational analytics.

The application demonstrates an end-to-end logistics workflow: delivery creation, vehicle assignment, route optimization, dispatch execution, and operator stop completion.

## Project capabilities

### Geospatial routing

- Dhaka operating area based on the Dhaka North City Corporation (DNCC) and Dhaka South City Corporation (DSCC) boundaries.
- Directed road network derived from OpenStreetMap data.
- Dijkstra and A* shortest-path algorithms.
- Location search bounded to the operating area.
- Road-network snapping and operating-boundary validation.
- Cached road graph, boundary geometry, and spatial index.
- Route distance and algorithm performance comparisons.

### Fleet and delivery operations

- Fleet vehicle management.
- Delivery creation and lifecycle management.
- Dispatch run creation and delivery assignment.
- Vehicle capacity and assignment validation.
- Route optimization and stop sequencing.
- Dispatch readiness and start controls.
- Operator stop execution and completion tracking.
- Delivery and dispatch status synchronization.

### Authentication and access control

- Signed JWT access tokens.
- Password hashing using Argon2.
- Role-based permissions for administrators, dispatchers, operators, and viewers.
- Operator-to-vehicle assignment restrictions.
- Server-side authorization checks on protected operations.
- Login attempt throttling.
- Token-version invalidation for session revocation.

### Operations and observability

- Application liveness and dependency readiness endpoints.
- Request IDs and structured application logging.
- Persistent audit records for key business operations.
- Database migrations managed by Alembic.
- Transactional handling of dispatch and delivery operations.
- Operational analytics endpoints.
- Safe error responses for unexpected application failures.

## Technology stack

### Backend

- Python 3.11
- FastAPI
- SQLAlchemy
- Alembic
- Pydantic Settings
- NetworkX
- OSMnx
- GeoPandas
- Shapely
- PyProj
- SQLite

### Frontend

- React 19
- TypeScript
- Vite
- React Leaflet
- Leaflet
- Recharts

### Deployment

- Docker Engine
- Docker Compose
- Nginx
- Python 3.11 container
- Node.js 24 build container

## Architecture overview

The application is organized into three primary layers:

1. **Frontend:** React interface for authentication, route planning, fleet and delivery operations, dispatch execution, and analytics.
2. **Backend:** FastAPI application responsible for authentication, authorization, business workflows, routing, persistence, and operational endpoints.
3. **Data layer:** SQLite database for application records, together with the Dhaka road graph and operating-boundary geospatial data.

The frontend communicates with the backend through the versioned `/api/v1` API. In Docker deployment, Nginx serves the frontend and proxies API requests to FastAPI.

The road graph and spatial index are cached in backend process memory. The current deployment uses one backend worker.

## Geospatial dataset

The Dhaka routing network was built from OpenStreetMap data and validated against the selected DNCC and DSCC operating boundaries.

| Dataset property | Verified value |
|---|---:|
| Operating boundary area | 304.232 km² |
| Road graph nodes | 125,487 |
| Directed road edges | 253,305 |
| Coordinate reference system | EPSG:4326 |
| Strongly connected components | 416 |
| Largest strongly connected component | 124,130 nodes |

The graph is directed, preserving road directionality. The routing service validates the requested locations against the operating boundary before snapping them to the road network.

### Expected data locations

```text
data/
├── raw/
│   └── osm/
│       ├── bangladesh/
│       │   └── bangladesh-latest.osm.pbf
│       └── dhaka_drive.graphml
├── processed/
│   └── boundaries/
│       └── dhaka_city_corporations.geojson
└── backups/
```

The road graph and boundary data are not included in the Docker image or ordinary source-control commits. Ensure the required files exist before starting the application.

## Project structure

```text
RouteForge/
├── backend/
│   ├── alembic/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── db/
│   │   ├── models/
│   │   └── ...
│   ├── tests/
│   ├── requirements.txt
│   └── requirements-runtime.txt
├── frontend/
│   ├── src/
│   ├── Dockerfile
│   └── nginx.conf
├── data/
│   ├── raw/
│   │   └── osm/
│   ├── processed/
│   │   └── boundaries/
│   └── backups/
├── scripts/
├── docs/
├── Dockerfile.backend
├── compose.yaml
├── alembic.ini
├── .dockerignore
├── .env.example
├── .env.production.example
└── README.md
```

## Requirements

### Local development

- Python 3.11
- Node.js 24 or compatible version
- npm
- Required Dhaka road graph and boundary data

### Docker deployment

- Docker Desktop with the Linux container engine on Windows, or Docker Engine on Linux
- Docker Compose
- Sufficient memory and disk space for geospatial dependencies and the road graph

The graph is relatively large and requires significant memory during initial loading. The Docker deployment uses a single backend worker to avoid unnecessary duplication of process-local graph and spatial-index caches.

## Local development

### 1. Configure the backend environment

Create a local `.env` from `.env.example` if one does not already exist.

Configure:

- A unique random `JWT_SECRET_KEY` of at least 32 characters for production.
- A real contact address in `ROUTEFORGE_GEOCODER_USER_AGENT`.
- The appropriate `DATABASE_URL` if using a database location other than the default.

Do not overwrite an existing working `.env`.

The backend resolves relative SQLite database paths against the project root.

### 2. Install backend dependencies

From the project root:

```powershell
Set-Location X:\RouteForge

.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Runtime dependencies are defined separately in `backend/requirements-runtime.txt`. The development requirements include test dependencies.

### 3. Apply database migrations

```powershell
Set-Location X:\RouteForge

.\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head
```

Check the migration state:

```powershell
.\.venv\Scripts\python.exe -m alembic -c alembic.ini current
```

### 4. Start the backend

```powershell
Set-Location X:\RouteForge

.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Backend API documentation:

`http://127.0.0.1:8000/docs`

### 5. Start the frontend

In a separate PowerShell terminal:

```powershell
Set-Location X:\RouteForge\frontend

npm.cmd install
npm.cmd run dev
```

The Vite development server uses port 5173 and proxies API requests to the backend on port 8000.

### 6. Run backend tests

From the project root:

```powershell
Set-Location X:\RouteForge

$env:PYTHONPATH = "X:\RouteForge\backend"

.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

### 7. Build the frontend

```powershell
Set-Location X:\RouteForge\frontend

npm.cmd run build
```

## Docker deployment

The Docker deployment consists of:

- A FastAPI backend container.
- A React frontend build served by Nginx.
- Nginx reverse proxying `/api/` requests to FastAPI.
- A host-mounted project data directory at `/app/data`.

The SQLite database and Dhaka geospatial files remain outside the container image.

### 1. Prepare production configuration

Copy the production template:

```powershell
Set-Location X:\RouteForge

Copy-Item .env.production.example .env.production
```

Edit `.env.production` and configure:

- A unique, randomly generated JWT secret of at least 64 characters.
- A real geocoder contact address.
- Any deployment-specific settings.

Never commit `.env.production` or share its contents.

### 2. Validate the Compose configuration

```powershell
docker compose -f compose.yaml config --quiet
```

### 3. Build the images

```powershell
docker compose build
```

### 4. Back up the database

Before applying migrations or upgrading an existing deployment, create and verify a recoverable database backup.

Do not overwrite the only existing database copy.

### 5. Apply migrations

```powershell
docker compose run --rm backend alembic -c /app/alembic.ini upgrade head
```

### 6. Start the application

```powershell
docker compose up -d
```

The default frontend address is:

`http://localhost:8081`

The published port can be changed using `ROUTEFORGE_HTTP_PORT` in the Compose environment.

### 7. Verify container status

```powershell
docker compose ps
```

Inspect backend logs:

```powershell
docker compose logs --tail 100 backend
```

Inspect frontend logs:

```powershell
docker compose logs --tail 100 frontend
```

Check application readiness:

```powershell
Invoke-RestMethod http://localhost:8081/api/v1/ready
```

The readiness endpoint checks the database, road graph, and operating boundary.

### 8. Stop the deployment

```powershell
docker compose down
```

This stops and removes the containers while preserving the host-mounted `data` directory.

Do not use destructive volume or data deletion commands as a routine deployment step.

## API endpoints

The API is versioned under `/api/v1`.

| Endpoint | Purpose |
|---|---|
| `/api/v1/health` | Application liveness |
| `/api/v1/ready` | Dependency readiness |
| `/api/v1/auth/token` | Authentication |
| `/api/v1/auth/me` | Current authenticated user |
| `/api/v1/locations/search` | Dhaka location search |
| `/api/v1/routing/shortest-path` | Shortest-path computation |

Additional endpoints support fleet management, delivery management, dispatch operations, user management, operator assignments, and analytics.

The interactive API documentation is available at `/docs` when accessing the backend directly.

## Verification and performance

The following results were obtained during local verification. They describe the tested environment and dataset, not guaranteed production capacity.

### Backend regression

| Check | Result |
|---|---:|
| Backend tests | 188 passed |
| Test warnings | 0 |
| Latest recorded test duration | 206.47 seconds |
| Frontend TypeScript build | Passed |
| Frontend production build | Passed |

### Routing benchmark

Three Dhaka routes were used to compare Dijkstra and A*.

| Route | Distance | Dijkstra time | A* time |
|---|---:|---:|---:|
| West to East | 19.461 km | 1,817.82 ms | 1,470.97 ms |
| South to North | 22.724 km | 1,646.54 ms | 1,132.83 ms |
| West to Center | 10.461 km | 803.93 ms | 411.84 ms |

Across these observations:

- Dijkstra explored 291,828 nodes in total.
- A* explored 122,704 nodes in total.
- A* explored approximately 57.9% fewer nodes.
- Mean observed routing time was approximately 1,423 ms for Dijkstra and 1,005 ms for A*.

Both algorithms returned matching route distances in the tested comparisons. These are limited benchmark observations, not a statistically controlled performance study.

### API response observations

Sequential local API measurements used 25 requests per endpoint.

| Endpoint | Median | P95 |
|---|---:|---:|
| Fleet vehicles | 10.01 ms | 13.42 ms |
| Deliveries | 11.47 ms | 14.60 ms |
| Analytics overview | 13.37 ms | 13.82 ms |
| Analytics routes | 10.27 ms | 11.56 ms |
| Analytics stops | 11.80 ms | 12.74 ms |
| Analytics trends | 14.51 ms | 15.08 ms |

A separate concurrency check completed 180 successful HTTP requests across three concurrency levels. Increased contention was observed at concurrency level five. These measurements do not establish a production throughput limit or capacity guarantee.

### Database reliability

The local database verification included:

- Alembic migration state and schema consistency checks.
- SQLite integrity checks.
- Backup and restore validation.
- Schema, index, trigger, view, and row-count comparisons.
- Transaction rollback verification for dispatch assignment operations.

### Docker workflow verification

The local Docker deployment was verified for:

- Backend and frontend container startup.
- Container health checks and application readiness.
- Frontend-to-backend API communication.
- Dhaka location search.
- Dijkstra and A* route computation.
- Delivery creation and dispatch execution.
- Operator stop completion.
- Persistence of completed workflow data after container recreation.

These checks establish that the tested local deployment workflow functioned. They do not establish external production readiness.

## Data attribution

The road network is derived from OpenStreetMap data.

OpenStreetMap data is available under the Open Database License (ODbL). Appropriate attribution should be provided when using or distributing the data:

**© OpenStreetMap contributors**

The Dhaka operating boundary is derived from selected Dhaka North and Dhaka South City Corporation boundary data.

The application requires the road graph and boundary files at their expected locations under `data/`. They are not included in the Docker image or ordinary source-control commits.

## Operational considerations

- The current deployment uses SQLite and one backend worker.
- The road graph and spatial index are cached in backend process memory.
- Additional workers or replicas create separate process-local caches and increase memory requirements.
- Initial graph loading is expensive; the measured cold-load time was approximately 129 seconds in the tested environment.
- The application uses an external geocoding service for location search. Its usage policy and request limits must be respected.
- API performance measurements were collected on a local development environment with a limited dataset and request sample.
- The Compose configuration is a self-hosted deployment baseline, not evidence of external production approval.

## Known limitations

- Route estimates are based on the available road graph, not live traffic.
- The application does not establish physical vehicle arrival through live GPS.
- Dispatch stop timestamps record application workflow events, not independently verified physical events.
- The current database deployment uses SQLite rather than a managed multi-user database service.
- The current deployment does not include TLS termination, a domain, external monitoring, or alerting.
- Scheduled offsite backups and infrastructure-level disaster recovery must be configured separately.
- Performance and concurrency results do not establish production capacity.
- The current deployment has not been validated under sustained real-world fleet traffic.

## Project status

RouteForge has completed implementation and local verification of its core routing, fleet, delivery, dispatch, operator execution, authentication, authorization, database reliability, audit logging, and operational health workflows.

The project has also passed its recorded backend regression suite, frontend production build, and local Docker deployment workflow.

**Current assessment: locally verified deployment candidate.**

This is not a claim of production approval. Real-world deployment would still require infrastructure-specific security review, TLS and domain configuration, external monitoring and alerting, offsite backup automation, recovery procedures, and load testing against expected operational demand.