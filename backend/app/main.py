from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.sessions import router as sessions_router
from app.core.config import get_settings
from app.db import models
from app.db.database import Base, engine
from app.services.groq_client import GroqService
from app.services.progress import SessionProgressHub
from app.services.web_search import TavilySearchService


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    app.state.groq = GroqService()
    app.state.web_search = TavilySearchService()
    app.state.progress_hub = SessionProgressHub()

    try:
        yield
    finally:
        await app.state.web_search.close()
        await app.state.groq.close()


settings = get_settings()

app = FastAPI(
    title="SYNAPSE API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
)

app.include_router(sessions_router)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "synapse-api"}