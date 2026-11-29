from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.ai_agent import analyst
from app.api import analytics, auth, billing, superadmin, team
from app.core.db import engine
from app.core.security import jwt_key


@asynccontextmanager
async def lifespan(app: FastAPI):
    jwt_key()
    yield
    await engine.dispose()


app = FastAPI(title="KÓRTEX", description="Claridad en tus datos.", version="0.1.0", lifespan=lifespan)
for router in (auth.router, analytics.router, billing.router, superadmin.router, team.router, analyst.router):
    app.include_router(router, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok"}
