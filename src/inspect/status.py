"""Parse execution names and conversion outcomes."""

from __future__ import annotations

import json
from typing import Any, Optional


def job_id_from_execution_name(name: str) -> Optional[str]:
    """Return the job UUID from an execution name like ``job-{uuid}``."""
    if name.startswith("job-") and len(name) > 4:
        return name[4:]
    return None


def parse_output_status(output: Any) -> Optional[str]:
    """Read CompleteJob/FailJob ``status`` from DescribeExecution output."""
    if not output:
        return None
    if isinstance(output, dict):
        data = output
    else:
        try:
            data = json.loads(output)
        except TypeError, json.JSONDecodeError:
            return None
    status = data.get("status")
    if status in ("completed", "failed"):
        return status
    return None


def conversion_outcome(
    sf_status: str,
    job_status: Optional[str] = None,
    execution_output_status: Optional[str] = None,
) -> str:
    """Map SF + job signals to a conversion outcome label.

    FailJob is a successful Task, so Step Functions SUCCEEDED is not conversion success.
    """
    sf = (sf_status or "").upper()
    if sf == "RUNNING":
        return "running"
    if sf == "TIMED_OUT":
        return "timed out"
    if sf == "ABORTED":
        return "aborted"
    # A failed execution can leave the job row on "processing" when CompleteJob
    # raises before writing a terminal status. That row must not look in progress.
    if sf == "FAILED":
        return "failed"
    if job_status == "completed":
        return "ok"
    if job_status == "failed":
        return "failed"
    if job_status in ("pending", "processing"):
        return "running"
    if execution_output_status == "completed":
        return "ok"
    if execution_output_status == "failed":
        return "failed"
    return "unknown"
