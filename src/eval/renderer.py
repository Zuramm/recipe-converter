"""Invoke the operator-supplied recipe renderer."""

from __future__ import annotations

import json
import subprocess
from typing import Any, Dict, Optional, Sequence

from src.services.postprocess import postprocess_llm_recipe


class RenderResult:
    """Outcome of one renderer invocation."""

    def __init__(self, ok: bool, output: str = "", error: str = "") -> None:
        self.ok = ok
        self.output = output
        self.error = error


def render_recipe(
    recipe: Optional[Dict[str, Any]],
    command: Optional[Sequence[str]],
    timeout_seconds: float = 10,
) -> RenderResult:
    """Run rendererCommand with recipe JSON on stdin. Never raises to the caller."""
    if recipe is None:
        return RenderResult(ok=False, error="No recipe to render")
    processed = postprocess_llm_recipe(recipe)
    if not processed.ok:
        message = (
            "; ".join(err.message for err in processed.errors) or "Postprocess rejected recipe"
        )
        return RenderResult(ok=False, error=message)
    recipe = processed.recipe
    if not command:
        return RenderResult(ok=False, error="No rendererCommand configured")
    try:
        completed = subprocess.run(
            list(command),
            input=json.dumps(recipe).encode("utf-8"),
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except FileNotFoundError as exc:
        return RenderResult(ok=False, error=f"Renderer not found: {exc}")
    except subprocess.TimeoutExpired:
        return RenderResult(ok=False, error=f"Renderer timed out after {timeout_seconds}s")
    except OSError as exc:
        return RenderResult(ok=False, error=f"Renderer failed to start: {exc}")

    stdout = completed.stdout.decode("utf-8", errors="replace")
    stderr = completed.stderr.decode("utf-8", errors="replace")
    if completed.returncode != 0:
        message = stderr.strip() or f"Renderer exited with code {completed.returncode}"
        return RenderResult(ok=False, error=message)
    if not stdout.strip():
        return RenderResult(ok=False, error="Renderer returned empty output")
    return RenderResult(ok=True, output=stdout)
