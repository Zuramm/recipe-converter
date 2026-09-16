"""Resolve inspector AWS names from the environment."""

from __future__ import annotations

import os
from typing import Mapping, Optional

import boto3

from src.inspect.models import InspectConfig


def _account_id(region: str) -> str:
    sts = boto3.client("sts", region_name=region)
    return str(sts.get_caller_identity()["Account"])


def resolve_config(
    environ: Optional[Mapping[str, str]] = None,
    account_id: Optional[str] = None,
) -> InspectConfig:
    """Build config from env, deriving ARN/bucket from STAGE + account when unset."""
    env = environ if environ is not None else os.environ
    region = env.get("AWS_REGION") or "eu-central-1"
    stage = env.get("STAGE") or "dev"
    arn = env.get("STATE_MACHINE_ARN") or ""
    bucket = env.get("PAYLOAD_BUCKET_NAME") or ""
    table = env.get("JOBS_TABLE_NAME") or f"recipe-converter-jobs-{stage}"
    if not arn or not bucket:
        account = account_id or _account_id(region)
        if not bucket:
            bucket = f"recipe-converter-payloads-{stage}-{account}"
        if not arn:
            name = f"recipe-converter-{stage}-convert"
            arn = f"arn:aws:states:{region}:{account}:stateMachine:{name}"
    return InspectConfig(
        region=region,
        state_machine_arn=arn,
        payload_bucket=bucket,
        jobs_table=table,
        stage=stage,
    )


def execution_arn_from_name(state_machine_arn: str, name: str) -> str:
    """Derive an execution ARN from a state machine ARN and execution name."""
    prefix, separator, sm_name = state_machine_arn.partition(":stateMachine:")
    if not separator:
        raise ValueError(f"Not a state machine ARN: {state_machine_arn}")
    return f"{prefix}:execution:{sm_name}:{name}"
