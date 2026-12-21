"""API for recording: same app, but the demo company is treated as a real one so the
Migration screen shows the historical-sales import. Only against the kortex_video copy.
Run from backend: .venv/Scripts/python.exe <this file>"""
import os

import uvicorn

assert os.environ["DATABASE_URL"].endswith("/kortex_video"), "solo contra la copia kortex_video"
from app.models.accounts import Tenant  # noqa: E402

Tenant.is_demo = property(lambda self: False)
uvicorn.run("app.main:app", port=8100)
