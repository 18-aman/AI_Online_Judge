from fastapi import FastAPI, Depends
from app.core.config import settings
from app.core.limits import quota
from app.api.interview import router as interview_router
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    dependencies=[Depends(quota)],
    openapi_url=None if settings.HARDENED else '/openapi.json',
    title="AI-Powered Online Judge API",
    description="Backend API for the Online Judge & Intelligent Coding Platform",
    version="1.0.0",
)

# Configure CORS for frontend access
origins = [
    "http://localhost:5173", # Vite dev server
    "http://localhost:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=[] if settings.HARDENED else origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from app.api.practice import router as practice_router
from app.api.live import router as live_router
app.include_router(practice_router, tags=["Practice"])
app.include_router(live_router, tags=["Practice"])

from app.api.auth import router as auth_router
from app.api.problems import router as problems_router
from app.api.admin import router as admin_router
from app.api.leaderboard import router as leaderboard_router
from app.api.recommendations import router as recommendations_router
from app.api.users import router as users_router

app.include_router(interview_router)
app.include_router(auth_router, prefix="/auth", tags=["auth"])
app.include_router(problems_router, prefix="/problems", tags=["problems"])
app.include_router(admin_router, prefix="/admin", tags=["admin"])
from app.api.contest_admin import router as contest_admin_router
app.include_router(contest_admin_router, prefix="/admin", tags=["admin"])
app.include_router(leaderboard_router, prefix="/leaderboard", tags=["leaderboard"])
app.include_router(recommendations_router, prefix="/recommendations", tags=["recommendations"])
app.include_router(users_router, prefix="/users", tags=["users"])

@app.get("/health")
def health_check():
    return {"status": "ok", "message": "API is running"}


from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.core.database import get_db


@app.get("/ready")
def readiness_check(db: Session = Depends(get_db)):
    """503 until PostgreSQL, Redis, a worker and the dispatcher are all available."""
    from app.services.monitor import readiness
    checks = readiness(db)
    ready = all(checks.values())
    return JSONResponse({"ready": ready, "checks": checks}, status_code=200 if ready else 503)
