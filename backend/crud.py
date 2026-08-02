from sqlalchemy.orm import Session
from sqlalchemy import or_, func, case
from typing import Optional, List
from datetime import datetime, timezone
import hashlib

from models import User, Project, ProjectMember, Task, Comment, TaskStatus
from schemas import (
    UserCreate, UserUpdate,
    ProjectCreate, ProjectUpdate,
    TaskCreate, TaskUpdate,
    CommentCreate,
    ProjectMemberAdd,
    TaskFilterParams,
    ProjectStatsOut,
    TaskStatusCount,
)


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────

def _hash_password(password: str) -> str:
    """Simple SHA-256 hash. Replace with bcrypt/passlib in production."""
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(plain: str, hashed: str) -> bool:
    return _hash_password(plain) == hashed


# ──────────────────────────────────────────────
# User CRUD
# ──────────────────────────────────────────────

def get_user(db: Session, user_id: int) -> Optional[User]:
    return db.query(User).filter(User.id == user_id).first()


def get_user_by_username(db: Session, username: str) -> Optional[User]:
    return db.query(User).filter(User.username == username).first()


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email).first()


def get_users(db: Session, skip: int = 0, limit: int = 100) -> List[User]:
    return db.query(User).offset(skip).limit(limit).all()


def create_user(db: Session, payload: UserCreate) -> User:
    user = User(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=_hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update_user(db: Session, user: User, payload: UserUpdate) -> User:
    data = payload.model_dump(exclude_unset=True)
    if "password" in data:
        data["hashed_password"] = _hash_password(data.pop("password"))
    for field, value in data.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


def delete_user(db: Session, user: User) -> None:
    db.delete(user)
    db.commit()


# ──────────────────────────────────────────────
# Project CRUD
# ──────────────────────────────────────────────

def get_project(db: Session, project_id: int) -> Optional[Project]:
    return db.query(Project).filter(Project.id == project_id).first()


def get_projects_for_user(db: Session, user_id: int, skip: int = 0, limit: int = 50) -> List[Project]:
    """Returns projects the user owns or is a member of."""
    return (
        db.query(Project)
        .join(ProjectMember, ProjectMember.project_id == Project.id, isouter=True)
        .filter(
            or_(Project.owner_id == user_id, ProjectMember.user_id == user_id)
        )
        .distinct()
        .offset(skip)
        .limit(limit)
        .all()
    )


def create_project(db: Session, payload: ProjectCreate, owner_id: int) -> Project:
    project = Project(**payload.model_dump(), owner_id=owner_id)
    db.add(project)
    db.flush()  # get project.id before commit

    # Add owner as a member with role 'owner'
    member = ProjectMember(project_id=project.id, user_id=owner_id, role="owner")
    db.add(member)
    db.commit()
    db.refresh(project)
    return project


def update_project(db: Session, project: Project, payload: ProjectUpdate) -> Project:
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    db.commit()
    db.refresh(project)
    return project


def delete_project(db: Session, project: Project) -> None:
    db.delete(project)
    db.commit()


def add_project_member(db: Session, payload: ProjectMemberAdd, project_id: int) -> ProjectMember:
    existing = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project_id, ProjectMember.user_id == payload.user_id)
        .first()
    )
    if existing:
        existing.role = payload.role
        db.commit()
        db.refresh(existing)
        return existing
    member = ProjectMember(project_id=project_id, user_id=payload.user_id, role=payload.role)
    db.add(member)
    db.commit()
    db.refresh(member)
    return member


def remove_project_member(db: Session, project_id: int, user_id: int) -> bool:
    member = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)
        .first()
    )
    if not member:
        return False
    db.delete(member)
    db.commit()
    return True


# ──────────────────────────────────────────────
# Task CRUD
# ──────────────────────────────────────────────

def get_task(db: Session, task_id: int) -> Optional[Task]:
    return db.query(Task).filter(Task.id == task_id).first()


def get_tasks_for_project(
    db: Session,
    project_id: int,
    filters: TaskFilterParams,
) -> tuple[List[Task], int]:
    query = db.query(Task).filter(Task.project_id == project_id)

    if filters.status:
        query = query.filter(Task.status == filters.status)
    if filters.priority:
        query = query.filter(Task.priority == filters.priority)
    if filters.assignee_id:
        query = query.filter(Task.assignee_id == filters.assignee_id)
    if filters.search:
        term = f"%{filters.search}%"
        query = query.filter(
            or_(Task.title.ilike(term), Task.description.ilike(term))
        )

    total = query.count()
    offset = (filters.page - 1) * filters.page_size
    items = (
        query.order_by(Task.priority_score.desc(), Task.created_at.desc())
        .offset(offset)
        .limit(filters.page_size)
        .all()
    )
    return items, total


def create_task(db: Session, payload: TaskCreate, creator_id: int, priority_score: float = 0.0) -> Task:
    task = Task(
        **payload.model_dump(),
        creator_id=creator_id,
        priority_score=priority_score,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def update_task(db: Session, task: Task, payload: TaskUpdate) -> Task:
    data = payload.model_dump(exclude_unset=True)

    # Mark completed_at when status flips to done
    if "status" in data and data["status"] == TaskStatus.done and task.status != TaskStatus.done:
        data["completed_at"] = datetime.now(timezone.utc)

    for field, value in data.items():
        setattr(task, field, value)
    db.commit()
    db.refresh(task)
    return task


def update_task_ai_summary(db: Session, task: Task, summary: str) -> Task:
    task.ai_summary = summary
    db.commit()
    db.refresh(task)
    return task


def update_task_priority_score(db: Session, task: Task, score: float) -> Task:
    task.priority_score = score
    db.commit()
    db.refresh(task)
    return task


def delete_task(db: Session, task: Task) -> None:
    db.delete(task)
    db.commit()


# ──────────────────────────────────────────────
# Project stats  (SQL aggregate — no Python loop)
# ──────────────────────────────────────────────

def get_project_stats(db: Session, project_id: int) -> ProjectStatsOut:
    """
    Returns total task count and a per-status breakdown for a project.

    The aggregation is computed entirely in the database with a single
    GROUP BY query — rows are never fetched into Python before counting.

    SQL produced (simplified):
        SELECT tasks.status, COUNT(tasks.id) AS count
        FROM   tasks
        WHERE  tasks.project_id = :project_id
        GROUP  BY tasks.status
    """
    rows = (
        db.query(Task.status, func.count(Task.id).label("count"))
        .filter(Task.project_id == project_id)
        .group_by(Task.status)
        .all()
    )

    by_status = [TaskStatusCount(status=row.status, count=row.count) for row in rows]
    total = sum(r.count for r in by_status)

    return ProjectStatsOut(
        project_id=project_id,
        total_tasks=total,
        by_status=by_status,
    )


# ──────────────────────────────────────────────
# Comment CRUD
# ──────────────────────────────────────────────

def get_comments_for_task(db: Session, task_id: int) -> List[Comment]:
    return db.query(Comment).filter(Comment.task_id == task_id).order_by(Comment.created_at).all()


def create_comment(db: Session, payload: CommentCreate, task_id: int, author_id: int) -> Comment:
    comment = Comment(content=payload.content, task_id=task_id, author_id=author_id)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return comment


def delete_comment(db: Session, comment: Comment) -> None:
    db.delete(comment)
    db.commit()
