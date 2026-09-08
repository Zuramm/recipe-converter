"""Filesystem persistence for eval cases and runs."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional
from urllib.parse import unquote

from src.eval.aggregates import compute_aggregates
from src.eval.models import EvalCase, EvalConfig, EvalRun, HumanGrade

SYSTEM_SECTION_MARKER = "===SYSTEM==="
USER_SECTION_MARKER = "===USER==="


class PromptLoadError(ValueError):
    """Raised when a conversion prompt file cannot be used."""


@dataclass(frozen=True)
class PromptTemplate:
    """Conversion prompt loaded from disk.

    ``user`` is sent as the user message and is interpolated with
    ``{recipe}``, ``{url}``, and ``{language}``. ``system`` is sent as the
    API system message and is not interpolated.
    """

    user: str
    system: Optional[str] = None


def repo_root() -> Path:
    """Return the repository root (parent of src/)."""
    return Path(__file__).resolve().parents[2]


def cases_dir(root: Optional[Path] = None) -> Path:
    return (root or repo_root()) / "evals" / "cases"


def runs_dir(root: Optional[Path] = None) -> Path:
    return (root or repo_root()) / "evals" / "runs"


def config_path(root: Optional[Path] = None) -> Path:
    return (root or repo_root()) / "evals" / "config.json"


def public_dir(root: Optional[Path] = None) -> Path:
    return (root or repo_root()) / "evals" / "public"


def get_public_file(url_path: str, root: Optional[Path] = None) -> Optional[Path]:
    """Resolve a URL path to a file under evals/public, or None if missing/unsafe."""
    relative = unquote(url_path).lstrip("/")
    if not relative:
        return None
    base = public_dir(root).resolve()
    candidate = (base / relative).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    return None


def load_config(root: Optional[Path] = None) -> EvalConfig:
    path = config_path(root)
    if not path.is_file():
        return EvalConfig()
    data = json.loads(path.read_text(encoding="utf-8"))
    return EvalConfig.model_validate(data)


def load_cases(directory: Optional[Path] = None) -> List[EvalCase]:
    """Load and validate all JSON cases in a directory."""
    path = directory or cases_dir()
    if not path.is_dir():
        return []
    cases: List[EvalCase] = []
    for file_path in sorted(path.glob("*.json")):
        data = json.loads(file_path.read_text(encoding="utf-8"))
        case = EvalCase.model_validate(data)
        if case.case_id != file_path.stem:
            raise ValueError(
                f"caseId {case.case_id!r} does not match filename stem {file_path.stem!r}"
            )
        cases.append(case)
    return cases


def current_git_commit(root: Optional[Path] = None) -> Optional[str]:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root or repo_root(),
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def allocate_run_id(
    model: str, when: Optional[datetime] = None, root: Optional[Path] = None
) -> str:
    """Allocate a unique run id: YYYYMMDDTHHMMSSZ-<model> with -2, -3 suffixes if needed."""
    stamp = (when or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    base = f"{stamp}-{model}"
    directory = runs_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    candidate = base
    suffix = 2
    while (directory / candidate).exists():
        candidate = f"{base}-{suffix}"
        suffix += 1
    (directory / candidate).mkdir(parents=True, exist_ok=False)
    return candidate


def run_json_path(run_id: str, root: Optional[Path] = None) -> Path:
    return runs_dir(root) / run_id / "run.json"


def save_run(run: EvalRun, root: Optional[Path] = None) -> Path:
    """Atomically write run.json and refresh aggregates."""
    run.aggregates = compute_aggregates(run.cases)
    path = run_json_path(run.run_id, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = run.model_dump(mode="json", by_alias=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def load_run(run_id: str, root: Optional[Path] = None) -> EvalRun:
    path = run_json_path(run_id, root)
    if not path.is_file():
        raise FileNotFoundError(f"run not found: {run_id}")
    data = json.loads(path.read_text(encoding="utf-8"))
    return EvalRun.model_validate(data)


def save_human_grade(
    run_id: str,
    case_id: str,
    score: int,
    comment: str = "",
    root: Optional[Path] = None,
) -> EvalRun:
    """Write or replace a human grade and persist the run."""
    run = load_run(run_id, root)
    grade = HumanGrade(score=score, comment=comment or "", graded_at=datetime.now(timezone.utc))
    found = False
    for case in run.cases:
        if case.case_id == case_id:
            case.human_grade = grade
            found = True
            break
    if not found:
        raise KeyError(f"case not found in run: {case_id}")
    save_run(run, root)
    return run


def resolve_prompt_path(path: Path, *, base: Path) -> Path:
    """Resolve a prompt path. Relative paths are interpreted against *base*."""
    path = path.expanduser()
    if path.is_absolute():
        return path
    return (base / path).resolve()


def _split_prompt_sections(text: str, path: Path) -> PromptTemplate:
    """Split an optional ===SYSTEM=== / ===USER=== file into sections."""
    has_system = SYSTEM_SECTION_MARKER in text
    has_user = USER_SECTION_MARKER in text
    if not has_system and not has_user:
        return PromptTemplate(user=text, system=None)
    if has_system and not has_user:
        raise PromptLoadError(
            f"prompt file has {SYSTEM_SECTION_MARKER} but no {USER_SECTION_MARKER} in {path}"
        )
    before_user, user = text.split(USER_SECTION_MARKER, 1)
    system: Optional[str] = None
    if has_system:
        if SYSTEM_SECTION_MARKER not in before_user:
            raise PromptLoadError(
                f"prompt file must place {SYSTEM_SECTION_MARKER} before "
                f"{USER_SECTION_MARKER} in {path}"
            )
        _, system_body = before_user.split(SYSTEM_SECTION_MARKER, 1)
        system = system_body.strip()
        if not system:
            raise PromptLoadError(f"prompt file system section is empty: {path}")
    user = user.strip()
    if not user:
        raise PromptLoadError(f"prompt file user section is empty: {path}")
    return PromptTemplate(user=user, system=system)


def _validate_user_template(user: str, path: Path) -> None:
    """Required placeholder: {recipe}. Optional: {url}, {language}."""
    if "{recipe}" not in user:
        raise PromptLoadError(f"prompt file must contain {{recipe}} placeholder: {path}")
    try:
        user.format(recipe="__probe__", url="https://example.com", language="en")
    except KeyError as exc:
        raise PromptLoadError(
            f"prompt file has unknown placeholder {exc} in {path}. "
            "Use {{ and }} for literal braces in JSON examples in the user section."
        ) from exc
    except ValueError as exc:
        raise PromptLoadError(f"prompt file has invalid format syntax in {path}: {exc}") from exc


def load_prompt_template(path: Path) -> PromptTemplate:
    """
    Load a conversion prompt template from disk.

    A plain file is the user message. Optional markers split system and user:

        ===SYSTEM===
        static instructions (not interpolated)
        ===USER===
        template with {recipe}, optional {url} and {language}

    Required placeholder in the user section: {recipe}.
    Literal braces in the user section must be doubled ({{ and }}).
    """
    if not path.is_file():
        raise PromptLoadError(f"prompt file not found: {path}")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise PromptLoadError(f"prompt file is empty: {path}")
    template = _split_prompt_sections(text, path)
    _validate_user_template(template.user, path)
    return template
