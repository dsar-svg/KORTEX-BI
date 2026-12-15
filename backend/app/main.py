import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.ai_agent import analyst
from app.api import analytics, auth, billing, commissions, deposits, financing, migration, n8n_hooks, operations, purchases, receivables, returns, superadmin, team, treasury
from app.core.config import settings
from app.core.db import engine
from app.core.security import jwt_key
from app.services.exchange_rates import rates_worker
from app.services.notification_service import alert_worker
from app.services.sync_scheduler import sync_worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    jwt_key()
    workers = [asyncio.create_task(sync_worker()), asyncio.create_task(rates_worker())]
    if settings().n8n_webhook_alerts_url:
        workers.append(asyncio.create_task(alert_worker()))
    try:
        yield
    finally:
        for worker in workers:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
        await engine.dispose()


app = FastAPI(title="KÓRTEX", description="Claridad en tus datos.", version="0.1.0", lifespan=lifespan)
for router in (auth.router, analytics.router, billing.router, superadmin.router, team.router, financing.router, deposits.router, operations.stock_router, operations.sales_router, migration.router, receivables.router, purchases.router, treasury.router, returns.router, commissions.router, analyst.router, n8n_hooks.router):
    app.include_router(router, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok"}
