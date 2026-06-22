import json
from datetime import datetime, timezone

from mesh.db.session import SessionLocal
from mesh.services.apply_service import ApplyService
from mesh.services.discovery_service import DiscoveryService
from mesh.services.job_service import JobService, JobStatus
from mesh.services.sync_service import SyncService


async def _params(job_id: str) -> dict:
    job = await JobService.get_job(job_id)
    return job.get("params", {}) if job else {}


async def _run_discover_impl(job_id: str) -> None:
    params = await _params(job_id)
    await JobService.update_job(job_id, status=JobStatus.running.value)
    exclude = set(params.get("exclude_ips") or [])
    service = DiscoveryService(exclude_ips=exclude)
    found: list[dict] = []
    try:
        async for event in service.scan_streaming(
            scan_mode=params.get("scan_mode", "range"),
            subnet=params.get("subnet", ""),
            custom_subnet=params.get("custom_subnet", ""),
            ip_start=params.get("ip_start", ""),
            ip_end=params.get("ip_end", ""),
        ):
            if event.get("type") == "progress" or event.get("scanned"):
                await JobService.update_job(
                    job_id,
                    scanned=event.get("scanned", 0),
                    total=event.get("total", 0),
                    found=event.get("found", 0),
                    progress=event.get("progress", 0),
                )
            if event.get("device"):
                device_data = event["device"]
                if hasattr(device_data, "model_dump"):
                    item = device_data.model_dump(mode="json")
                else:
                    item = dict(device_data)
                item["already_registered"] = item.get("ip") in exclude
                found.append(item)
                await JobService.publish_event(job_id, {"type": "device", "device": item})
            else:
                await JobService.publish_event(job_id, event)
        await JobService.update_job(
            job_id,
            status=JobStatus.completed.value,
            result=found,
            finished_at=datetime.now(timezone.utc).isoformat(),
        )
        await JobService.publish_event(job_id, {"type": "done", "found": len(found)})
    except Exception as exc:
        await JobService.update_job(
            job_id,
            status=JobStatus.failed.value,
            error=str(exc),
            finished_at=datetime.now(timezone.utc).isoformat(),
        )
        await JobService.publish_event(job_id, {"type": "error", "message": str(exc)})


async def run_discover(ctx, job_id: str) -> None:
    if not await JobService.try_claim(job_id):
        return
    await _run_discover_impl(job_id)


async def run_apply(ctx, job_id: str) -> None:
    params = await _params(job_id)
    await JobService.update_job(job_id, status=JobStatus.running.value)
    db = SessionLocal()
    try:
        results: list[dict] = []
        total = 0
        async for result in ApplyService(db).apply_batch(
            params["profile_id"],
            params.get("device_ids"),
            group_id=params.get("group_id"),
        ):
            total += 1
            item = result.model_dump()
            results.append(item)
            await JobService.update_job(job_id, progress=str(total))
            await JobService.publish_event(job_id, {"type": "device", "result": item})
        await JobService.update_job(
            job_id,
            status=JobStatus.completed.value,
            result=results,
            finished_at=datetime.now(timezone.utc).isoformat(),
        )
        await JobService.publish_event(job_id, {"type": "done", "results": results})
    except Exception as exc:
        await JobService.update_job(
            job_id,
            status=JobStatus.failed.value,
            error=str(exc),
            finished_at=datetime.now(timezone.utc).isoformat(),
        )
        await JobService.publish_event(job_id, {"type": "error", "message": str(exc)})
    finally:
        db.close()


async def run_sync(ctx, job_id: str) -> None:
    await JobService.update_job(job_id, status=JobStatus.running.value)
    db = SessionLocal()
    try:
        count = await SyncService(db).sync_all()
        await JobService.update_job(
            job_id,
            status=JobStatus.completed.value,
            result={"synced": count},
            finished_at=datetime.now(timezone.utc).isoformat(),
        )
        await JobService.publish_event(job_id, {"type": "done", "synced": count})
    except Exception as exc:
        await JobService.update_job(
            job_id,
            status=JobStatus.failed.value,
            error=str(exc),
            finished_at=datetime.now(timezone.utc).isoformat(),
        )
        await JobService.publish_event(job_id, {"type": "error", "message": str(exc)})
    finally:
        db.close()


async def run_sync_cron(ctx) -> None:
    db = SessionLocal()
    try:
        await SyncService(db).sync_all()
    finally:
        db.close()
