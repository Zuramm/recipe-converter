"""Unit tests for inspector HTML pages."""

import json
from datetime import datetime, timezone

from src.inspect.html import render_chat_html, render_list_html
from src.inspect.models import ChatTurn, ChatView, ExecutionList, ExecutionRow

RECIPE = {
    "name": "Strips",
    "steps": [
        {
            "title": "Cut",
            "note": "thin",
            "ingredients": [{"name": "turkey", "amount": {"value": 300, "unit": "Gram"}}],
            "utensils": ["knife"],
            "requires": [],
        },
        {
            "title": "Fry",
            "note": "",
            "ingredients": [],
            "utensils": ["pan"],
            "requires": [0],
        },
    ],
}


def test_list_html_shows_date_url_and_job_failure():
    page = ExecutionList(
        rows=[
            ExecutionRow(
                name="job-abc",
                execution_arn="arn",
                job_id="abc",
                start_date=datetime(2026, 9, 16, 12, 30, tzinfo=timezone.utc),
                url="https://example.com/r",
                outcome="failed",
            )
        ]
    )
    html = render_list_html(page)
    assert "https://example.com/r" in html
    assert "failed" in html
    assert "/execution/job-abc" in html
    assert "2026-09-16" in html


def test_chat_html_renders_fenced_recipe_as_mermaid():
    view = ChatView(
        name="job-abc",
        job_id="abc",
        url="https://example.com/r",
        outcome="ok",
        start_date=datetime(2026, 9, 16, tzinfo=timezone.utc),
        turns=[
            ChatTurn(
                role="assistant",
                text="Here:\n```json\n" + json.dumps(RECIPE) + "\n```",
            )
        ],
    )
    html = render_chat_html(view)
    assert 'class="mermaid"' in html
    assert "```json" not in html
    assert "**Cut**" in html
    assert "mermaid.min.js" in html
    assert "--&gt;" in html
    assert "using pan" in html
    assert "mermaid-source" in html
    assert "stateDiagram-v2" in html


def test_chat_html_fallback_recipe_when_no_turns():
    view = ChatView(
        name="job-abc",
        job_id="abc",
        url=None,
        outcome="ok",
        start_date=None,
        notice="Bedrock payloads expired and no chat could be rebuilt.",
        recipe=RECIPE,
    )
    html = render_chat_html(view)
    assert "payloads expired" in html
    assert 'class="mermaid"' in html
    assert "Job result" in html
