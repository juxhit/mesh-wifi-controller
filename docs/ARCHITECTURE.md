# Architecture

## Components

| Component | Role |
|-----------|------|
| **FastAPI (`mesh.main`)** | HTTP API + Jinja2 web UI, session auth |
| **SQLite** | Devices, profiles, groups, events, device state |
| **Redis** | Job state, SSE event streams, circuit breaker counters |
| **ARQ worker** | `run_discover`, `run_apply`, `run_sync`, cron sync |
| **Adapters** | Per-vendor HTTP/API clients |

If Redis is unavailable at enqueue time, or the worker does not pick up a job within ~1s, the API process runs the job **inline** (fallback for homelab without worker).

## Request flows

### Discovery

1. `POST /discover` → `JobService.enqueue(discover)` → redirect `/discover/{job_id}`
2. Worker runs `DiscoveryService.scan_streaming()` over IP range
3. Progress + devices via SSE `GET /api/jobs/{id}/events`
4. User adds device → `POST /devices` → immediate `sync_device`

### Apply profile

1. Preview on `/apply/preview` (dry-run, preflight rules)
2. `POST /apply` → ARQ job → SSE results on apply page
3. `ApplyService.apply_batch()` per device with concurrency limit

### Periodic sync

- ARQ cron in `mesh.worker.main` every `MESH_SYNC_INTERVAL_SECONDS`
- `SyncService.sync_all()` — parallel with semaphore + circuit breaker
- Updates online, SSID, drift, client count, model

## Adapter model

```python
class DeviceAdapter:
    capabilities: set[str]  # monitor, apply, clients, inspector, guest
    async def test_connection() -> bool
    async def get_wireless_status() -> WirelessStatus
    async def apply_profile(profile) -> ApplyResult
    async def list_clients() -> list[ClientInfo]
```

Registration:

1. Entry points `mesh.adapters` in `pyproject.toml`
2. Fallback `mesh.catalog.resolve_adapter_class(vendor, firmware)`

## Database migrations

- Alembic baseline: `mesh/db/alembic/versions/`
- `init_db()` on startup runs `alembic upgrade head` + legacy SQLite patches

## What Mesh does **not** do

- **Client roaming / steering** — clients choose AP; no 802.11k/v orchestration across vendors
- **Mesh backhaul** — no link between APs; use vendor mesh for that
- **Real-time** — sync interval 15–30s in UI; not a live NMS

## Extending

1. Subclass `DeviceAdapter` in `mesh/adapters/`
2. Register entry point in `pyproject.toml`
3. Set `capabilities` for UI feature gating
4. Add tests under `tests/`

Optional: `playwright` extra for future browser-based adapters (TP-Link/D-Link experimental).
