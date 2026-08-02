"""
routes/tasks.py
---------------
Task and comment endpoints.

Status codes used (requirement §1.4):
  201  — successful resource creation  (POST create task/subtask/comment)
  200  — successful read or update     (GET list/detail, PATCH update)
  204  — successful delete with no body
  404  — resource not found            (raised by get_task_or_404 dependency)
  422  — request body fails Pydantic validation (raised automatically by FastAPI)

  GET    /projects/{project_id}/tasks         — list tasks (200)
  POST   /projects/{project_id}/tasks         — create task (201)
  GET    /tasks/{task_id}                     — task detail (200 / 404)
  PATCH  /tasks/{task_id}                     — update task (200 / 404 / 422)
  DELETE /tasks/{task_id}                     — delete task (204 / 404)

  POST   /tasks/{task_id}/summarise           — AI: generate summary (200 / 404)
  GET    /tasks/{task_id}/subtasks/suggest    — AI: suggest subtasks (200 / 404)
  POST   /tasks/{task_id}/subtasks            — create a subtask (201 / 404)
  GET    /tasks/{task_id}/priority-explanation — AI: explain score (200 / 404)

  GET    /tasks/{task_id}/comments            — list comments (200 / 404)
  POST   /tasks/{task_id}/comments            — add comment (201 / 404)
  DELETE /tasks/{task_id}/comments/{cid}      — delete comment (204 / 404)
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

import ai_parser
import algorithms
import crud
from dependencies import (
    get_current_active_user,
    get_db,
    get_task_or_404,
    require_project_member,
)
from models import Comment, Project, Task, User
from schemas import (
    AISummaryResponse,
    CommentCreate,
    CommentOut,
    PaginatedResponse,
    TaskCreate,
    TaskDetail,
    TaskFilterParams,
    TaskOut,
    TaskUpdate,
)

router = APIRouter(tags=["Tasks"])


# ──────────────────────────────────────────────
# Project-scoped task listing & creation
# ──────────────────────────────────────────────

@router.get(
    "/projects/{project_id}/tasks",
    response_model=PaginatedResponse,
    status_code=status.HTTP_200_OK,      # explicit 200
    summary="List tasks in a project",
)
def list_tasks(
    project: Project = Depends(require_project_member),  # 404 if project missing
    filters: TaskFilterParams = Depends(),               # 422 if filter params invalid
    db: Session = Depends(get_db),                       # shared DB dep (§1.6)
):
    """
    Return paginated tasks for a project (HTTP 200).
    Supports filtering by status, priority, assignee, and free-text search.
    Results are ordered by priority_score (desc) then creation date (desc).
    Raises HTTP 404 if the project does not exist (via require_project_member).
    Raises HTTP 422 if query-param types are invalid (automatic Pydantic validation).
    """
    items, total = crud.get_tasks_for_project(db, project.id, filters)
    return PaginatedResponse(
        total=total,
        page=filters.page,
        page_size=filters.page_size,
        items=[TaskOut.model_validate(t) for t in items],
    )


@router.post(
    "/projects/{project_id}/tasks",
    response_model=TaskOut,
    status_code=status.HTTP_201_CREATED,  # 201 on creation
    summary="Create task",
)
def create_task(
    payload: TaskCreate,                               # 422 if body invalid
    project: Project = Depends(require_project_member),  # 404 if project missing
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),                     # shared DB dep (§1.6)
):
    """
    Create a new task inside a project (HTTP 201).
    Priority score is automatically computed from priority level, due date, and estimate.
    Raises HTTP 422 if the request body fails validation (blank title, invalid priority, etc.).
    Raises HTTP 404 if the project does not exist.
    """
    score = algorithms.compute_priority_score(
        priority=payload.priority,
        due_date=None,           # due_date is now plain text — no datetime math
        estimated_hours=payload.estimated_hours,
    )
    return crud.create_task(db, payload, creator_id=current_user.id, priority_score=score)


# ──────────────────────────────────────────────
# Single-task CRUD
# ──────────────────────────────────────────────

@router.get(
    "/tasks/{task_id}",
    response_model=TaskDetail,
    status_code=status.HTTP_200_OK,       # explicit 200
    summary="Get task detail",
)
def get_task(
    task: Task = Depends(get_task_or_404),   # 404 if task missing
    _: User = Depends(get_current_active_user),
):
    """
    Return full task detail (HTTP 200).
    Raises HTTP 404 if the task does not exist (via get_task_or_404).
    """
    detail = TaskDetail.model_validate(task)
    detail.subtask_count = len(task.subtasks)
    detail.comment_count = len(task.comments)
    return detail


@router.patch(
    "/tasks/{task_id}",
    response_model=TaskOut,
    status_code=status.HTTP_200_OK,       # explicit 200
    summary="Update task",
)
def update_task(
    payload: TaskUpdate,                   # 422 if body invalid
    task: Task = Depends(get_task_or_404), # 404 if task missing
    _: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Partially update a task (HTTP 200).
    Raises HTTP 404 if the task does not exist.
    Raises HTTP 422 if the request body fails validation (blank title, etc.).
    Recomputes priority score when priority or estimated_hours change.
    Setting status to 'done' automatically records completed_at.
    """
    updated = crud.update_task(db, task, payload)
    if payload.priority or payload.estimated_hours is not None:
        new_score = algorithms.compute_priority_score(
            priority=updated.priority,
            due_date=None,
            estimated_hours=updated.estimated_hours,
        )
        updated = crud.update_task_priority_score(db, updated, new_score)
    return updated


