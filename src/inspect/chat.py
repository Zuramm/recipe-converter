"""Rebuild conversion chats and replace recipe JSON with Mermaid graphs."""

from __future__ import annotations

import html
import json
import re
from itertools import count
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.inspect.mermaid import recipe_to_mermaid
from src.inspect.models import AttemptPayload, ChatTurn
from src.services.bedrock_client import BedrockAPIError, extract_bedrock_text

_graph_ids = count(1)

FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def flatten_message_content(content: Any) -> str:
    """Flatten Anthropic string or Nova content-block message content to text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and "text" in block:
                parts.append(str(block.get("text") or ""))
        return "\n".join(part for part in parts if part)
    return str(content)


def extract_system_prompt(body: Dict[str, Any]) -> Optional[str]:
    """Read the system prompt from an Anthropic or Nova Bedrock request body."""
    system = body.get("system")
    text = flatten_message_content(system)
    return text or None


def extract_assistant_text(body: Optional[Dict[str, Any]]) -> str:
    """Read assistant text from a Bedrock InvokeModel output body."""
    if not body:
        return ""
    try:
        return extract_bedrock_text(body)
    except BedrockAPIError, TypeError, ValueError, json.JSONDecodeError:
        return ""


def _user_messages(body: Dict[str, Any]) -> List[str]:
    texts: List[str] = []
    for message in body.get("messages") or []:
        if not isinstance(message, dict):
            continue
        if message.get("role") != "user":
            continue
        text = flatten_message_content(message.get("content"))
        if text:
            texts.append(text)
    return texts


def turns_from_attempts(attempts: Sequence[AttemptPayload]) -> Tuple[Optional[str], List[ChatTurn]]:
    """Linear chat from S3 attempt input/output JSON, oldest attempt first."""
    ordered = sorted(attempts, key=lambda item: item.attempt)
    turns: List[ChatTurn] = []
    system_prompt: Optional[str] = None
    for index, attempt in enumerate(ordered):
        if system_prompt is None:
            system_prompt = extract_system_prompt(attempt.input_body)
        users = _user_messages(attempt.input_body)
        if index == 0:
            if users:
                turns.append(ChatTurn(role="user", text=users[0], collapse=True))
        elif users:
            turns.append(ChatTurn(role="user", text=users[-1]))
        assistant = extract_assistant_text(attempt.output_body)
        if assistant:
            turns.append(ChatTurn(role="assistant", text=assistant))
    return system_prompt, turns


def _parse_json_object(raw: Any) -> Optional[Dict[str, Any]]:
    if isinstance(raw, dict):
        return raw
    if not raw or not isinstance(raw, str):
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def turns_from_history_payloads(
    prepares: Sequence[Tuple[Any, bool]],
    validates: Sequence[Tuple[Any, bool]],
) -> Tuple[Optional[str], List[ChatTurn], Optional[str], bool]:
    """Rebuild chat from PrepareBedrockInput / ValidateAndDecide outputs.

    Each item is ``(payload, truncated)``. Returns system prompt, turns, URL, and
    whether any payload was truncated.
    """
    turns: List[ChatTurn] = []
    system_prompt: Optional[str] = None
    url: Optional[str] = None
    truncated_any = False
    count = max(len(prepares), len(validates))
    for index in range(count):
        prep_raw, prep_trunc = prepares[index] if index < len(prepares) else (None, False)
        val_raw, val_trunc = validates[index] if index < len(validates) else (None, False)
        truncated_any = truncated_any or bool(prep_trunc) or bool(val_trunc)
        prep = _parse_json_object(prep_raw) or {}
        val = _parse_json_object(val_raw) or {}
        if system_prompt is None:
            system_prompt = extract_system_prompt(prep) or (
                str(prep.get("systemPrompt") or "") or None
            )
        if url is None:
            candidate = prep.get("url") or val.get("url")
            if candidate:
                url = str(candidate)
        if index == 0:
            prompt = flatten_message_content(prep.get("userPrompt")) or (
                _user_messages(prep)[0] if _user_messages(prep) else ""
            )
            if prompt:
                turns.append(ChatTurn(role="user", text=prompt, collapse=True))
        else:
            feedback = prep.get("validationFeedback")
            if feedback:
                turns.append(ChatTurn(role="user", text=str(feedback)))
        history = val.get("conversationHistory") or []
        if isinstance(history, list) and history:
            last = history[-1]
            if isinstance(last, dict):
                text = flatten_message_content(last.get("content"))
                if text:
                    turns.append(ChatTurn(role="assistant", text=text))
    return system_prompt, turns, url, truncated_any


def _prose_html(text: str) -> str:
    if not text.strip():
        return ""
    return f'<p class="prose">{html.escape(text).replace(chr(10), "<br>")}</p>'


def try_recipe_html(json_text: str) -> Optional[str]:
    """Render recipe JSON as a Mermaid diagram, or None if it is not a recipe."""
    try:
        obj = json.loads(json_text)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict) or "steps" not in obj:
        return None
    source = recipe_to_mermaid(obj, graph_id=f"g{next(_graph_ids)}")
    # Escape ``<`` so labels' ``<br>`` stay text, but leave ``>`` so Mermaid
    # still sees ``-->`` arrows (html.escape would turn them into ``--&gt;``).
    embedded = source.replace("&", "&amp;").replace("<", "&lt;")
    displayed = html.escape(source)
    raw_json = html.escape(json.dumps(obj, indent=2, ensure_ascii=False))
    return (
        '<div class="mermaid-block">'
        f'<pre class="mermaid">{embedded}</pre>'
        '<details class="recipe-json-wrap">'
        "<summary>Recipe JSON</summary>"
        f'<pre class="recipe-json">{raw_json}</pre>'
        "</details>"
        '<details class="mermaid-source-wrap">'
        "<summary>Mermaid source</summary>"
        f'<pre class="mermaid-source">{displayed}</pre>'
        "</details>"
        "</div>"
    )


def render_message_html(text: str) -> str:
    """Escape chat text and replace recipe JSON (fenced or whole message) with Mermaid."""
    if not text:
        return ""
    stripped = text.strip()
    if not FENCE_RE.search(text):
        rendered = try_recipe_html(stripped)
        if rendered:
            return rendered
        return _prose_html(text)

    parts: List[str] = []
    pos = 0
    for match in FENCE_RE.finditer(text):
        if match.start() > pos:
            parts.append(_prose_html(text[pos : match.start()]))
        body = match.group(1).strip()
        rendered = try_recipe_html(body)
        if rendered:
            parts.append(rendered)
        else:
            parts.append(f"<pre>{html.escape(match.group(0))}</pre>")
        pos = match.end()
    if pos < len(text):
        parts.append(_prose_html(text[pos:]))
    return "".join(part for part in parts if part)


def history_event_output(event: Dict[str, Any]) -> Tuple[Optional[str], bool]:
    """Return (output JSON string, truncated) from a Task/Lambda succeeded event."""
    details = event.get("taskSucceededEventDetails") or event.get(
        "lambdaFunctionSucceededEventDetails"
    )
    if not details:
        return None, False
    output = details.get("output")
    output_details = details.get("outputDetails") or {}
    truncated = bool(output_details.get("truncated"))
    return output, truncated


def group_history_payloads(
    events: Iterable[Dict[str, Any]],
) -> Tuple[List[Tuple[Any, bool]], List[Tuple[Any, bool]], Optional[str]]:
    """Collect PrepareBedrockInput and ValidateAndDecide outputs from history."""
    prepares: List[Tuple[Any, bool]] = []
    validates: List[Tuple[Any, bool]] = []
    url: Optional[str] = None
    entered: Optional[str] = None
    for event in events:
        event_type = event.get("type")
        if event_type == "TaskStateEntered":
            entered = (event.get("stateEnteredEventDetails") or {}).get("name")
            continue
        if event_type not in ("TaskSucceeded", "LambdaFunctionSucceeded"):
            continue
        output, truncated = history_event_output(event)
        if entered == "PrepareBedrockInput":
            prepares.append((output, truncated))
        elif entered == "ValidateAndDecide":
            validates.append((output, truncated))
        elif entered == "CheckAndMarkProcessing" and output and not truncated:
            data = _parse_json_object(output) or {}
            if data.get("url"):
                url = str(data["url"])
    return prepares, validates, url
