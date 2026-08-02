"""
routes/projects.py
------------------
Project and member management endpoints:
  GET    /projects                            — list my projects
  POST   /projects                            — create project
  GET    /projects/{project_id}               — project detail
  PATCH  /projects/{project_id}               — update project
  DELETE /projects/{project_id}               — delete project
  GET    /projects/{project_id}/members       — list members
  POST   /projects/{project_id}/members       — add member
  PATCH  /projects/{project_id}/members/{uid} — change member role
  DELETE /projects/{project_id}/members/{uid} — remove member
  GET    /projects/{project_id}/stats         — SQL-aggregated task stats
  GET    /projects/{project_id}/analytics     — cycle-time / velocity
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import algorithms
import crud
from dependencies import (
    get_current_active_user,
    get_db,
    require_project_admin,
    require_project_member,
)
from models import Project, User
from schemas import (
    ProjectCreate,
    ProjectDetail,
    ProjectMemberAdd,
    ProjectMemberOut,
    ProjectOut,
    ProjectStatsOut,
    ProjectUpdate,
)

router = APIRouter(prefix="/projects", tags=["Projects"])


# ──────────────────────────────────────────────
# Project CRUD
# ──────────────────────────────────────────────

@router.get("", response_model=list[ProjectOut], summary="List my projects")
def list_projects(
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Return all projects the authenticated user owns or is a member of."""
    return crud.get_projects_for_user(db, current_user.id, skip=skip, limit=limit)


@router.post("", response_model=ProjectOut, status_code=201, summary="Create project")
def create_project(
    payload: ProjectCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Create a new project. The creator is automatically set as owner."""
    return crud.create_project(db, payload, owner_id=current_user.id)


@router.get("/{project_id}", response_model=ProjectDetail, summary="Get project detail")
def get_project(
    project: Project = Depends(require_project_member),
    db: Session = Depends(get_db),
):
    """Return full project detail including owner info, member count, and task count."""
    detail = ProjectDetail.model_validate(project)
    detail.member_count = len(project.members)
    detail.task_count = len(project.tasks)
    return detail


@router.patch("/{project_id}", response_model=ProjectOut, summary="Update project")
def update_project(
    payload: ProjectUpdate,
    project: Project = Depends(require_project_admin),
    db: Session = Depends(get_db),
):
    """Update project title, description, or active status. Requires admin role."""
    return crud.update_project(db, project, payload)


@router.delete("/{project_id}", status_code=204, summary="Delete project")
def delete_project(
    project: Project = Depends(require_project_admin),
    db: Session = Depends(get_db),
):
    """Permanently delete a project and all its tasks. Requires admin role."""
    crud.delete_project(db, project)


# ──────────────────────────────────────────────
# Members
# ──────────────────────────────────────────────

@router.get("/{project_id}/members", response_model=list[ProjectMemberOut], summary="List members")
def list_members(project: Project = Depends(require_project_member)):
    """Return all members of a project."""
    return project.members


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberOut,
    status_code=201,
    summary="Add member",
)
def add_member(
    payload: ProjectMemberAdd,
    project: Project = Depends(require_project_admin),
    db: Session = Depends(get_db),
):
    """
    Add a user to the project. If the user is already a member their role is updated.
    Requires admin role.
    """
    user = crud.get_user(db, payload.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return crud.add_project_member(db, payload, project.id)


@router.patch(
    "/{project_id}/members/{user_id}",
    response_model=ProjectMemberOut,
    summary="Change member role",
)
def update_member_role(
    user_id: int,
    payload: ProjectMemberAdd,
    project: Project = Depends(require_project_admin),
    db: Session = Depends(get_db),
):
    """Change a member's role (owner / admin / member). Requires admin role."""
    payload.user_id = user_id  # enforce URL param
    user = crud.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return crud.add_project_member(db, payload, project.id)


@router.delete("/{project_id}/members/{user_id}", status_code=204, summary="Remove member")
def remove_member(
    user_id: int,
    project: Project = Depends(require_project_admin),
    db: Session = Depends(get_db),
):
    """Remove a member from the project. Requires admin role."""
    removed = crud.remove_project_member(db, project.id, user_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Member not found")


# ──────────────────────────────────────────────
# Stats  (SQL aggregate — requirement §1.5)
# ──────────────────────────────────────────────

@router.get(
    "/{project_id}/stats",
    response_model=ProjectStatsOut,
    summary="Per-project task statistics",
)
def project_stats(
    project: Project = Depends(require_project_member),
    db: Session = Depends(get_db),   # get_db reused via Depends — satisfies §1.6
):
    """
    Returns the total task count and a per-status breakdown for the project.

    The COUNT + GROUP BY aggregation runs entirely in the database — no rows
    are fetched into Python before counting (satisfies requirement §1.5).

    Uses the shared `get_db` dependency injected via `require_project_member`
    and explicitly here, demonstrating the dependency is reused across multiple
    endpoints (satisfies requirement §1.6).

    HTTP 200 on success; HTTP 404 is raised upstream by `require_project_member`
    if the project does not exist.
    """
    return crud.get_project_stats(db, project.id)


# ──────────────────────────────────────────────
# Analytics
# ──────────────────────────────────────────────

@router.get("/{project_id}/analytics", summary="Project analytics")
def project_analytics(
    project: Project = Depends(require_project_member),
    db: Session = Depends(get_db),
):
    """
    Returns:
    - cycle_time: mean/median/min/max hours from task creation to completion
    - velocity: tasks and hours delivered in the last 7 days
    - workload_suggestions: greedy assignment of unassigned tasks to members
    """
    tasks = project.tasks
    member_ids = [m.user_id for m in project.members]
    return {
        "project_id": project.id,
        "cycle_time": algorithms.compute_cycle_time_stats(tasks),
        "velocity": algorithms.compute_velocity(tasks),
        "workload_suggestions": algorithms.balance_workload(tasks, member_ids),
    }
