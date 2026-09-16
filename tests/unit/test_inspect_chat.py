"""Unit tests for chat reconstruction and recipe-fence rendering."""

import json

from src.inspect.chat import (
    flatten_message_content,
    render_message_html,
    turns_from_attempts,
    turns_from_history_payloads,
)
from src.inspect.models import AttemptPayload

RECIPE = {
    "name": "Strips",
    "steps": [
        {
            "title": "Cut",
            "note": "thin",
            "ingredients": [{"name": "turkey", "amount": {"value": 300, "unit": "Gram"}}],
            "utensils": ["knife"],
            "requires": [],
        }
    ],
}


def test_flatten_nova_and_anthropic_content():
    assert flatten_message_content("hello") == "hello"
    assert flatten_message_content([{"text": "nova"}, {"text": "blocks"}]) == "nova\nblocks"


def test_turns_from_anthropic_attempt():
    recipe_text = json.dumps(RECIPE)
    system, turns = turns_from_attempts(
        [
            AttemptPayload(
                attempt=1,
                input_body={
                    "system": "Be careful",
                    "messages": [{"role": "user", "content": "Convert this recipe"}],
                },
                output_body={"content": [{"type": "text", "text": recipe_text}]},
            )
        ]
    )
    assert system == "Be careful"
    assert turns[0].role == "user"
    assert turns[0].collapse is True
    assert turns[0].text == "Convert this recipe"
    assert turns[1].role == "assistant"
    assert turns[1].text == recipe_text


def test_turns_from_nova_attempt():
    system, turns = turns_from_attempts(
        [
            AttemptPayload(
                attempt=1,
                input_body={
                    "schemaVersion": "messages-v1",
                    "system": [{"text": "sys"}],
                    "messages": [{"role": "user", "content": [{"text": "hello recipe"}]}],
                },
                output_body={"output": {"message": {"content": [{"text": '{"steps": []}'}]}}},
            )
        ]
    )
    assert system == "sys"
    assert turns[0].text == "hello recipe"
    assert turns[1].text == '{"steps": []}'


def test_retry_attempt_uses_last_user_message():
    _, turns = turns_from_attempts(
        [
            AttemptPayload(
                attempt=1,
                input_body={"messages": [{"role": "user", "content": "first prompt"}]},
                output_body={"content": [{"type": "text", "text": "bad json"}]},
            ),
            AttemptPayload(
                attempt=2,
                input_body={
                    "messages": [
                        {"role": "user", "content": "first prompt"},
                        {"role": "assistant", "content": "bad json"},
                        {"role": "user", "content": "fix the requires array"},
                    ]
                },
                output_body={"content": [{"type": "text", "text": '{"steps": []}'}]},
            ),
        ]
    )
    assert [turn.role for turn in turns] == ["user", "assistant", "user", "assistant"]
    assert turns[2].text == "fix the requires array"
    assert turns[2].collapse is False


def test_render_message_replaces_fenced_recipe_with_mermaid():
    fenced = "Here is the recipe:\n```json\n" + json.dumps(RECIPE) + "\n```\nDone."
    html = render_message_html(fenced)
    assert 'class="mermaid"' in html
    assert "```json" not in html
    assert "**Cut**" in html
    assert "mermaid-source" in html
    assert "Mermaid source" in html
    assert "Recipe JSON" in html
    assert "recipe-json" in html
    assert "<details" in html
    assert "stateDiagram-v2" in html
    assert "Here is the recipe" in html
    assert "Done." in html


def test_render_message_whole_json_object():
    html = render_message_html(json.dumps(RECIPE))
    assert 'class="mermaid"' in html
    assert "```" not in html


def test_render_message_keeps_invalid_fence():
    html = render_message_html("```json\n{not json}\n```")
    assert "```json" in html
    assert 'class="mermaid"' not in html


def test_turns_from_history_payloads():
    system, turns, url, truncated = turns_from_history_payloads(
        [
            (
                json.dumps(
                    {
                        "userPrompt": "PROMPT",
                        "url": "https://example.com/r",
                        "systemPrompt": "SYS",
                    }
                ),
                False,
            )
        ],
        [
            (
                json.dumps(
                    {
                        "conversationHistory": [{"role": "assistant", "content": "ASSIST"}],
                        "url": "https://example.com/r",
                    }
                ),
                False,
            )
        ],
    )
    assert system == "SYS"
    assert url == "https://example.com/r"
    assert truncated is False
    assert turns[0].text == "PROMPT"
    assert turns[1].text == "ASSIST"
