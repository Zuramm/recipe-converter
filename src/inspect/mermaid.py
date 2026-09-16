"""Turn a structured recipe into a Mermaid stateDiagram-v2 of cooking steps."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

from src.services.validator import resolve_require


def _format_amount(amount: Any) -> str:
    if not isinstance(amount, dict):
        return ""
    value = amount.get("value")
    unit = amount.get("unit")
    if value is None:
        return ""
    text = f"{value:g}" if isinstance(value, float) else str(value)
    if unit:
        text += f" {unit}"
    return text


def _ingredient_line(item: Any) -> Optional[str]:
    if isinstance(item, str):
        text = item.strip()
        return text or None
    if not isinstance(item, dict):
        return None
    name = str(item.get("name") or "").strip()
    if not name:
        return None
    amount = _format_amount(item.get("amount"))
    return f"{amount} {name}".strip() if amount else name


def mermaid_escape(text: str) -> str:
    """Make description text safe after ``id :`` in a stateDiagram-v2 line."""
    return (
        str(text)
        .replace("#", "＃")
        .replace("`", "'")
        .replace('"', "'")
        .replace("\n", " ")
        .replace("<", "‹")
        .replace(">", "›")
    )


def _step_description(step: Mapping[str, Any]) -> str:
    """Label after the state id: step id, **title**, note, ingredients, utensils."""
    title = mermaid_escape(str(step.get("title") or "").strip() or "Untitled")
    step_id = mermaid_escape(str(step.get("id") or "").strip())
    heading = f"{step_id} **{title}**" if step_id else f"**{title}**"
    lines: List[str] = [heading]
    note = str(step.get("note") or "").strip()
    if note:
        lines.append(f"_{mermaid_escape(note)}_")
    ingredients = step.get("ingredients") or []
    if isinstance(ingredients, list):
        parts = []
        for item in ingredients:
            line = _ingredient_line(item)
            if line:
                parts.append(mermaid_escape(line))
        if parts:
            lines.append(", ".join(parts))
    utensils = step.get("utensils") or []
    if isinstance(utensils, list):
        tools = [str(u).strip() for u in utensils if str(u).strip()]
        if tools:
            lines.append("using " + ", ".join(mermaid_escape(t) for t in tools))
    return " <br> ".join(lines)


def _step_index_map(steps: Sequence[Any]) -> Dict[str, int]:
    """Map step id, title, and lowercase forms to array indexes."""
    mapping: Dict[str, int] = {}
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        for key in (step.get("id"), step.get("title")):
            if key is None or key == "":
                continue
            text = str(key).strip()
            if not text:
                continue
            mapping.setdefault(text, index)
            mapping.setdefault(text.lower(), index)
    return mapping


def _requires_indices(
    step: Mapping[str, Any], count: int, id_to_index: Dict[str, int]
) -> List[int]:
    raw = step.get("requires") or []
    if isinstance(raw, (int, float, str)):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    indices: List[int] = []
    for item in raw:
        resolved = resolve_require(item, count, id_to_index)
        if resolved is None and isinstance(item, str):
            resolved = id_to_index.get(item.strip().lower())
        if resolved is not None and 0 <= resolved < count:
            indices.append(resolved)
    return indices


def _node_id(graph_id: str, index: int) -> str:
    return f"{graph_id}s{index}" if graph_id else f"s{index}"


def recipe_to_mermaid(recipe: Mapping[str, Any], *, graph_id: str = "") -> str:
    """Build a ``stateDiagram-v2``. State id is ``s{index}``; edges follow ``requires``."""
    steps = recipe.get("steps") or []
    if not isinstance(steps, Sequence) or isinstance(steps, (str, bytes)):
        steps = []
    lines = ["stateDiagram-v2"]
    count = len(steps)
    id_to_index = _step_index_map(steps)
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            step = {}
        node = _node_id(graph_id, index)
        lines.append(f"  {node} : {_step_description(step)}")
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        for required in _requires_indices(step, count, id_to_index):
            if required != index:
                src = _node_id(graph_id, required)
                dst = _node_id(graph_id, index)
                lines.append(f"  {src} --> {dst}")
    if count == 0:
        empty = f"{graph_id}empty" if graph_id else "empty"
        lines.append(f"  {empty} : **No steps**")
    return "\n".join(lines)
