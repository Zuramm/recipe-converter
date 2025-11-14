"""DynamoDB client initialization and utilities."""

import os
from typing import Optional

import boto3
from botocore.client import BaseClient

from src.utils.logging import get_logger

logger = get_logger(__name__)

# Global DynamoDB client (initialized lazily)
_dynamodb_client: Optional[BaseClient] = None


def get_dynamodb_client() -> BaseClient:
    """
    Get or create DynamoDB client instance.

    Returns:
        boto3 DynamoDB client
    """
    global _dynamodb_client

    if _dynamodb_client is None:
        region = os.getenv("AWS_REGION", "eu-central-1")
        _dynamodb_client = boto3.client("dynamodb", region_name=region)
        logger.info("DynamoDB client initialized", extra={"region": region})

    return _dynamodb_client


def get_jobs_table_name() -> str:
    """
    Get the DynamoDB table name for jobs from environment variables.

    Returns:
        Table name string

    Raises:
        ValueError: If JOBS_TABLE_NAME environment variable is not set
    """
    table_name = os.getenv("JOBS_TABLE_NAME")
    if not table_name:
        raise ValueError("JOBS_TABLE_NAME environment variable is not set")
    return table_name
