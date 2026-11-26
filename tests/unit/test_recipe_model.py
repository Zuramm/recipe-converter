"""Recipe JSON must match recipe.schema.json, including text conversions with no URL."""

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from src.models.job import JobResult, JobStatus
from src.models.recipe import Recipe
from src.services.job_service import update_job_status
from src.services.validator import validate_json_schema


def _text_recipe() -> Recipe:
    return Recipe(
        name="Bolognese",
        description="Italienische Bolognese",
        preparationDuration="PT20M",
        cookingDuration="PT2H",
        ingredients=[{"name": "Salz", "amount": None}],
        steps=[
            {
                "title": "Kochen",
                "note": "köcheln lassen",
                "ingredients": [],
                "utensils": ["Topf"],
                "requires": [],
            }
        ],
    )


def test_text_recipe_omits_null_source_fields_and_passes_schema():
    data = _text_recipe().model_dump(mode="json")

    assert "sourceUrl" not in data
    assert "sourceName" not in data
    assert data["ingredients"][0]["amount"] is None
    assert validate_json_schema(data) == []

    # complete_job builds a Recipe from this document and validates the dump again
    again = Recipe(**data).model_dump(mode="json")
    assert "sourceUrl" not in again
    assert validate_json_schema(again) == []


def test_recipe_keeps_source_url_when_present():
    fields = _text_recipe().model_dump(mode="python")
    fields["sourceUrl"] = "https://example.com/r"
    fields["sourceName"] = "Blog"
    data = json.loads(Recipe(**fields).model_dump_json())
    assert data["sourceUrl"] == "https://example.com/r"
    assert data["sourceName"] == "Blog"
    assert validate_json_schema(data) == []


@patch.dict("os.environ", {"JOBS_TABLE_NAME": "test-jobs-table"})
@patch("src.services.job_service.get_dynamodb_client")
def test_update_job_status_accepts_text_recipe_without_source_url(mock_get_client):
    mock_dynamodb = Mock()
    mock_get_client.return_value = mock_dynamodb
    now = datetime.now(timezone.utc).isoformat()

    def update_item(**kwargs):
        stored = json.loads(kwargs["ExpressionAttributeValues"][":result"]["M"]["recipe"]["S"])
        assert "sourceUrl" not in stored
        assert stored["ingredients"][0]["amount"] is None
        return {
            "Attributes": {
                "jobId": {"S": "job-1"},
                "status": {"S": "completed"},
                "createdAt": {"S": now},
                "updatedAt": {"S": now},
                "completedAt": {"S": now},
                "request": {"M": {"language": {"S": "de"}, "text": {"S": "Bolognese"}}},
                "result": {"M": {"recipe": {"S": json.dumps(stored)}}},
                "ttl": {"N": "1"},
            }
        }

    mock_dynamodb.update_item.side_effect = update_item

    job = update_job_status(
        job_id="job-1",
        status=JobStatus.COMPLETED,
        result=JobResult(recipe=_text_recipe()),
    )
    assert job.status == JobStatus.COMPLETED
    assert job.result is not None
    assert job.result.recipe.sourceUrl is None


def test_complete_job_state_catches_errors_into_fail_job():
    path = Path(__file__).resolve().parents[2] / "statemachine" / "convert.asl.json"
    definition = json.loads(path.read_text())
    catch = definition["States"]["CompleteJob"]["Catch"]
    assert catch[0]["Next"] == "FailJob"
    assert "States.ALL" in catch[0]["ErrorEquals"]
