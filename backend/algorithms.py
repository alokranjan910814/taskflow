"""
algorithms.py
-------------
Business-logic algorithms for TaskFlow:

  - Priority scoring  : computes a numeric urgency score for a task
  - Task sorting      : sorts a list of tasks by computed score
  - Workload balancing: assigns tasks evenly across team members
  - Cycle-time stats  : basic statistics over completed tasks
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional, Sequence

from models import PriorityLevel, Task, TaskStatus


# ──────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────

PRIORITY_WEIGHTS: dict[PriorityLevel, float] = {
    PriorityLevel.low: 1.0,
    PriorityLevel.medium: 2.0,
    PriorityLevel.high: 4.0,
    PriorityLevel.urgent: 8.0,
}

# How many days before the due date urgency starts rising
URGENCY_HORIZON_DAYS = 7


# ──────────────────────────────────────────────
# Priority scoring
# ──────────────────────────────────────────────

def compute_priority_score(
    priority: PriorityLevel,
    due_date: Optional[datetime] = None,
    estimated_hours: Optional[float] = None,
    is_blocked: bool = False,
) -> float:
    """
    Returns a float score (higher = more urgent).

    Formula components:
      base_score     = PRIORITY_WEIGHTS[priority]
      urgency_boost  = sigmoid-like decay as due_date approaches / passes
      size_penalty   = slight reduction for very large tasks (to surface quick wins)
      blocked_penalty= halve the score when a task is blocked (no action possible)
    """
    base_score = PRIORITY_WEIGHTS.get(priority, 2.0)

    # ── Urgency boost from due date ──────────────
    urgency_boost = 0.0
    if due_date is not None:
        now = datetime.now(timezone.utc)
        # Normalise tz-naive due dates
        if due_date.tzinfo is None:
            due_date = due_date.replace(tzinfo=timezone.utc)
        days_left = (due_date - now).total_seconds() / 86_400

        if days_left < 0:
            # Overdue — strong penalty on score to surface it at top
            urgency_boost = base_score * 2.0
        elif days_left <= URGENCY_HORIZON_DAYS:
            # Exponential ramp as deadline closes in
            urgency_boost = base_score * math.exp(-days_left / URGENCY_HORIZON_DAYS * 3)

    # ── Size penalty ────────────────────────────
    size_penalty = 0.0
    if estimated_hours and estimated_hours > 0:
        # Smoothly penalise tasks > 8 hours
        size_penalty = math.log1p(max(0.0, estimated_hours - 8)) * 0.1

    raw_score = base_score + urgency_boost - size_penalty

    # ── Blocked penalty ─────────────────────────
    if is_blocked:
        raw_score *= 0.5

    return round(max(raw_score, 0.0), 4)


def recompute_scores_for_tasks(tasks: Sequence[Task]) -> dict[int, float]:
    """
    Returns a mapping of {task_id: new_score} for a list of tasks.
    Does NOT write to the DB — caller is responsible for persistence.
    """
    return {
        task.id: compute_priority_score(
            priority=task.priority,
            due_date=task.due_date,
            estimated_hours=task.estimated_hours,
        )
        for task in tasks
    }


# ──────────────────────────────────────────────
# Sorting
# ──────────────────────────────────────────────

def sort_tasks_by_priority(tasks: list[Task]) -> list[Task]:
    """Returns tasks sorted by priority_score descending, then creation time ascending."""
    return sorted(tasks, key=lambda t: (-t.priority_score, t.created_at))


# ──────────────────────────────────────────────
# Workload balancing
# ──────────────────────────────────────────────

def balance_workload(
    tasks: list[Task],
    member_ids: list[int],
) -> dict[int, int]:
    """
    Greedy assignment of unassigned tasks to team members.

    Returns a mapping {task_id: assigned_user_id}.
    Uses a min-heap strategy: always assign to the member with the least
    total estimated hours so far.
    """
    if not member_ids:
        return {}

    # Track accumulated hours per member
    load: dict[int, float] = {uid: 0.0 for uid in member_ids}
    assignments: dict[int, int] = {}

    unassigned = [t for t in tasks if t.assignee_id is None and t.status != TaskStatus.done]

    for task in sort_tasks_by_priority(unassigned):
        # Pick least-loaded member
        chosen = min(load, key=load.__getitem__)
        assignments[task.id] = chosen
        load[chosen] += task.estimated_hours or 1.0  # treat unknown as 1 h

    return assignments


# ──────────────────────────────────────────────
# Cycle-time / statistics
# ──────────────────────────────────────────────

def compute_cycle_time_stats(tasks: Sequence[Task]) -> dict:
    """
    Computes cycle-time statistics (in hours) for completed tasks.

    Cycle time = completed_at - created_at
    """
    durations: list[float] = []

    for task in tasks:
        if task.status == TaskStatus.done and task.completed_at and task.created_at:
            created = task.created_at
            completed = task.completed_at
            # Normalise tz
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if completed.tzinfo is None:
                completed = completed.replace(tzinfo=timezone.utc)
            hours = (completed - created).total_seconds() / 3600
            if hours >= 0:
                durations.append(hours)

    if not durations:
        return {"count": 0, "mean_hours": None, "median_hours": None, "min_hours": None, "max_hours": None}

    sorted_d = sorted(durations)
    n = len(sorted_d)
    mean = sum(sorted_d) / n
    median = sorted_d[n // 2] if n % 2 == 1 else (sorted_d[n // 2 - 1] + sorted_d[n // 2]) / 2

    return {
        "count": n,
        "mean_hours": round(mean, 2),
        "median_hours": round(median, 2),
        "min_hours": round(sorted_d[0], 2),
        "max_hours": round(sorted_d[-1], 2),
    }


# ──────────────────────────────────────────────
# Velocity (story-point / task throughput)
# ──────────────────────────────────────────────

def compute_velocity(tasks: Sequence[Task], window_days: int = 7) -> dict:
    """
    Counts tasks completed in the last *window_days* days.
    Returns total completed tasks and total estimated hours delivered.
    """
    now = datetime.now(timezone.utc)
    completed_in_window: list[Task] = []

    for task in tasks:
        if task.status == TaskStatus.done and task.completed_at:
            completed = task.completed_at
            if completed.tzinfo is None:
                completed = completed.replace(tzinfo=timezone.utc)
            if (now - completed).days <= window_days:
                completed_in_window.append(task)

    total_hours = sum(t.estimated_hours or 0 for t in completed_in_window)

    return {
        "window_days": window_days,
        "tasks_completed": len(completed_in_window),
        "estimated_hours_delivered": round(total_hours, 2),
    }
