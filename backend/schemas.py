from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, List, Literal
from datetime import datetime
from models import PriorityLevel, TaskStatus

# ──────────────────────────────────────────────
# Priority — the three values the DB column stores.
# Pydantic uses this type on TaskCreate / TaskUpdate so the 422
# is raised before we ever touch the database.
# ──────────────────────────────────────────────
DbPriority = Literal["low", "medium", "high"]


# ──────────────────────────────────────────────
# Auth / Token
# ──────────────────────────────────────────────

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    username: Optional[str] = None


# ──────────────────────────────────────────────
# User
# ──────────────────────────────────────────────

class UserBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    full_name: Optional[str] = Field(None, max_length=100)


class UserCreate(UserBase):
    password: str = Field(..., min_length=6)


class UserUpdate(BaseModel):
    full_name: Optional[str] = Field(None, max_length=100)
    email: Optional[EmailStr] = None
    password: Optional[str] = Field(None, min_length=6)


class UserOut(UserBase):
    id: int
    is_active: bool
    is_superuser: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Project
# ──────────────────────────────────────────────

class ProjectBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = None


class ProjectCreate(ProjectBase):
    pass


class ProjectUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    is_active: Optional[bool] = None


class ProjectOut(ProjectBase):
    id: int
    is_active: bool
    owner_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class ProjectDetail(ProjectOut):
    owner: UserOut
    member_count: int = 0
    task_count: int = 0


# ──────────────────────────────────────────────
# Project Member
# ──────────────────────────────────────────────

class ProjectMemberAdd(BaseModel):
    user_id: int
    role: str = Field("member", pattern="^(owner|admin|member)$")


class ProjectMemberOut(BaseModel):
    id: int
    project_id: int
    user_id: int
    role: str
    joined_at: datetime
    user: UserOut

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# Task
# ──────────────────────────────────────────────

class TaskBase(BaseModel):
    # Field constraint: non-empty after stripping whitespace (max 300 chars).
    title: str = Field(..., min_length=1, max_length=300)
    description: Optional[str] = None

    # Priority restricted to the three values the DB column stores.
    # Sending "urgent" or any other value raises HTTP 422 automatically.
    priority: DbPriority = "medium"

    # Stored as plain text — accepts ISO dates ("2025-08-15") and
    # natural-language phrases ("next friday") equally.
    due_date: Optional[str] = Field(None, max_length=100)

    estimated_hours: Optional[float] = Field(None, ge=0)
    tags: Optional[str] = None
    assignee_id: Optional[int] = None
    parent_task_id: Optional[int] = None

    # ── Custom validator: reject a title that is blank after trimming ──
    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("title must not be blank or whitespace only")
        return v.strip()

    # ── Custom validator: normalise due_date whitespace ──
    @field_validator("due_date", mode="before")
    @classmethod
    def due_date_strip(cls, v):
        if v is None:
            return v
        stripped = str(v).strip()
        if not stripped:
            return None
        return stripped


class TaskCreate(TaskBase):
    project_id: int


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=300)
    description: Optional[str] = None
    status: Optional[TaskStatus] = None
    priority: Optional[DbPriority] = None
    due_date: Optional[str] = Field(None, max_length=100)
    estimated_hours: Optional[float] = Field(None, ge=0)
    actual_hours: Optional[float] = Field(None, ge=0)
    tags: Optional[str] = None
    assignee_id: Optional[int] = None

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, v):
        if v is not None and not v.strip():
            raise ValueError("title must not be blank or whitespace only")
        return v.strip() if v else v

    @field_validator("due_date", mode="before")
    @classmethod
    def due_date_strip(cls, v):
        if v is None:
            return v
        stripped = str(v).strip()
        return stripped if stripped else None


class TaskOut(TaskBase):
    id: int
    status: TaskStatus
    priority_score: float
    project_id: int
    creator_id: int
    ai_summary: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class TaskDetail(TaskOut):
    creator: UserOut
    assignee: Optional[UserOut] = None
    subtask_count: int = 0
    comment_count: int = 0


# ──────────────────────────────────────────────
# Project stats (returned by GET /projects/{id}/stats)
# ──────────────────────────────────────────────

class TaskStatusCount(BaseModel):
    status: str
    count: int


class ProjectStatsOut(BaseModel):
    project_id: int
    total_tasks: int
    by_status: List[TaskStatusCount]


# ──────────────────────────────────────────────
# Comment
# ──────────────────────────────────────────────

class CommentCreate(BaseModel):
    content: str = Field(..., min_length=1)


class CommentOut(BaseModel):
    id: int
    content: str
    task_id: int
    author_id: int
    author: UserOut
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────
# AI / Misc
# ──────────────────────────────────────────────

class AISummaryRequest(BaseModel):
    task_id: int


class AISummaryResponse(BaseModel):
    task_id: int
    summary: str


class PaginatedResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List


class TaskFilterParams(BaseModel):
    status: Optional[TaskStatus] = None
    priority: Optional[DbPriority] = None
    assignee_id: Optional[int] = None
    search: Optional[str] = None
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
