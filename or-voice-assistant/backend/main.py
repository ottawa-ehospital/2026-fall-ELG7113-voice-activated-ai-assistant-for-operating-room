import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

import config
import db
import seed
from routers import case, fhir, health, voice
from services import llm_service, simulator_service

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    if config.RESET_DEMO_ON_START or db.is_empty():
        seed.seed()
        logger.info("Seeded demo case into %s", config.DB_PATH)

    tasks = []
    if config.SIMULATE_LIVE_VITALS:
        tasks.append(asyncio.create_task(simulator_service.run()))
    if config.INTENT_MODE != "rules":
        tasks.append(asyncio.create_task(llm_service.warm_up()))  # first command shouldn't pay model load time
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title=config.APP_NAME, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Every router is mounted under /api so the frontend dev proxy is one rule.
app.include_router(health.router, prefix="/api")
app.include_router(case.router, prefix="/api")
app.include_router(voice.router, prefix="/api")
app.include_router(fhir.router, prefix="/api")

config.IMAGE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/api/images", StaticFiles(directory=config.IMAGE_DIR), name="images")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True, reload_excludes=["data/*", ".venv/*"])
