"""Unit tests for inspector execution-name and outcome mapping."""

from src.inspect.config import execution_arn_from_name, resolve_config
from src.inspect.status import conversion_outcome, job_id_from_execution_name, parse_output_status


def test_job_id_from_execution_name():
    job_id = "11111111-1111-1111-1111-111111111111"
    assert job_id_from_execution_name(f"job-{job_id}") == job_id
    assert job_id_from_execution_name("other") is None
    assert job_id_from_execution_name("job-") is None


def test_parse_output_status():
    assert parse_output_status('{"jobId": "x", "status": "failed"}') == "failed"
    assert parse_output_status({"status": "completed"}) == "completed"
    assert parse_output_status("not-json") is None
    assert parse_output_status("") is None


def test_outcome_prefers_job_status_over_sfn_succeeded():
    assert conversion_outcome("SUCCEEDED", job_status="failed") == "failed"
    assert conversion_outcome("SUCCEEDED", job_status="completed") == "ok"
    assert conversion_outcome("SUCCEEDED", job_status="processing") == "running"


def test_outcome_uses_execution_output_when_job_gone():
    assert conversion_outcome("SUCCEEDED", execution_output_status="failed") == "failed"
    assert conversion_outcome("SUCCEEDED", execution_output_status="completed") == "ok"
    assert conversion_outcome("SUCCEEDED") == "unknown"


def test_outcome_raw_sfn_for_running_timeout_abort():
    assert conversion_outcome("RUNNING", job_status="completed") == "running"
    assert conversion_outcome("TIMED_OUT") == "timed out"
    assert conversion_outcome("ABORTED") == "aborted"
    assert conversion_outcome("FAILED") == "failed"


def test_outcome_failed_execution_beats_stuck_processing_job():
    assert conversion_outcome("FAILED", job_status="processing") == "failed"
    assert conversion_outcome("FAILED", job_status="pending") == "failed"


def test_resolve_config_derives_arn_and_bucket():
    config = resolve_config(
        environ={"AWS_REGION": "eu-central-1", "STAGE": "dev"},
        account_id="123456789012",
    )
    assert config.state_machine_arn.endswith(":stateMachine:recipe-converter-dev-convert")
    assert config.payload_bucket == "recipe-converter-payloads-dev-123456789012"
    assert config.jobs_table == "recipe-converter-jobs-dev"


def test_resolve_config_keeps_explicit_env():
    config = resolve_config(
        environ={
            "STATE_MACHINE_ARN": "arn:aws:states:eu-central-1:1:stateMachine:custom",
            "PAYLOAD_BUCKET_NAME": "my-bucket",
            "JOBS_TABLE_NAME": "my-jobs",
        },
        account_id="should-not-matter",
    )
    assert config.state_machine_arn.endswith(":stateMachine:custom")
    assert config.payload_bucket == "my-bucket"
    assert config.jobs_table == "my-jobs"


def test_execution_arn_from_name():
    sm = "arn:aws:states:eu-central-1:1:stateMachine:recipe-converter-dev-convert"
    arn = execution_arn_from_name(sm, "job-abc")
    assert arn == "arn:aws:states:eu-central-1:1:execution:recipe-converter-dev-convert:job-abc"
