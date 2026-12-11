from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class TaskStatus(str, Enum):
    """Topshiriq hayot sikli.

    new -> (pending_confirmation) -> scheduled -> in_progress -> report_uploaded
        -> completed | rework
    Istalgan ochiq holatdan: -> overdue (muddat o'tdi, hisobot yo'q), -> cancelled
    """

    NEW = "new"
    PENDING_CONFIRMATION = "pending_confirmation"
    NEEDS_CLARIFICATION = "needs_clarification"
    SCHEDULED = "scheduled"  # taqvimga qo'shilgan
    IN_PROGRESS = "in_progress"
    REPORT_UPLOADED = "report_uploaded"
    COMPLETED = "completed"
    REWORK = "rework"
    OVERDUE = "overdue"
    CANCELLED = "cancelled"


OPEN_STATUSES = {
    TaskStatus.SCHEDULED,
    TaskStatus.IN_PROGRESS,
    TaskStatus.REWORK,
    TaskStatus.OVERDUE,
}

ALLOWED_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.NEW: {TaskStatus.PENDING_CONFIRMATION, TaskStatus.NEEDS_CLARIFICATION, TaskStatus.SCHEDULED, TaskStatus.CANCELLED},
    TaskStatus.NEEDS_CLARIFICATION: {TaskStatus.PENDING_CONFIRMATION, TaskStatus.SCHEDULED, TaskStatus.CANCELLED},
    TaskStatus.PENDING_CONFIRMATION: {TaskStatus.SCHEDULED, TaskStatus.CANCELLED},
    TaskStatus.SCHEDULED: {TaskStatus.IN_PROGRESS, TaskStatus.REPORT_UPLOADED, TaskStatus.OVERDUE, TaskStatus.CANCELLED},
    TaskStatus.IN_PROGRESS: {TaskStatus.REPORT_UPLOADED, TaskStatus.OVERDUE, TaskStatus.CANCELLED},
    TaskStatus.OVERDUE: {TaskStatus.REPORT_UPLOADED, TaskStatus.CANCELLED},
    TaskStatus.REPORT_UPLOADED: {TaskStatus.COMPLETED, TaskStatus.REWORK, TaskStatus.REPORT_UPLOADED},
    TaskStatus.REWORK: {TaskStatus.REPORT_UPLOADED, TaskStatus.OVERDUE, TaskStatus.CANCELLED},
    TaskStatus.COMPLETED: set(),
    TaskStatus.CANCELLED: set(),
}


def can_transition(old: TaskStatus, new: TaskStatus) -> bool:
    return new in ALLOWED_TRANSITIONS.get(old, set())


@dataclass
class Employee:
    key: str
    full_name: str
    aliases: list[str] = field(default_factory=list)
    telegram_username: str | None = None
    telegram_id: int | None = None
    google_email: str | None = None
    groups: list[str] = field(default_factory=list)
    id: int | None = None


@dataclass
class ExtractedTask:
    """LLM (yoki qoidaviy ajratgich) qaytargan bitta topshiriq."""

    title: str
    description: str = ""
    assignees: list[str] = field(default_factory=list)  # xabarda qanday yozilgan bo'lsa
    deadline: datetime | None = None
    deadline_text: str | None = None
    priority: str = "normal"  # low | normal | high
    confidence: float = 1.0


@dataclass
class ExtractionResult:
    is_task: bool
    tasks: list[ExtractedTask] = field(default_factory=list)
    reason: str = ""
