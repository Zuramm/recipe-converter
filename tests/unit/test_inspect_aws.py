"""Unit tests for inspector AWS listing and chat loading (mocked clients)."""

import io
import json
from datetime import datetime, timezone

from botocore.exceptions import ClientError

from src.inspect.aws import InspectStore, job_summary_from_item
from src.inspect.models import InspectConfig

JOB_ID = "11111111-1111-1111-1111-111111111111"
EXEC_NAME = f"job-{JOB_ID}"
SM_ARN = "arn:aws:states:eu-central-1:1:stateMachine:recipe-converter-dev-convert"
EX_ARN = f"arn:aws:states:eu-central-1:1:execution:recipe-converter-dev-convert:{EXEC_NAME}"
CONFIG = InspectConfig(
    region="eu-central-1",
    state_machine_arn=SM_ARN,
    payload_bucket="payloads",
    jobs_table="jobs",
    stage="dev",
)


def _job_item(status: str, url: str = "https://example.com/r", recipe=None, error=None):
    item = {
        "jobId": {"S": JOB_ID},
        "status": {"S": status},
        "url": {"S": url},
        "request": {"M": {"url": {"S": url}, "language": {"S": "en"}}},
    }
    if recipe is not None:
        item["result"] = {"M": {"recipe": {"S": json.dumps(recipe)}}}
    if error is not None:
        item["error"] = {"M": {"message": {"S": error}}}
    return item


def test_job_summary_ignores_text_identity_url():
    item = {
        "jobId": {"S": JOB_ID},
        "status": {"S": "pending"},
        "url": {"S": "text:abcd"},
        "request": {"M": {"text": {"S": "Boil pasta."}, "language": {"S": "en"}}},
    }
    summary = job_summary_from_item(item)
    assert summary is not None
    assert summary.url is None
    assert summary.job_id == JOB_ID


def _sfn_execution(status="SUCCEEDED"):
    return {
        "name": EXEC_NAME,
        "executionArn": EX_ARN,
        "status": status,
        "startDate": datetime(2026, 9, 16, 12, 0, tzinfo=timezone.utc),
    }


class FakeSfn:
    def __init__(self, executions=None, described=None, histories=None):
        self.executions = executions or []
        self.described = described or {}
        self.histories = histories or {}
        self.describe_calls = []

    def list_executions(self, **kwargs):
        return {"executions": list(self.executions), "nextToken": None}

    def describe_execution(self, executionArn):
        self.describe_calls.append(executionArn)
        if executionArn not in self.described:
            raise ClientError(
                {"Error": {"Code": "ExecutionDoesNotExist", "Message": "missing"}},
                "DescribeExecution",
            )
        return self.described[executionArn]

    def get_execution_history(self, **kwargs):
        return {"events": list(self.histories.get(kwargs["executionArn"], []))}


class FakeDdb:
    def __init__(self, items=None):
        self.items = items or {}

    def batch_get_item(self, RequestItems):
        table = next(iter(RequestItems))
        found = []
        for key in RequestItems[table]["Keys"]:
            job_id = key["jobId"]["S"]
            if job_id in self.items:
                found.append(self.items[job_id])
        return {"Responses": {table: found}, "UnprocessedKeys": {}}


class FakeS3:
    def __init__(self, objects=None):
        self.objects = objects or {}

    def list_objects_v2(self, **kwargs):
        prefix = kwargs.get("Prefix") or ""
        contents = [{"Key": key} for key in self.objects if key.startswith(prefix)]
        return {"Contents": contents} if contents else {}

    def get_object(self, **kwargs):
        payload = self.objects[kwargs["Key"]]
        return {"Body": io.BytesIO(json.dumps(payload).encode("utf-8"))}


def _store(sfn=None, s3=None, dynamodb=None):
    return InspectStore(
        sfn=sfn or FakeSfn(),
        s3=s3 or FakeS3(),
        dynamodb=dynamodb or FakeDdb(),
        config=CONFIG,
    )


def test_list_uses_dynamodb_status_not_sfn_succeeded():
    sfn = FakeSfn(executions=[_sfn_execution("SUCCEEDED")])
    ddb = FakeDdb({JOB_ID: _job_item("failed")})
    page = _store(sfn=sfn, dynamodb=ddb).list_executions()
    assert len(page.rows) == 1
    assert page.rows[0].outcome == "failed"
    assert page.rows[0].url == "https://example.com/r"
    assert sfn.describe_calls == []


def test_list_uses_describe_output_when_job_expired():
    sfn = FakeSfn(
        executions=[_sfn_execution("SUCCEEDED")],
        described={
            EX_ARN: {
                "status": "SUCCEEDED",
                "output": json.dumps({"jobId": JOB_ID, "status": "failed"}),
            }
        },
    )
    page = _store(sfn=sfn).list_executions()
    assert page.rows[0].outcome == "failed"
    assert page.rows[0].url is None
    assert sfn.describe_calls == [EX_ARN]


