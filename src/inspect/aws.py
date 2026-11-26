"""Load Step Functions executions, DynamoDB jobs, and S3 Bedrock payloads."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, Iterable, List, Optional, Sequence

from botocore.exceptions import ClientError

from src.inspect.chat import (
    group_history_payloads,
    turns_from_attempts,
    turns_from_history_payloads,
)
from src.inspect.config import execution_arn_from_name
from src.inspect.models import (
    AttemptPayload,
    ChatView,
    ExecutionList,
    ExecutionRow,
    InspectConfig,
    JobSummary,
)
from src.inspect.status import conversion_outcome, job_id_from_execution_name, parse_output_status

ATTEMPT_KEY_RE = re.compile(r"jobs/[^/]+/attempt-(\d+)-[^/]+/(input|output)\.json$")


class InspectStore:
    """Thin wrapper around Step Functions, S3, and DynamoDB clients."""

    def __init__(self, sfn: Any, s3: Any, dynamodb: Any, config: InspectConfig) -> None:
        self.sfn = sfn
        self.s3 = s3
        self.dynamodb = dynamodb
        self.config = config

    def get_jobs(self, job_ids: Sequence[str]) -> Dict[str, JobSummary]:
        """Batch-get job summaries; skips unknown ids."""
        unique = [job_id for job_id in dict.fromkeys(job_ids) if job_id]
        if not unique:
            return {}
        found: Dict[str, JobSummary] = {}
        remaining = list(unique)
        while remaining:
            chunk = remaining[:100]
            remaining = remaining[100:]
            response = self.dynamodb.batch_get_item(
                RequestItems={
                    self.config.jobs_table: {"Keys": [{"jobId": {"S": job_id}} for job_id in chunk]}
                }
            )
            for item in (response.get("Responses") or {}).get(self.config.jobs_table) or []:
                summary = job_summary_from_item(item)
                if summary:
                    found[summary.job_id] = summary
            unprocessed = (response.get("UnprocessedKeys") or {}).get(self.config.jobs_table) or {}
            extra_keys = unprocessed.get("Keys") or []
            remaining.extend(
                key["jobId"]["S"] for key in extra_keys if key.get("jobId", {}).get("S")
            )
        return found

    def describe_execution(self, execution_arn: str) -> Dict[str, Any]:
        return self.sfn.describe_execution(executionArn=execution_arn)

    def describe_many(self, execution_arns: Sequence[str]) -> Dict[str, Dict[str, Any]]:
        results: Dict[str, Dict[str, Any]] = {}
        if not execution_arns:
            return results

        def _one(arn: str) -> tuple[str, Dict[str, Any]]:
            return arn, self.describe_execution(arn)

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(_one, arn) for arn in execution_arns]
            for future in as_completed(futures):
                try:
                    arn, payload = future.result()
                except ClientError:
                    continue
                results[arn] = payload
        return results

    def list_executions(
        self, next_token: Optional[str] = None, page_size: int = 50
    ) -> ExecutionList:
        kwargs: Dict[str, Any] = {
            "stateMachineArn": self.config.state_machine_arn,
            "maxResults": page_size,
        }
        if next_token:
            kwargs["nextToken"] = next_token
        response = self.sfn.list_executions(**kwargs)
        executions = response.get("executions") or []
        parsed = [
            (execution, job_id_from_execution_name(execution.get("name") or ""))
            for execution in executions
        ]
        jobs = self.get_jobs([job_id for _, job_id in parsed if job_id])
        missing_arns = [
            execution["executionArn"]
            for execution, job_id in parsed
            if job_id not in jobs
            and (execution.get("status") or "") not in ("RUNNING", "TIMED_OUT", "ABORTED")
        ]
        described = self.describe_many(missing_arns)
        rows: List[ExecutionRow] = []
        for execution, job_id in parsed:
            job = jobs.get(job_id) if job_id else None
            output_status = None
            if job is None:
                desc = described.get(execution.get("executionArn") or "")
                if desc:
                    output_status = parse_output_status(desc.get("output"))
            rows.append(
                ExecutionRow(
                    name=execution.get("name") or "",
                    execution_arn=execution.get("executionArn") or "",
                    job_id=job_id,
                    start_date=execution.get("startDate"),
                    url=job.url if job else None,
                    outcome=conversion_outcome(
                        execution.get("status") or "",
                        job.status if job else None,
                        output_status,
                    ),
                )
            )
        return ExecutionList(rows=rows, next_token=response.get("nextToken"))

    def load_s3_attempts(self, job_id: str) -> List[AttemptPayload]:
        prefix = f"jobs/{job_id}/"
        keys: List[str] = []
        kwargs: Dict[str, Any] = {"Bucket": self.config.payload_bucket, "Prefix": prefix}
        while True:
            response = self.s3.list_objects_v2(**kwargs)
            for obj in response.get("Contents") or []:
                key = obj.get("Key") or ""
                if ATTEMPT_KEY_RE.search(key):
                    keys.append(key)
            token = response.get("NextContinuationToken")
            if not token:
                break
            kwargs["ContinuationToken"] = token
        grouped: Dict[int, Dict[str, Dict[str, Any]]] = {}
        for key in keys:
            match = ATTEMPT_KEY_RE.search(key)
            if not match:
                continue
            attempt = int(match.group(1))
            kind = match.group(2)
            grouped.setdefault(attempt, {})[kind] = self._get_json(key)
        attempts = [
            AttemptPayload(
                attempt=number,
                input_body=files.get("input") or {},
                output_body=files.get("output"),
            )
            for number, files in sorted(grouped.items())
            if files.get("input")
        ]
        return attempts

    def _get_json(self, key: str) -> Dict[str, Any]:
        obj = self.s3.get_object(Bucket=self.config.payload_bucket, Key=key)
        body = obj["Body"].read()
        if not body:
            return {}
        data = json.loads(body)
        return data if isinstance(data, dict) else {}

    def get_execution_history(self, execution_arn: str) -> List[Dict[str, Any]]:
        events: List[Dict[str, Any]] = []
        kwargs: Dict[str, Any] = {
            "executionArn": execution_arn,
            "includeExecutionData": True,
            "maxResults": 1000,
            "reverseOrder": False,
        }
        while True:
            response = self.sfn.get_execution_history(**kwargs)
            events.extend(response.get("events") or [])
            token = response.get("nextToken")
            if not token:
                break
            kwargs["nextToken"] = token
        return events

    def load_chat(self, execution_name: str) -> ChatView:
        """Build the chat view for one execution name (``job-{uuid}``)."""
        execution_arn = execution_arn_from_name(self.config.state_machine_arn, execution_name)
        job_id = job_id_from_execution_name(execution_name)
        try:
            described = self.describe_execution(execution_arn)
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "")
            if error_code in ("ExecutionDoesNotExist", "InvalidArn"):
                raise FileNotFoundError(execution_name) from exc
            raise
        jobs = self.get_jobs([job_id] if job_id else [])
        job = jobs.get(job_id) if job_id else None
        output_status = parse_output_status(described.get("output"))
        outcome = conversion_outcome(
            described.get("status") or "",
            job.status if job else None,
            output_status,
        )
        view = ChatView(
            name=execution_name,
            job_id=job_id,
            url=job.url if job else None,
            outcome=outcome,
            start_date=described.get("startDate"),
            recipe=job.recipe if job else None,
            error=job.error_message if job else None,
        )

        attempts: List[AttemptPayload] = []
        if job_id:
            try:
                attempts = self.load_s3_attempts(job_id)
            except ClientError:
                attempts = []
        if attempts:
            view.system_prompt, view.turns = turns_from_attempts(attempts)
            if not view.url:
                view.url = _url_from_attempts(attempts)
            return view

        events = self.get_execution_history(execution_arn)
        prepares, validates, history_url = group_history_payloads(events)
        system, turns, payload_url, truncated = turns_from_history_payloads(prepares, validates)
        view.system_prompt = system
        view.turns = turns
        view.url = view.url or payload_url or history_url
        if turns and truncated:
            view.notice = (
                "Bedrock payloads expired. Chat rebuilt from Step Functions history; "
                "some events were truncated."
            )
        elif turns:
            view.notice = "Bedrock payloads expired. Chat rebuilt from Step Functions history."
        elif truncated:
            view.notice = (
                "Bedrock payloads expired and execution history was truncated. "
                "Showing the job result only."
            )
        else:
            view.notice = (
                "Bedrock payloads expired and no chat could be rebuilt. "
                "Showing the job result only."
            )
        return view


def _url_from_attempts(attempts: Iterable[AttemptPayload]) -> Optional[str]:
    for attempt in attempts:
        url = attempt.input_body.get("url")
        if url:
            return str(url)
    return None


def job_summary_from_item(item: Dict[str, Any]) -> Optional[JobSummary]:
    """Parse a DynamoDB item into a job summary without Recipe validation."""
    job_id = (item.get("jobId") or {}).get("S")
    status = (item.get("status") or {}).get("S")
    if not job_id or not status:
        return None
    request = (item.get("request") or {}).get("M") or {}
    url = (request.get("url") or {}).get("S")
    if not url:
        candidate = (item.get("url") or {}).get("S")
        if candidate and candidate.startswith(("http://", "https://")):
            url = candidate
    recipe = None
    result = (item.get("result") or {}).get("M") or {}
    recipe_json = (result.get("recipe") or {}).get("S")
    if recipe_json:
        try:
            parsed = json.loads(recipe_json)
            if isinstance(parsed, dict):
                recipe = parsed
        except json.JSONDecodeError:
            recipe = None
    error_map = (item.get("error") or {}).get("M") or {}
    error_message = (error_map.get("message") or {}).get("S")
    return JobSummary(
        job_id=job_id,
        status=status,
        url=url,
        recipe=recipe,
        error_message=error_message,
    )
