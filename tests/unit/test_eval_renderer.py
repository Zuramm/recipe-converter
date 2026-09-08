"""Unit tests for the operator recipe renderer."""

import sys

from src.eval.renderer import render_recipe


def test_missing_command_is_a_render_error():
    result = render_recipe({"name": "Pasta"}, None)
    assert result.ok is False
    assert "rendererCommand" in result.error


def test_nonzero_exit_leaves_error_not_exception():
    result = render_recipe({"name": "Pasta"}, [sys.executable, "-c", "raise SystemExit(2)"])
    assert result.ok is False
    assert result.error


def test_timeout_is_a_render_error():
    result = render_recipe(
        {"name": "Pasta"},
        [sys.executable, "-c", "import time; time.sleep(5)"],
        timeout_seconds=0.2,
    )
    assert result.ok is False
    assert "timed out" in result.error.lower()


def test_postprocess_reject_is_a_render_error():
    result = render_recipe(
        {"name": "Pasta", "steps": "nope"},
        [sys.executable, "-c", "import sys; sys.stdout.write('ok')"],
    )
    assert result.ok is False
    assert "steps must be an array" in result.error


def test_success_returns_stdout():
    result = render_recipe(
        {"name": "Pasta"},
        [sys.executable, "-c", "import sys; sys.stdout.write('<p>Pasta</p>')"],
    )
    assert result.ok is True
    assert "Pasta" in result.output
