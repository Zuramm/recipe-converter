#!/usr/bin/env python3
"""Script to clear recipe cache (DynamoDB jobs table)."""

import os
import sys
from pathlib import Path
from botocore.exceptions import ClientError

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.utils.dynamodb import get_dynamodb_client, get_jobs_table_name  # noqa: E402
from src.utils.logging import get_logger  # noqa: E402

logger = get_logger(__name__)


def clear_all_jobs():
    """Delete all jobs from the DynamoDB table."""
    try:
        dynamodb = get_dynamodb_client()
        table_name = get_jobs_table_name()

        logger.info(f"Clearing all jobs from table: {table_name}")

        # Use scan to get all items (for small tables, this is fine)
        # For larger tables, you might want to use pagination
        response = dynamodb.scan(TableName=table_name)
        items = response.get("Items", [])

        if not items:
            print(f"No jobs found in table {table_name}")
            return 0

        print(f"Found {len(items)} job(s) to delete")

        # Delete each item
        deleted_count = 0
        for item in items:
            job_id = item["jobId"]["S"]
            try:
                dynamodb.delete_item(
                    TableName=table_name,
                    Key={"jobId": {"S": job_id}},
                )
                deleted_count += 1
                if deleted_count % 10 == 0:
                    print(f"Deleted {deleted_count}/{len(items)} jobs...")
            except ClientError as e:
                logger.error(f"Failed to delete job {job_id}", extra={"error": str(e)})
                print(f"Error deleting job {job_id}: {e}")

        print(f"Successfully deleted {deleted_count} job(s)")
        return deleted_count

    except ValueError as e:
        print(f"Error: {e}")
        print("Make sure JOBS_TABLE_NAME environment variable is set")
        return 1
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        error_msg = e.response.get("Error", {}).get("Message", str(e))
        print(f"AWS Error ({error_code}): {error_msg}")
        return 1
    except Exception as e:
        logger.error("Unexpected error clearing cache", extra={"error": str(e)})
        print(f"Unexpected error: {e}")
        return 1


def clear_job_by_id(job_id: str):
    """Delete a specific job by jobId."""
    try:
        dynamodb = get_dynamodb_client()
        table_name = get_jobs_table_name()

        logger.info(f"Deleting job {job_id} from table: {table_name}")

        dynamodb.delete_item(
            TableName=table_name,
            Key={"jobId": {"S": job_id}},
        )

        print(f"Successfully deleted job {job_id}")
        return 0

    except ValueError as e:
        print(f"Error: {e}")
        print("Make sure JOBS_TABLE_NAME environment variable is set")
        return 1
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        if error_code == "ResourceNotFoundException":
            print(f"Job {job_id} not found")
        else:
            error_msg = e.response.get("Error", {}).get("Message", str(e))
            print(f"AWS Error ({error_code}): {error_msg}")
        return 1
    except Exception as e:
        logger.error("Unexpected error deleting job", extra={"error": str(e), "job_id": job_id})
        print(f"Unexpected error: {e}")
        return 1


def main():
    """Main entry point."""
    if len(sys.argv) > 1:
        # Delete specific job by ID
        job_id = sys.argv[1]
        print(f"Deleting job: {job_id}")
        return clear_job_by_id(job_id)
    else:
        # Delete all jobs
        print("This will delete ALL jobs from the DynamoDB table.")
        print(f"Table: {os.getenv('JOBS_TABLE_NAME', 'Not set')}")
        response = input("Are you sure? (yes/no): ")
        if response.lower() == "yes":
            return clear_all_jobs()
        else:
            print("Cancelled.")
            return 0


if __name__ == "__main__":
    sys.exit(main())
