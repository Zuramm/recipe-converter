#!/bin/bash
# Quick script to check Lambda logs and status

echo "=== Lambda Function Status ==="
aws lambda list-functions --region eu-central-1 \
  --query "Functions[?FunctionName=='recipe-converter-api-dev-convert'].[FunctionName,LastModified,State]" \
  --output table

echo ""
echo "=== Recent Logs (last 10 minutes) ==="
aws logs tail /aws/lambda/recipe-converter-api-dev-convert \
  --region eu-central-1 \
  --since 10m \
  --format short

echo ""
echo "=== To follow logs in real-time, run: ==="
echo "aws logs tail /aws/lambda/recipe-converter-api-dev-convert --region eu-central-1 --follow --format short"

