import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.ai_agent import analyst
from app.api import analytics, auth, billing, n8n_hooks, superadmin, team
from app.core.config import settings
from app.core.db import engine
from app.core.security import jwt_key
from app.services.notification_service import alert_worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    jwt_key()
    worker = asyncio.create_task(alert_worker()) if settings().n8n_webhook_alerts_url else None
    try:
        yield
    finally:
        if worker:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
        await engine.dispose()


app = FastAPI(title="KÓRTEX", description="Claridad en tus datos.", version="0.1.0", lifespan=lifespan)
for router in (auth.router, analytics.router, billing.router, superadmin.router, team.router, analyst.router, n8n_hooks.router):
    app.include_router(router, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok"}
