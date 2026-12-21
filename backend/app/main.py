from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import asyncio

from . import admin, ai_routes, auth, clients, dashboard, jobs, mail, operators, org, scheduler, sso, tasks, workflow
from .config import settings
from .api import router
from .repo import ensure_indexes
from .tenancy import NoTenantContext


@asynccontextmanager
async def lifespan(app: FastAPI):
    operators.check_config()  # an enabled-but-misconfigured platform dashboard refuses to start
    await ensure_indexes()  # no auto-seed: data belongs to a tenant (see scripts/)
    loop = asyncio.create_task(scheduler.loop()) if settings.scheduler_enabled else None
    yield
    if loop:
        loop.cancel()


app = FastAPI(title="TAG", version="0.5.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(sso.router)
app.include_router(operators.router)  # answers 404 unless PLATFORM_ENABLED
app.include_router(admin.router)
app.include_router(org.router)
app.include_router(jobs.router)
app.include_router(clients.router)
app.include_router(workflow.router)
app.include_router(tasks.router)
app.include_router(dashboard.router)
app.include_router(mail.router)
app.include_router(ai_routes.router)
app.include_router(router)


@app.exception_handler(NoTenantContext)
async def _no_tenant(request: Request, exc: NoTenantContext):
    return JSONResponse({"detail": "Not authenticated"}, status_code=401)  # fail closed, never a 500 with details


@app.get("/health")
async def health():
    return {"ok": True}
