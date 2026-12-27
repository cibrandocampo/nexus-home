"""Application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import health, system
from app.auth.oidc import router as oidc_router
from app.auth.router import router as auth_router
from app.core import scheduler
from app.core.config import ensure_production_ready, get_settings
from app.core.db import get_engine, get_sessionmaker
from app.core.errors import UnhandledErrorMiddleware, register_error_handlers
from app.core.headers import SecurityHeadersMiddleware
from app.core.logging import configure_logging
from app.devices import history, network, poller
from app.devices import push as device_push
from app.devices.network_router import router as network_router
from app.devices.router import events_router
from app.devices.router import router as devices_router
from app.emails import settings as email_settings
from app.emails.router import router as email_settings_router
from app.firmware import updates as firmware_updates
from app.firmware.download import router as firmware_download_router
from app.firmware.limits import UploadLimitMiddleware
from app.firmware.router import router as firmware_router
from app.spa import mount_spa
from app.users.access_router import router as access_router
from app.users.bootstrap import ensure_admin
from app.users.router import router as users_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    async with get_sessionmaker()() as db:
        await ensure_admin(db)
        # An upgrade from SMTP_* in .env, or a fresh dev or e2e database.
        await email_settings.import_from_env(db)
        await network.import_from_env(db)  # SCAN_RANGES and DEVICE_BASE_URL, the first time
    system.mark_started()
    await device_push.instance_id()  # created on the first start, then kept in memory
    await firmware_updates.recover()
    cleanup = scheduler.start()
    collecting = history.start()  # subscribes before the poller publishes
    polling = poller.start()
    yield
    await firmware_updates.stop()  # before the poller: an update releases its device
    await poller.stop(polling)
    await history.stop(collecting)
    await scheduler.stop(cleanup)
    # Close pooled database connections on shutdown.
    await get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    ensure_production_ready(settings)
    configure_logging(settings.log_level)
    # The interactive docs load scripts from a CDN, which the CSP forbids: development only.
    docs = settings.env != "production"
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
        lifespan=lifespan,
        # Behind the HTTPS proxy the app sees http: a slash redirect would send the browser to an
        # http:// URL. API paths are exact instead.
        redirect_slashes=False,
    )
    # The last one added is the outermost: even a 500 carries the security headers.
    app.add_middleware(UploadLimitMiddleware)  # inside: its 413 still gets the headers
    app.add_middleware(UnhandledErrorMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    register_error_handlers(app)
    app.include_router(health.router, prefix="/api")
    app.include_router(system.router, prefix="/api")
    app.include_router(auth_router, prefix="/api")
    app.include_router(oidc_router, prefix="/api")
    app.include_router(users_router, prefix="/api")
    app.include_router(access_router, prefix="/api")
    app.include_router(email_settings_router, prefix="/api")
    app.include_router(network_router, prefix="/api")
    app.include_router(device_push.router, prefix="/api")  # before /devices/{device_pk}
    app.include_router(device_push.through_router)
    app.include_router(devices_router, prefix="/api")
    app.include_router(events_router, prefix="/api")
    app.include_router(firmware_router, prefix="/api")
    app.include_router(firmware_download_router, prefix="/api")
    app.include_router(firmware_updates.router, prefix="/api")
    mount_spa(app, settings.static_dir)
    return app


app = create_app()
