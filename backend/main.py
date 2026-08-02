"""
main.py
-------
FastAPI application entry point for TaskFlow.

All route logic lives in routes/:
  routes/users.py      → /users
  routes/projects.py   → /projects
  routes/tasks.py      → /projects/{id}/tasks, /tasks
  routes/quick_add.py  → /quick-add

Auth routes (/auth/register, /auth/login) are defined here
because they depend on no specific resource domain.
"""

import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

import crud
from database import create_tables
from dependencies import create_access_token, get_db
from middleware import RequestLoggingMiddleware, RateLimitMiddleware, add_cors_middleware
from routes import users_router, projects_router, tasks_router, quick_add_router
from schemas import Token, UserCreate, UserOut

load_dotenv()

# ──────────────────────────────────────────────
# Logging
# ──────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger("taskflow")


# ──────────────────────────────────────────────
# App lifecycle
# ──────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting TaskFlow — creating database tables…")
    create_tables()
    logger.info("Database ready.")
    yield
    logger.info("TaskFlow shutting down.")


# ──────────────────────────────────────────────
# Application
# ──────────────────────────────────────────────

app = FastAPI(
    title="TaskFlow API",
    description="AI-powered task management platform",
    version="1.0.0",
    lifespan=lifespan,
)

# ── Middleware (outermost first) ──────────────
add_cors_middleware(app)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(RateLimitMiddleware, max_requests=200, window_seconds=60)

# ── Routers ───────────────────────────────────
app.include_router(users_router)
app.include_router(projects_router)
app.include_router(tasks_router)
app.include_router(quick_add_router)


# ──────────────────────────────────────────────
# Health
# ──────────────────────────────────────────────

@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok"}


# ──────────────────────────────────────────────
# Auth  (kept here — no dedicated resource domain)
# ──────────────────────────────────────────────

@app.post("/auth/register", response_model=UserOut, status_code=201, tags=["Auth"])
def register(payload: UserCreate, db: Session = Depends(get_db)):
    """Register a new user account."""
    if crud.get_user_by_username(db, payload.username):
        raise HTTPException(status_code=400, detail="Username already taken")
    if crud.get_user_by_email(db, payload.email):
        raise HTTPException(status_code=400, detail="Email already registered")
    return crud.create_user(db, payload)


@app.post("/auth/login", response_model=Token, tags=["Auth"])
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """
    Authenticate with username + password (form data).
    Returns a JWT bearer token valid for the configured expiry window.
    """
    user = crud.get_user_by_username(db, form.username)
    if not user or not crud.verify_password(form.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token({"sub": user.username})
    return {"access_token": token, "token_type": "bearer"}


# ──────────────────────────────────────────────
# Dev runner
# ──────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
        reload=True,
    )
