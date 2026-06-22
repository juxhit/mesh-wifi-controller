from arq.connections import RedisSettings
from arq.cron import cron

from mesh.config import get_settings
from mesh.worker import tasks

_settings = get_settings()
_interval = max(1, _settings.mesh_sync_interval_seconds)


def _sync_cron_jobs():
    if _interval < 60:
        return [cron(tasks.run_sync_cron, second=set(range(0, 60, _interval)))]
    step = max(1, _interval // 60)
    return [cron(tasks.run_sync_cron, minute=set(range(0, 60, step)), second=0)]


class WorkerSettings:
    functions = [tasks.run_discover, tasks.run_apply, tasks.run_sync]
    redis_settings = RedisSettings.from_dsn(_settings.mesh_redis_url)
    max_jobs = _settings.mesh_worker_concurrency
    cron_jobs = _sync_cron_jobs()


def get_redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(get_settings().mesh_redis_url)
