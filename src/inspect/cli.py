"""CLI for the local Step Functions conversion inspector."""

from __future__ import annotations

import argparse
import os
from typing import Optional, Sequence

import boto3

from src.inspect.aws import InspectStore
from src.inspect.config import resolve_config
from src.inspect.server import serve_inspect


def build_store(environ: Optional[dict] = None) -> InspectStore:
    config = resolve_config(environ=environ)
    region = config.region
    return InspectStore(
        sfn=boto3.client("stepfunctions", region_name=region),
        s3=boto3.client("s3", region_name=region),
        dynamodb=boto3.client("dynamodb", region_name=region),
        config=config,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m src.inspect",
        description="List recent Step Functions conversion runs and inspect their chats",
    )
    parser.add_argument("--port", type=int, default=8766, help="Local HTTP port (default 8766)")
    parser.add_argument(
        "--stage",
        default=None,
        help="Stack stage used to derive ARN/bucket when env vars are unset (default: STAGE or dev)",
    )
    args = parser.parse_args(argv)
    environ = dict(os.environ)
    if args.stage:
        environ["STAGE"] = args.stage
    store = build_store(environ)
    serve_inspect(store, port=args.port)
    return 0
