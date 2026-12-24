from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import admin, auth, mail, operators, sso
from .config import settings
from .repo import ensure_indexes
from .tenancy import NoTenantContext


@asynccontextmanager
async def lifespan(app: FastAPI):
    operators.check_config()  # an enabled-but-misconfigured platform dashboard refuses to start
    await ensure_indexes()  # no auto-seed: data belongs to a tenant (see scripts/)
    yield


app = FastAPI(title="TAG", version="0.6.0", lifespan=lifespan)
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
app.include_router(mail.router)


@app.exception_handler(NoTenantContext)
async def _no_tenant(request: Request, exc: NoTenantContext):
    return JSONResponse({"detail": "Not authenticated"}, status_code=401)  # fail closed, never a 500 with details


@app.get("/health")
async def health():
    return {"ok": True}
