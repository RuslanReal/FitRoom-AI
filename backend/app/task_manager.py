"""Transitions for the task in one caller-owned snapshot."""
import re
from uuid import uuid4

from .budget_manager import CARRY, CHEAPER
from .schemas import TaskConstraints, TaskState


def carry_budget(text):
    return bool(re.search(CARRY, text))


def fresh_budget(fresh, previous, text):
    if carry_budget(text):
        fresh.budget, fresh.budget_min = previous.budget, previous.budget_min
        fresh.category_limits = previous.category_limits.copy()
    return fresh


def cancelled(text):
    return re.fullmatch(r"(?:отмени|сбрось|закрой|заверши)\s+(?:текущую\s+)?(?:задачу|подбор)",text)


def delegated(text):
    return bool(re.search(r"\b(?:на (?:твое|ваше) усмотрение|(?:выбери|реши|подбери) сам[аи]?|"
                          r"предложи (?:что-нибудь|что-то) подходящ\w*)\b",text))


def financial_action(task, edits, text):
    if re.search(CHEAPER,text) and not re.search(r"обув|замен|поменя",text):
        return "cheaper"
    if not edits:
        return None
    if not task or not (task.last_verified_ids or task.pending or task.required_slots):
        return "update"
    return task.pending or "create"


def commit_task(task, context, kind, message, action, layout, photo_ref):
    """Commit only the verified turn; consultation and ambiguity bypass this transition."""
    if task is None:
        if context.intent == "preferences" and not layout:
            action = "update"
        task = TaskState(task_id=str(uuid4()), type=layout.get("action",action), goal=message)
    elif task.type == "update" and layout and not task.last_verified_ids:
        task.type, task.goal = layout["action"], message
    task.constraints = TaskConstraints(**context.model_dump(include=set(TaskConstraints.model_fields)))
    task.last_verified_ids, task.recent, task.pending = context.last, context.recent, context.pending
    task.visual = context.visual
    if photo_ref or not context.visual:
        task.photo_ref = photo_ref if context.visual else None
    task.status = {"recommendation":"completed","no_match":"blocked",
                   "clarification":"awaiting_answer"}.get(kind,"active")
    task.pending_operation = layout.get("operation", message) if context.pending and layout else None
    task.reason_code = kind if kind in ("no_match","clarification") else None
    task.target_slot, task.locked_ids = layout.get("target"), layout.get("locked",[])
    if layout:
        task.required_slots = layout["slots"]
    elif context.categories:
        task.required_slots = context.categories
    return task
