"""What Home can say about work on the current commit while a ticket is in Checks."""

import json

FAILED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}


def classify(raw: str | None, trial: str | None) -> str:
    """A running job takes precedence, then a failure, then a reported wait."""
    try:
        data = json.loads(raw or "[]")
    except (ValueError, TypeError, RecursionError):
        data = []
    runs = [run for run in data if isinstance(run, dict)] if isinstance(data, list) else []
    statuses = {run["status"] for run in runs if isinstance(run.get("status"), str)}
    outcomes = {run["conclusion"] for run in runs if isinstance(run.get("conclusion"), str)}
    if trial == "building" or statuses & {"running", "in_progress"}:
        return "running"
    if trial == "failed" or outcomes & FAILED:
        return "failed"
    if trial == "waiting" or statuses & {"queued", "pending", "waiting", "requested"}:
        return "queued"
    return "unknown"
