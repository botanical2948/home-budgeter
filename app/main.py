import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import settings
from .backup import daily_backup, pre_upgrade_backup, sqlite_path
from .db import make_engine, pending_upgrade, run_migrations
from .routes import dashboard, debts, goals, people, pots, updates
from .security import SameOriginMiddleware

log = logging.getLogger(__name__)


async def _backup_timer(path: Path, interval: float) -> None:
    """While the app runs, make sure each new day gets its backup."""
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(daily_backup, path)
        except Exception:
            log.exception("Scheduled backup failed")


def create_app(
    db_url: str | None = None,
    *,
    backup: bool | None = None,
    allowed_hosts: list[str] | None = None,
) -> FastAPI:
    url = db_url or settings.db_url()
    do_backup = settings.backups_enabled() if backup is None else backup
    engine = make_engine(url)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        path = sqlite_path(url)
        timer = None
        if do_backup and path and path.exists():
            # An upgrade is about to change the database: keep a copy of how it was first.
            # If this fails the app refuses to start rather than upgrade without a safety net.
            pending = pending_upgrade(engine)
            if pending and pending[0] is not None:
                pre_upgrade_backup(path, *pending)
            try:
                daily_backup(path)
            except Exception:
                log.exception("Daily backup failed")
        if do_backup and path:
            timer = asyncio.create_task(_backup_timer(path, settings.backup_check_seconds()))
        run_migrations(engine)
        yield
        if timer:
            timer.cancel()
            with suppress(asyncio.CancelledError):
                await timer
        engine.dispose()

    app = FastAPI(title="Home Budgeter", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.SessionLocal = sessionmaker(engine, expire_on_commit=False)
    app.mount(
        "/static", StaticFiles(directory=Path(__file__).resolve().parent / "static"), name="static"
    )
    for module in (dashboard, goals, pots, debts, people, updates):
        app.include_router(module.router)
    # See security.py. Added last so the host check runs first.
    app.add_middleware(SameOriginMiddleware)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=allowed_hosts or settings.allowed_hosts()
    )
    return app
