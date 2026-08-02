"""
routes/quick_add.py
-------------------
AI-powered quick task creation endpoints.

  POST /quick-add/parse        — parse free text → structured task fields (preview, no DB write)
  POST /quick-add/create       — parse free text → create task in one shot
  POST /quick-add/bulk-create  — create multiple tasks from a list of free-text strings
  GET  /quick-add/suggest-priority — suggest priority for a title/description without creating
"""

from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session
from typing import Annotated

import ai_parser
import algorithms
import crud
from dependencies import get_current_active_user, get_db
from models import User
from schemas import TaskCreate, TaskOut

router = APIRouter(prefix="/quick-add", tags=["Quick Add"])


# ──────────────────────────────────────────────
# Parse-only (no DB write — useful for previews)
# ──────────────────────────────────────────────

@router.post("/parse", summary="Parse free-text into task fields (preview)")
def parse_task_preview(
    text: Annotated[str, Body(embed=True, min_length=3, max_length=2000)],
    _: User = Depends(get_current_active_user),
):
    """
    Send a plain-English task description and receive structured fields back.
    Nothing is written to the database — use this to preview before creating.

    Example input:
        "Fix the login page crash on Safari, high priority, due next Friday, ~2h"

    Example output:
        {
          "title": "Fix the login page crash on Safari",
          "description": null,
          "priority": "high",
          "estimated_hours": 2.0,
          "tags": ["login", "safari", "bugfix"]
        }
    """
    return ai_parser.parse_natural_task(text)


# ──────────────────────────────────────────────
# Parse + create in one shot
# ──────────────────────────────────────────────

@router.post("/create", response_model=TaskOut, status_code=201, summary="Quick-create task from text")
def quick_create_task(
    text: Annotated[str, Body(embed=True, min_length=3, max_length=2000)],
    project_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Parse a free-text description with AI and immediately create the task
    in the specified project.

    The AI extracts: title, description, priority, estimated_hours, and tags.
    Priority score is computed automatically.
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Check membership
    from models import ProjectMember
    is_member = (
        db.query(ProjectMember)
        .filter(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == current_user.id,
        )
        .first()
    )
    if not is_member and not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not a member of this project")

    parsed = ai_parser.parse_natural_task(text)

    payload = TaskCreate(
        title=parsed.get("title") or text[:300],
        description=parsed.get("description"),
        priority=parsed.get("priority", "medium"),
        estimated_hours=parsed.get("estimated_hours"),
        tags=",".join(parsed.get("tags", [])) if parsed.get("tags") else None,
        project_id=project_id,
    )
    score = algorithms.compute_priority_score(
        priority=payload.priority,
        due_date=payload.due_date,
        estimated_hours=payload.estimated_hours,
    )
    return crud.create_task(db, payload, creator_id=current_user.id, priority_score=score)


# ──────────────────────────────────────────────
# Bulk quick-create
# ──────────────────────────────────────────────

@router.post(
    "/bulk-create",
    response_model=list[TaskOut],
    status_code=201,
    summary="Bulk quick-create tasks from a list of text descriptions",
)
def bulk_quick_create(
    texts: Annotated[list[str], Body(embed=True, min_length=1, max_length=20)],
    project_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Create multiple tasks at once by providing a list of free-text descriptions.
    Each item is independently parsed by AI.
    Maximum 20 items per request.

    Returns a list of created TaskOut objects in the same order as the input.
    """
    if len(texts) > 20:
        raise HTTPException(status_code=422, detail="Maximum 20 tasks per bulk request")

    project = crud.get_project(db, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    from models import ProjectMember
    is_member = (
        db.query(ProjectMember)
        .filter(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == current_user.id,
        )
        .first()
    )
    if not is_member and not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not a member of this project")

    created_tasks = []
    for text in texts:
        text = text.strip()
        if not text:
            continue
        try:
            parsed = ai_parser.parse_natural_task(text)
        except Exception:
            # Fall back to raw text as title if AI fails
            parsed = {"title": text[:300], "priority": "medium"}

        payload = TaskCreate(
            title=parsed.get("title") or text[:300],
            description=parsed.get("description"),
            priority=parsed.get("priority", "medium"),
            estimated_hours=parsed.get("estimated_hours"),
            tags=",".join(parsed.get("tags", [])) if parsed.get("tags") else None,
            project_id=project_id,
        )
        score = algorithms.compute_priority_score(
            priority=payload.priority,
            due_date=payload.due_date,
            estimated_hours=payload.estimated_hours,
        )
        task = crud.create_task(db, payload, creator_id=current_user.id, priority_score=score)
        created_tasks.append(task)

    return created_tasks


# ──────────────────────────────────────────────
# Priority suggestion (no task created)
# ──────────────────────────────────────────────

@router.get("/suggest-priority", summary="AI: suggest priority for a task title")
def suggest_priority(
    title: str,
    description: str = "",
    _: User = Depends(get_current_active_user),
):
    """
    Given a task title (and optional description), return an AI-recommended
    priority level: low | medium | high | urgent.

    No task is created.
    """
    priority = ai_parser.suggest_priority(title, description or None)
    score = algorithms.compute_priority_score(priority=priority)  # type: ignore[arg-type]
    return {
        "suggested_priority": priority,
        "estimated_score": score,
    }
