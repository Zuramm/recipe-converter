"""Unit tests for Step Functions task handlers."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from src.api import sf_handlers
from src.models.job import ConversionJob, JobStatus
from src.models.request import ConversionRequest


def _job(status=JobStatus.PENDING):
    now = datetime.now(timezone.utc)
    return ConversionJob(
        jobId="11111111-1111-1111-1111-111111111111",
        status=status,
        createdAt=now,
        updatedAt=now,
        request=ConversionRequest(url="https://example.com/r", language="en", model="haiku"),
        ttl=int(now.timestamp()) + 3600,
    )


@patch("src.api.sf_handlers.update_job_status")
@patch("src.api.sf_handlers.get_job")
def test_check_and_mark_processing(mock_get, mock_update):
    mock_get.return_value = _job()
    out = sf_handlers.check_and_mark_processing(
        {"jobId": "11111111-1111-1111-1111-111111111111"}, None
    )
    assert out["jobId"] == "11111111-1111-1111-1111-111111111111"
    assert out["attempt"] == 1
    assert out["model"] == "haiku"
    mock_update.assert_called()


@patch("src.api.sf_handlers.update_job_status")
@patch("src.api.sf_handlers.get_job")
def test_check_and_mark_processing_posted_text(mock_get, mock_update):
    now = datetime.now(timezone.utc)
    mock_get.return_value = ConversionJob(
        jobId="11111111-1111-1111-1111-111111111111",
        status=JobStatus.PENDING,
        createdAt=now,
        updatedAt=now,
        request=ConversionRequest(text="Boil pasta until al dente.", language="en", model="haiku"),
        ttl=int(now.timestamp()) + 3600,
    )
    out = sf_handlers.check_and_mark_processing(
        {"jobId": "11111111-1111-1111-1111-111111111111"}, None
    )
    assert out["url"] == ""
    assert out["recipeText"] == "Boil pasta until al dente."
    assert out["imageUrls"] == []
    mock_update.assert_called()


@patch("src.api.sf_handlers.extract_recipe_content")
def test_extract_recipe(mock_extract):
    mock_extract.return_value = ("Boil water.", ["https://example.com/i.jpg"])
    out = sf_handlers.extract_recipe(
        {
            "jobId": "j1",
            "url": "https://example.com/r",
            "language": "en",
            "model": "haiku",
            "attempt": 1,
        },
        None,
    )
    assert out["recipeText"] == "Boil water."
    assert out["imageUrls"] == ["https://example.com/i.jpg"]


@patch("src.api.sf_handlers.extract_recipe_content")
def test_extract_recipe_skips_fetch_when_text_posted(mock_extract):
    event = {
        "jobId": "j1",
        "url": "",
        "language": "en",
        "model": "haiku",
        "attempt": 1,
        "recipeText": "Boil pasta until al dente.",
        "imageUrls": [],
    }
    out = sf_handlers.extract_recipe(event, None)
    mock_extract.assert_not_called()
    assert out["recipeText"] == "Boil pasta until al dente."
    assert out["imageUrls"] == []


@patch("src.api.sf_handlers._put_json")
@patch("src.api.sf_handlers._s3_client")
@patch("src.api.sf_handlers.get_payload_bucket_name")
def test_prepare_bedrock_input(mock_bucket, mock_s3, mock_put):
    mock_bucket.return_value = "bucket"
    mock_s3.return_value = MagicMock()
    mock_put.return_value = "s3://bucket/in.json"
    out = sf_handlers.prepare_bedrock_input(
        {
            "jobId": "j1",
            "url": "https://example.com/r",
            "language": "en",
            "model": "haiku",
            "attempt": 1,
            "recipeText": "Boil pasta.",
            "imageUrls": [],
            "conversationHistory": [],
            "validationFeedback": None,
        },
        None,
    )
    assert out["modelId"].startswith("eu.")
    assert "haiku" in out["modelId"]
    assert out["inputS3Uri"].startswith("s3://")
    assert out["outputS3Uri"].startswith("s3://")


@patch("src.api.sf_handlers._put_json")
@patch("src.api.sf_handlers._s3_client")
@patch("src.api.sf_handlers.get_payload_bucket_name")
def test_prepare_bedrock_input_nova_uses_messages_v1(mock_bucket, mock_s3, mock_put):
    mock_bucket.return_value = "bucket"
    mock_s3.return_value = MagicMock()
    mock_put.return_value = "s3://bucket/in.json"
    sf_handlers.prepare_bedrock_input(
        {
            "jobId": "j1",
            "url": "https://example.com/r",
            "language": "en",
            "model": "nova-lite",
            "attempt": 1,
            "recipeText": "Boil pasta.",
            "imageUrls": [],
            "conversationHistory": [],
            "validationFeedback": None,
        },
        None,
    )
    body = mock_put.call_args[0][2]
    assert body["schemaVersion"] == "messages-v1"
    assert body["inferenceConfig"]["maxTokens"] == 20000


@patch("src.api.sf_handlers._put_json")
@patch("src.api.sf_handlers._s3_client")
@patch("src.api.sf_handlers.get_payload_bucket_name")
def test_prepare_bedrock_input_nova_pro_caps_max_tokens(mock_bucket, mock_s3, mock_put):
    mock_bucket.return_value = "bucket"
    mock_s3.return_value = MagicMock()
    mock_put.return_value = "s3://bucket/in.json"
    sf_handlers.prepare_bedrock_input(
        {
            "jobId": "j1",
            "url": "https://example.com/r",
            "language": "en",
            "model": "nova-pro",
            "attempt": 1,
            "recipeText": "Boil pasta.",
            "imageUrls": [],
            "conversationHistory": [],
            "validationFeedback": None,
        },
        None,
    )
    body = mock_put.call_args[0][2]
    assert body["inferenceConfig"]["maxTokens"] == 10240


@patch("src.api.sf_handlers.Recipe")
@patch("src.api.sf_handlers.validate_tree_structure", return_value=[])
@patch("src.api.sf_handlers.validate_indices", return_value=[])
@patch("src.api.sf_handlers.validate_json_schema", return_value=[])
@patch("src.api.sf_handlers.postprocess_llm_recipe")
@patch("src.api.sf_handlers._extract_json_from_response")
@patch("src.api.sf_handlers._get_text_from_bedrock_output")
def test_validate_and_decide_success(
    mock_text, mock_extract, mock_pp, mock_schema, mock_idx, mock_tree, mock_recipe
):
    mock_text.return_value = '{"name":"X"}'
    mock_extract.return_value = '{"name":"X"}'
    mock_pp.return_value = MagicMock(
        ok=True, recipe={"name": "X", "steps": [], "images": []}, errors=[]
    )
    mock_recipe.return_value = MagicMock(model_dump=lambda mode="json": {"name": "X", "steps": []})

    out = sf_handlers.validate_and_decide(
        {
            "jobId": "j1",
            "url": "https://example.com/r",
            "language": "en",
            "model": "haiku",
            "attempt": 1,
            "recipeText": "x",
            "imageUrls": [],
            "outputS3Uri": "s3://b/o.json",
            "conversationHistory": [],
        },
        None,
    )
    assert out["ok"] is True
    assert out["shouldRetry"] is False
    mock_pp.assert_called_once()
    assert mock_pp.call_args.kwargs.get("source_url") == "https://example.com/r"
    assert mock_pp.call_args.kwargs.get("image_urls") == []


@patch("src.api.sf_handlers.format_validation_errors_for_llm", return_value="fix")
@patch("src.api.sf_handlers.postprocess_llm_recipe")
@patch("src.api.sf_handlers._extract_json_from_response")
@patch("src.api.sf_handlers._get_text_from_bedrock_output")
def test_validate_and_decide_retry(mock_text, mock_extract, mock_pp, mock_fmt):
    mock_text.return_value = "not json really"
    mock_extract.side_effect = ValueError("no json")
    out = sf_handlers.validate_and_decide(
        {
            "jobId": "j1",
            "url": "https://example.com/r",
            "language": "en",
            "model": "haiku",
            "attempt": 1,
            "recipeText": "x",
            "imageUrls": [],
            "outputS3Uri": "s3://b/o.json",
            "conversationHistory": [],
        },
        None,
    )
    assert out["ok"] is False
    assert out["shouldRetry"] is True
    assert out["attempt"] == 2
    assert [m["role"] for m in out["conversationHistory"]] == ["assistant"]
    assert out["conversationHistory"][0]["content"] == "not json really"


@patch("src.api.sf_handlers.format_validation_errors_for_llm", return_value="fix final steps")
@patch("src.api.sf_handlers.postprocess_llm_recipe")
@patch("src.api.sf_handlers._extract_json_from_response")
@patch("src.api.sf_handlers._get_text_from_bedrock_output")
def test_validate_and_decide_appends_user_feedback_to_history(
    mock_text, mock_extract, mock_pp, mock_fmt
):
    mock_text.return_value = "still broken"
    mock_extract.side_effect = ValueError("no json")
    prior_feedback = "Multiple final steps found"
    out = sf_handlers.validate_and_decide(
        {
            "jobId": "j1",
            "url": "https://example.com/r",
            "language": "en",
            "model": "haiku",
            "attempt": 2,
            "recipeText": "x",
            "imageUrls": [],
            "outputS3Uri": "s3://b/o.json",
            "conversationHistory": [{"role": "assistant", "content": "first answer"}],
            "validationFeedback": prior_feedback,
        },
        None,
    )
    roles = [m["role"] for m in out["conversationHistory"]]
    assert roles == ["assistant", "user", "assistant"]
    assert out["conversationHistory"][1]["content"] == sf_handlers._validation_feedback_message(
        prior_feedback
    )
    assert out["conversationHistory"][2]["content"] == "still broken"


@patch("src.api.sf_handlers._put_json")
@patch("src.api.sf_handlers._s3_client")
@patch("src.api.sf_handlers.get_payload_bucket_name")
def test_prepare_bedrock_input_keeps_user_turns_from_history(mock_bucket, mock_s3, mock_put):
    mock_bucket.return_value = "bucket"
    mock_s3.return_value = MagicMock()
    mock_put.return_value = "s3://bucket/in.json"
    user_feedback = sf_handlers._validation_feedback_message("fix final steps")
    sf_handlers.prepare_bedrock_input(
        {
            "jobId": "j1",
            "url": "https://example.com/r",
            "language": "en",
            "model": "haiku",
            "attempt": 3,
            "recipeText": "Boil pasta.",
            "imageUrls": [],
            "conversationHistory": [
                {"role": "assistant", "content": "first answer"},
                {"role": "user", "content": user_feedback},
                {"role": "assistant", "content": "second answer"},
            ],
            "validationFeedback": "still two final steps",
        },
        None,
    )
    body = mock_put.call_args[0][2]
    roles = [m["role"] for m in body["messages"]]
    assert roles == ["user", "assistant", "user", "assistant", "user"]
    assert body["messages"][2]["content"] == user_feedback
    assert "still two final steps" in body["messages"][-1]["content"]
