from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import router
from .repo import ensure_indexes
from .seed import seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ensure_indexes()
    await seed()
    yield


app = FastAPI(title="TAG", version="0.5.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


@app.get("/health")
async def health():
    return {"ok": True}
