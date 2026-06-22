# Mesh Wi-Fi Controller

Multi-vendor **homelab Wi-Fi controller**: one web panel to manage access points from different vendors, apply unified Wi-Fi profiles, discover devices on the LAN, and monitor clients.

> **Not** a replacement for vendor mesh (Keenetic Mesh, AiMesh, etc.). Mesh orchestrates configuration and monitoring over HTTP/API; it does not control L2 roaming.

## Features

- **Web UI** — dashboard (APs + clients), devices, discovery, profiles, apply, groups, settings
- **11 vendors** — TP-Link, ASUS, Keenetic, Xiaomi, Huawei, Honor, MikroTik, Tenda, Cudy, Cisco, D-Link
- **Plugin adapters** — `[project.entry-points."mesh.adapters"]` in `pyproject.toml`
- **Background jobs** — discovery, batch apply, periodic sync via **Redis + ARQ** (SSE progress)
- **Device Inspector** — read-only Wi-Fi config + diff vs profile
- **Parallel sync** — circuit breaker for failing devices, inspector config cache
- **REST API** — devices, profiles, groups, jobs, config export/import

### Adapter capabilities (typical)

| Vendor   | Monitor | Apply | Clients | Inspector | Guest |
|----------|---------|-------|---------|-----------|-------|
| MikroTik | ✓       | ✓     | ✓       | ✓         | ✓     |
| Keenetic | ✓       | ✓     | ✓       | ✓         | ✓     |
| ASUS     | ✓       | ✓     | ✓       | ✓         | —     |
| OpenWrt  | ✓       | —     | —       | —         | —     |
| TP-Link / D-Link | ✓ | —   | —       | —         | —     |

## Quick start

### Docker (recommended)

```bash
cp .env.example .env
# Edit MESH_SECRET_KEY and optional MESH_PANEL_PASSWORD

docker compose up -d --build
```

Open http://127.0.0.1:8000

Services: `mesh` (API), `mesh-worker` (ARQ), `redis`.

### Local development

Requirements: **Python 3.11+**, **Redis**

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install -e ".[dev]"

cp .env.example .env
# Generate MESH_SECRET_KEY (see .env.example)

# Terminal 1 — Redis (or Docker: docker run -d -p 6379:6379 redis:7-alpine)
uvicorn mesh.main:app --reload

# Terminal 2 — worker
arq mesh.worker.main.WorkerSettings
```

### Tests

```bash
pytest -q
```

Uses `MESH_TESTING=true` (in-memory Redis, inline jobs). No external Redis required.

## Configuration

All settings use env prefix `MESH_`. See [`.env.example`](.env.example).

| Variable | Description |
|----------|-------------|
| `MESH_SECRET_KEY` | Fernet key for passwords in DB (required) |
| `MESH_PANEL_PASSWORD` | Web login; empty = auth disabled |
| `MESH_API_TOKEN` | Optional Bearer token for `/api/*` |
| `MESH_REDIS_URL` | Redis for jobs (default `redis://127.0.0.1:6379/0`) |
| `MESH_SYNC_INTERVAL_SECONDS` | ARQ cron sync interval (default 30) |
| `MESH_DISCOVERY_*` | Scan timeouts, ports, concurrency |

Health: `GET /health`, `GET /health/ready` (DB + Redis).

## Discovery

Scan by **IP range** in the UI (`/discover`). Example: `192.168.1.1` — `254`.

In Docker, the container often cannot see your LAN — use **host network on Linux** or run uvicorn locally:

```bash
docker compose -f docker-compose.yml -f docker-compose.host.yml up -d --build
```

## Architecture

```
Browser → FastAPI (mesh) → enqueue → Redis → ARQ Worker
                ↓                              ↓
            SQLite                         Adapters → Routers
                ↓
         SSE /api/jobs/{id}/events
```

Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

## Project layout

```
mesh/
  adapters/     # Vendor plugins (MikroTik, Keenetic, …)
  api/          # REST routers
  web/          # Jinja2 UI + static
  services/     # Business logic
  worker/       # ARQ tasks
  db/           # SQLAlchemy models + Alembic
tests/
docs/
```

## API (selected)

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/jobs/discover` | Enqueue LAN scan |
| POST | `/api/jobs/apply` | Enqueue profile apply |
| GET | `/api/jobs/{id}/events` | SSE job progress |
| GET | `/api/devices` | List devices |
| GET | `/api/config/export` | Backup JSON |

Web UI routes are under `/`, `/devices`, `/discover`, `/apply`, etc.

## Security notes

- Do **not** commit `.env` or `mesh.db`
- Use a strong `MESH_SECRET_KEY` and panel password in production
- Router credentials are encrypted at rest (Fernet)
- Intended for **trusted homelab networks**; use HTTPS reverse proxy if exposed

## License

MIT — see [LICENSE](LICENSE).
