"""View models for the Step Functions run inspector."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class InspectConfig:
    """Resolved AWS names for the inspector."""

    region: str
    state_machine_arn: str
    payload_bucket: str
    jobs_table: str
    stage: str


@dataclass
class JobSummary:
    """Subset of a DynamoDB job used by the inspector."""

    job_id: str
    status: str
    url: Optional[str] = None
    recipe: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None


@dataclass
class ExecutionRow:
    """One row on the execution list page."""

    name: str
    execution_arn: str
    job_id: Optional[str]
    start_date: Optional[datetime]
    url: Optional[str]
    outcome: str


@dataclass
class ExecutionList:
    """One page of Step Functions executions."""

    rows: List[ExecutionRow]
    next_token: Optional[str] = None


@dataclass
class ChatTurn:
    """One user or assistant message in a conversion chat."""

    role: str
    text: str
    collapse: bool = False


@dataclass
class AttemptPayload:
    """Bedrock input/output JSON for one conversion attempt."""

    attempt: int
    input_body: Dict[str, Any]
    output_body: Optional[Dict[str, Any]] = None


@dataclass
class ChatView:
    """Chat page for one execution."""

    name: str
    job_id: Optional[str]
    url: Optional[str]
    outcome: str
    start_date: Optional[datetime]
    system_prompt: Optional[str] = None
    turns: List[ChatTurn] = field(default_factory=list)
    notice: Optional[str] = None
    recipe: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