def test_load_chat_from_s3_attempts():
    prefix = f"jobs/{JOB_ID}/attempt-1-abcd"
    s3 = FakeS3(
        {
            f"{prefix}/input.json": {
                "system": "sys",
                "messages": [{"role": "user", "content": "Convert pasta"}],
            },
            f"{prefix}/output.json": {"content": [{"type": "text", "text": '{"steps": []}'}]},
        }
    )
    sfn = FakeSfn(
        described={
            EX_ARN: {
                "status": "SUCCEEDED",
                "startDate": datetime(2026, 9, 16, tzinfo=timezone.utc),
                "output": json.dumps({"status": "completed"}),
            }
        }
    )
    ddb = FakeDdb({JOB_ID: _job_item("completed")})
    view = _store(sfn=sfn, s3=s3, dynamodb=ddb).load_chat(EXEC_NAME)
    assert view.notice is None
    assert view.outcome == "ok"
    assert view.turns[0].text == "Convert pasta"
    assert view.turns[1].text == '{"steps": []}'
    assert view.system_prompt == "sys"


def test_load_chat_falls_back_to_history_when_s3_empty():
    history = [
        {
            "type": "TaskStateEntered",
            "stateEnteredEventDetails": {"name": "PrepareBedrockInput"},
        },
        {
            "type": "TaskSucceeded",
            "taskSucceededEventDetails": {
                "output": json.dumps(
                    {
                        "userPrompt": "PROMPT FROM HISTORY",
                        "url": "https://example.com/from-history",
                        "systemPrompt": "SYS",
                    }
                ),
                "outputDetails": {"truncated": False},
            },
        },
        {
            "type": "TaskStateEntered",
            "stateEnteredEventDetails": {"name": "ValidateAndDecide"},
        },
        {
            "type": "TaskSucceeded",
            "taskSucceededEventDetails": {
                "output": json.dumps(
                    {"conversationHistory": [{"role": "assistant", "content": "ASSISTANT"}]}
                ),
                "outputDetails": {"truncated": False},
            },
        },
    ]
    sfn = FakeSfn(
        described={
            EX_ARN: {
                "status": "SUCCEEDED",
                "startDate": datetime(2026, 9, 16, tzinfo=timezone.utc),
                "output": json.dumps({"status": "failed"}),
            }
        },
        histories={EX_ARN: history},
    )
    view = _store(sfn=sfn, s3=FakeS3()).load_chat(EXEC_NAME)
    assert view.notice is not None
    assert "history" in view.notice.lower()
    assert view.turns[0].text == "PROMPT FROM HISTORY"
    assert view.turns[1].text == "ASSISTANT"
    assert view.url == "https://example.com/from-history"
    assert view.outcome == "failed"


def test_load_chat_missing_execution_raises():
    store = _store(sfn=FakeSfn(described={}))
    try:
        store.load_chat(EXEC_NAME)
        assert False, "expected FileNotFoundError"
    except FileNotFoundError:
        pass


def test_load_chat_expired_notice_when_no_history():
    sfn = FakeSfn(
        described={
            EX_ARN: {
                "status": "SUCCEEDED",
                "startDate": datetime(2026, 9, 16, tzinfo=timezone.utc),
                "output": json.dumps({"status": "completed"}),
            }
        },
        histories={EX_ARN: []},
    )
    ddb = FakeDdb({JOB_ID: _job_item("completed", recipe={"name": "X", "steps": []})})
    view = _store(sfn=sfn, dynamodb=ddb).load_chat(EXEC_NAME)
    assert view.turns == []
    assert view.recipe == {"name": "X", "steps": []}
    assert "expired" in (view.notice or "").lower()


def test_nova_s3_payloads():
    prefix = f"jobs/{JOB_ID}/attempt-1-zzzz"
    s3 = FakeS3(
        {
            f"{prefix}/input.json": {
                "schemaVersion": "messages-v1",
                "system": [{"text": "nova-sys"}],
                "messages": [{"role": "user", "content": [{"text": "nova user"}]}],
            },
            f"{prefix}/output.json": {
                "output": {"message": {"content": [{"text": "nova assistant"}]}}
            },
        }
    )
    sfn = FakeSfn(
        described={
            EX_ARN: {
                "status": "SUCCEEDED",
                "output": json.dumps({"status": "completed"}),
            }
        }
    )
    view = _store(sfn=sfn, s3=s3).load_chat(EXEC_NAME)
    assert view.system_prompt == "nova-sys"
    assert view.turns[0].text == "nova user"
    assert view.turns[1].text == "nova assistant"


def test_list_skips_describe_for_running():
    sfn = FakeSfn(executions=[_sfn_execution("RUNNING")])
    page = _store(sfn=sfn).list_executions()
    assert page.rows[0].outcome == "running"
    assert sfn.describe_calls == []
