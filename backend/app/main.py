from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import init_db
from .api.packages import router as packages_router
from .api.resolve import router as resolve_router
from .api.analysis import router as analysis_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Private Package Manager",
    description="Package registry with PubGrub-based version solver",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(packages_router)
app.include_router(resolve_router)
app.include_router(analysis_router)


@app.get("/api/health")
def health_check():
    return {"status": "ok"}
