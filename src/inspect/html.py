"""HTML pages for the Step Functions run inspector."""

from __future__ import annotations

import html
import json
from datetime import datetime
from typing import Optional
from urllib.parse import quote, urlencode

from src.inspect.chat import render_message_html, try_recipe_html
from src.inspect.models import ChatTurn, ChatView, ExecutionList

PAGE_CSS = """
 body { font-family: sans-serif; margin: 1.5rem; color: #111; background: #fafafa; }
 table { border-collapse: collapse; width: 100%; background: #fff; }
 th, td { border: 1px solid #ccc; padding: 0.4rem 0.7rem; text-align: left; }
 a { color: #0645ad; }
 .ok { color: #060; font-weight: 600; }
 .failed { color: #a00; font-weight: 600; }
 .running { color: #840; font-weight: 600; }
 .unknown, .timed { color: #555; }
 .meta { color: #555; margin: 0.3rem 0 1rem; }
 .notice { background: #fff3cd; border: 1px solid #e6d089; padding: 0.6rem 0.8rem; }
 .error { color: #a00; }
 .chat { max-width: 100%; }
 .bubble { margin: 0.8rem 0; padding: 0.8rem 1rem; border-radius: 8px; background: #fff;
           border: 1px solid #ddd; }
 .bubble.user { background: #eef4ff; }
 .bubble.assistant { background: #fff; }
 .role { font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.04em; color: #666;
         margin: 0 0 0.4rem; }
 .prose { white-space: pre-wrap; margin: 0.3rem 0; }
 pre { white-space: pre-wrap; overflow-x: auto; }
 .mermaid-source, .recipe-json { margin: 0.4rem 0 0; padding: 0.75rem; background: #f4f4f4;
                   font-size: 0.8rem; line-height: 1.35; }
 details { margin: 0.4rem 0; }
 .back { margin-bottom: 1rem; display: inline-block; }
"""


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _format_date(value: Optional[datetime]) -> str:
    if value is None:
        return "—"
    if getattr(value, "tzinfo", None):
        return value.strftime("%Y-%m-%d %H:%M:%S %Z").strip()
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _outcome_class(outcome: str) -> str:
    if outcome == "ok":
        return "ok"
    if outcome == "failed":
        return "failed"
    if outcome == "running":
        return "running"
    if outcome in ("timed out", "aborted"):
        return "timed"
    return "unknown"


def render_error_html(message: str) -> str:
    return _page("Inspector error", f"<h1>Error</h1><p class='error'>{_esc(message)}</p>")


def _page(title: str, body: str, mermaid: bool = False) -> str:
    scripts = ""
    if mermaid:
        scripts = """
<script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
<script>
mermaid.initialize({ startOnLoad: false, securityLevel: "loose" });
mermaid.run();
</script>
"""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/>
<title>{_esc(title)}</title>
<style>{PAGE_CSS}</style>
</head><body>
{body}
{scripts}
</body></html>
"""


def render_list_html(page: ExecutionList) -> str:
    rows = []
    for row in page.rows:
        chat_href = f"/execution/{quote(row.name, safe='-')}"
        url_cell = "—"
        if row.url:
            url_cell = (
                f'<a href="{_esc(row.url)}" target="_blank" rel="noreferrer">'
                f"{_esc(row.url)}</a>"
            )
        css = _outcome_class(row.outcome)
        rows.append(
            "<tr>"
            f'<td><a href="{_esc(chat_href)}">{_esc(_format_date(row.start_date))}</a></td>'
            f"<td>{url_cell}</td>"
            f'<td class="{css}">{_esc(row.outcome)}</td>'
            f'<td><a href="{_esc(chat_href)}">chat</a></td>'
            "</tr>"
        )
    next_link = ""
    if page.next_token:
        query = urlencode({"next": page.next_token})
        next_link = f'<p><a href="/?{query}">Next page</a></p>'
    empty = ""
    if not rows:
        empty = "<p>No executions found.</p>"
    body = f"""
<h1>Step Functions conversions</h1>
<p class="meta">Date, source URL, and conversion outcome. Click a row to open the chat.</p>
<table>
<thead><tr><th>Date</th><th>URL</th><th>Result</th><th></th></tr></thead>
<tbody>
{"".join(rows)}
</tbody>
</table>
{empty}
{next_link}
"""
    return _page("Step Functions conversions", body)


def _turn_html(turn: ChatTurn) -> str:
    inner = render_message_html(turn.text)
    if turn.collapse:
        inner = f"<details><summary>Source prompt</summary>{inner}</details>"
    return (
        f'<section class="bubble {html.escape(turn.role)}">'
        f'<p class="role">{html.escape(turn.role)}</p>{inner}</section>'
    )


def render_chat_html(view: ChatView) -> str:
    notice = f'<p class="notice">{_esc(view.notice)}</p>' if view.notice else ""
    error = f'<p class="error">{_esc(view.error)}</p>' if view.error else ""
    url = "—"
    if view.url:
        url = f'<a href="{_esc(view.url)}" target="_blank" rel="noreferrer">{_esc(view.url)}</a>'
    system = ""
    if view.system_prompt:
        system = (
            "<details><summary>System prompt</summary>"
            f"<pre>{_esc(view.system_prompt)}</pre></details>"
        )
    turns = "".join(_turn_html(turn) for turn in view.turns)
    fallback = ""
    if not view.turns and view.recipe:
        mermaid = try_recipe_html(json.dumps(view.recipe, ensure_ascii=False))
        fallback = f"<h2>Job result</h2>{mermaid or ''}"
    elif not view.turns and not view.recipe:
        fallback = "<p>No chat or recipe is available for this run.</p>"
    css = _outcome_class(view.outcome)
    body = f"""
<p class="back"><a href="/">← All runs</a></p>
<h1>Conversion chat</h1>
<p class="meta">{_esc(_format_date(view.start_date))} · {url} ·
<span class="{css}">{_esc(view.outcome)}</span></p>
{notice}
{error}
{system}
<div class="chat">
{turns}
{fallback}
</div>
"""
    needs_mermaid = 'class="mermaid"' in turns or 'class="mermaid"' in fallback
    return _page(f"Chat {view.name}", body, mermaid=needs_mermaid)