@router.delete(
    "/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,  # 204 — no body on delete
    summary="Delete task",
)
def delete_task(
    task: Task = Depends(get_task_or_404),   # 404 if task missing
    _: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Permanently delete a task and all its subtasks and comments (HTTP 204).
    Raises HTTP 404 if the task does not exist.
    """
    crud.delete_task(db, task)


# ──────────────────────────────────────────────
# Subtasks
# ──────────────────────────────────────────────

@router.get(
    "/tasks/{task_id}/subtasks/suggest",
    response_model=list[str],
    status_code=status.HTTP_200_OK,
    summary="AI: suggest subtasks",
)
def suggest_subtasks(
    task: Task = Depends(get_task_or_404),
    _: User = Depends(get_current_active_user),
    max_subtasks: int = 5,
):
    """AI-generate up to `max_subtasks` actionable subtask titles (HTTP 200)."""
    return ai_parser.generate_subtasks(task.title, task.description, max_subtasks=max_subtasks)


@router.post(
    "/tasks/{task_id}/subtasks",
    response_model=TaskOut,
    status_code=status.HTTP_201_CREATED,   # 201 on creation
    summary="Create subtask",
)
def create_subtask(
    payload: TaskCreate,                   # 422 if body invalid
    task: Task = Depends(get_task_or_404), # 404 if parent missing
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Create a child task linked to an existing parent task (HTTP 201).
    The project_id in the payload must match the parent task's project.
    """
    if payload.project_id != task.project_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Subtask must belong to the same project as its parent",
        )
    payload_dict = payload.model_dump()
    payload_dict["parent_task_id"] = task.id
    child_payload = TaskCreate(**payload_dict)
    score = algorithms.compute_priority_score(
        priority=child_payload.priority,
        due_date=None,
        estimated_hours=child_payload.estimated_hours,
    )
    return crud.create_task(db, child_payload, creator_id=current_user.id, priority_score=score)


# ──────────────────────────────────────────────
# AI features
# ──────────────────────────────────────────────

@router.post(
    "/tasks/{task_id}/summarise",
    response_model=AISummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="AI: summarise task",
)
def summarise_task(
    task: Task = Depends(get_task_or_404),
    _: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Generate and persist an AI summary for the task (HTTP 200).
    Uses title, description, and recent comments as context.
    Raises HTTP 404 if the task does not exist.
    """
    comment_texts = [c.content for c in task.comments]
    summary = ai_parser.summarise_task(task.title, task.description, comment_texts)
    crud.update_task_ai_summary(db, task, summary)
    return AISummaryResponse(task_id=task.id, summary=summary)


@router.get(
    "/tasks/{task_id}/priority-explanation",
    status_code=status.HTTP_200_OK,
    summary="AI: explain priority score",
)
def explain_priority(
    task: Task = Depends(get_task_or_404),
    _: User = Depends(get_current_active_user),
):
    """Return a plain-English explanation of the task's priority score (HTTP 200)."""
    # due_date is now a plain string — pass it directly, no .isoformat() needed.
    explanation = ai_parser.explain_priority_score(
        score=task.priority_score,
        priority=task.priority,
        due_date_str=task.due_date,  # already a string or None
    )
    return {"task_id": task.id, "priority_score": task.priority_score, "explanation": explanation}


# ──────────────────────────────────────────────
# Comments
# ──────────────────────────────────────────────

@router.get(
    "/tasks/{task_id}/comments",
    response_model=list[CommentOut],
    status_code=status.HTTP_200_OK,
    summary="List comments",
)
def list_comments(
    task: Task = Depends(get_task_or_404),
    _: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Return all comments for a task ordered by creation time (HTTP 200)."""
    return crud.get_comments_for_task(db, task.id)


@router.post(
    "/tasks/{task_id}/comments",
    response_model=CommentOut,
    status_code=status.HTTP_201_CREATED,   # 201 on creation
    summary="Add comment",
)
def add_comment(
    payload: CommentCreate,                # 422 if body invalid
    task: Task = Depends(get_task_or_404), # 404 if task missing
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Add a comment to a task (HTTP 201)."""
    return crud.create_comment(db, payload, task_id=task.id, author_id=current_user.id)


@router.delete(
    "/tasks/{task_id}/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,  # 204 — no body on delete
    summary="Delete comment",
)
def delete_comment(
    comment_id: int,
    task: Task = Depends(get_task_or_404),   # 404 if task missing
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Delete a comment (HTTP 204).
    Raises HTTP 404 if the comment does not exist on this task.
    Raises HTTP 403 if the caller is not the comment author or a superuser.
    """
    comment = (
        db.query(Comment)
        .filter(Comment.id == comment_id, Comment.task_id == task.id)
        .first()
    )
    if not comment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found")
    if comment.author_id != current_user.id and not current_user.is_superuser:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Cannot delete another user's comment")
    crud.delete_comment(db, comment)
