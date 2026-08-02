"""
ai_parser.py
------------
OpenAI-powered helpers for TaskFlow:

  - summarise_task      : generate a concise AI summary for a task
  - parse_natural_task  : parse a free-text description into structured task fields
  - suggest_priority    : recommend a priority level from task text
  - generate_subtasks   : propose a list of subtasks for a complex task
"""

from __future__ import annotations

import json
import logging
import os
from typing import Optional

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

load_dotenv()

logger = logging.getLogger("taskflow.ai")

# ──────────────────────────────────────────────
# Client setup
# ──────────────────────────────────────────────

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY environment variable is not set.")
        _client = OpenAI(api_key=api_key)
    return _client


DEFAULT_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")


def _chat(system_prompt: str, user_prompt: str, model: str = DEFAULT_MODEL, json_mode: bool = False) -> str:
    """
    Single-turn chat completion helper.
    Returns the text content of the first choice.
    """
    client = _get_client()
    kwargs: dict = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.3,
        "max_tokens": 512,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    try:
        response = client.chat.completions.create(**kwargs)
        return response.choices[0].message.content.strip()
    except OpenAIError as exc:
        logger.error("OpenAI API error: %s", exc)
        raise


# ──────────────────────────────────────────────
# Public API
# ──────────────────────────────────────────────

def summarise_task(title: str, description: str | None, comments: list[str] | None = None) -> str:
    """
    Returns a 1–3 sentence plain-text summary of the task.

    Args:
        title:       Task title
        description: Full task description (may be None)
        comments:    Optional list of comment strings to include as context
    """
    desc_text = description or "(no description provided)"
    comment_block = ""
    if comments:
        comment_block = "\n\nRecent comments:\n" + "\n".join(f"- {c}" for c in comments[:5])

    system = (
        "You are a concise project assistant. "
        "Given a task title, description, and any comments, write a 1–3 sentence summary "
        "that captures the goal, current state, and any blockers. "
        "Use plain language — no markdown, no bullet points."
    )
    user = f"Title: {title}\n\nDescription:\n{desc_text}{comment_block}"

    return _chat(system, user)


def parse_natural_task(text: str) -> dict:
    """
    Parses a free-text task description into structured fields.

    Returns a dict with keys:
      title, description, priority (low/medium/high/urgent),
      estimated_hours (float or null), tags (list[str])
    """
    system = (
        "You are a task-parsing assistant. "
        "Extract structured information from the user's free-text task description. "
        "Return ONLY a JSON object with these keys:\n"
        "  title (string, ≤ 300 chars),\n"
        "  description (string or null),\n"
        "  priority (one of: low, medium, high, urgent),\n"
        "  estimated_hours (number or null),\n"
        "  tags (array of short strings, or empty array).\n"
        "Do not add any explanation outside the JSON."
    )
    raw = _chat(system, text, json_mode=True)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Failed to parse JSON from AI response: %s", raw)
        # Graceful fallback
        data = {"title": text[:300], "description": None, "priority": "medium",
                "estimated_hours": None, "tags": []}
    return data


def suggest_priority(title: str, description: str | None = None) -> str:
    """
    Returns a recommended priority string: 'low', 'medium', 'high', or 'urgent'.
    """
    system = (
        "You are a task triage assistant. "
        "Based on the task title and description, recommend a priority level. "
        "Reply with ONLY one word: low, medium, high, or urgent."
    )
    desc_text = description or ""
    user = f"Title: {title}\nDescription: {desc_text}"
    result = _chat(system, user).lower().strip()
    if result not in ("low", "medium", "high", "urgent"):
        result = "medium"
    return result


def generate_subtasks(title: str, description: str | None = None, max_subtasks: int = 5) -> list[str]:
    """
    Suggests a list of actionable subtask titles for a complex task.

    Returns a list of strings (subtask titles).
    """
    system = (
        "You are a project planning assistant. "
        "Break the given task into concrete, actionable subtasks. "
        f"Return a JSON object with a single key 'subtasks' whose value is an array of "
        f"up to {max_subtasks} short subtask title strings. "
        "Do not include numbering or bullet characters in the titles."
    )
    desc_text = description or ""
    user = f"Task: {title}\nDetails: {desc_text}"
    raw = _chat(system, user, json_mode=True)
    try:
        data = json.loads(raw)
        subtasks = data.get("subtasks", [])
        return [str(s) for s in subtasks[:max_subtasks]]
    except (json.JSONDecodeError, AttributeError):
        logger.warning("Failed to parse subtasks JSON: %s", raw)
        return []


def explain_priority_score(score: float, priority: str, due_date_str: str | None = None) -> str:
    """
    Returns a short human-readable explanation of why a task received its score.
    """
    system = (
        "You are a helpful assistant explaining task priority scoring in plain English. "
        "Be concise — one or two sentences maximum."
    )
    due_info = f" The task is due on {due_date_str}." if due_date_str else " No due date is set."
    user = (
        f"A task has a priority level of '{priority}' and a computed score of {score:.2f}.{due_info} "
        "Briefly explain why it received this score."
    )
    return _chat(system, user)
