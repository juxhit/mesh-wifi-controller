from fastapi import APIRouter

from mesh.web.routes.apply import router as apply_router
from mesh.web.routes.dashboard import router as dashboard_router
from mesh.web.routes.devices import router as devices_router
from mesh.web.routes.discover import router as discover_router
from mesh.web.routes.events import router as events_router
from mesh.web.routes.groups import router as groups_router
from mesh.web.routes.profiles import router as profiles_router
from mesh.web.routes.settings import router as settings_router

web_router = APIRouter(tags=["web"])
web_router.include_router(dashboard_router)
web_router.include_router(devices_router)
web_router.include_router(discover_router)
web_router.include_router(profiles_router)
web_router.include_router(apply_router)
web_router.include_router(events_router)
web_router.include_router(groups_router)
web_router.include_router(settings_router)
