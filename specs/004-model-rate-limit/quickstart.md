# Quickstart: Model Selection with Weighted Rate Limiting

**Feature**: Model Selection with Weighted Rate Limiting  
**Date**: 2025-01-27

## Overview

The model selection feature allows users to choose between "haiku" (faster, cost-effective) and "sonet" (higher quality) AI models for recipe conversion. The system implements weighted rate limiting where haiku requests consume less of the rate limit budget than sonet requests, enabling more efficient resource allocation.

## Key Concepts

1. **Model Selection**: Optional `model` parameter in conversion requests ("haiku" or "sonet")
2. **Default Behavior**: If `model` not specified, defaults to "sonet" (backward compatible)
3. **Weighted Rate Limiting**: 
   - Haiku requests: 1.0 point per request
   - Sonet requests: 2.0 points per request
   - Budget: 10.0 points per minute per IP address
4. **Resource Efficiency**: Users can make 2x more haiku requests than sonet within the same time window

## API Endpoints

### 1. Submit Conversion Job with Model Selection

**Endpoint**: `POST /convert`

**Request - Default (Sonet)**:
```json
{
  "url": "https://example.com/recipes/chocolate-cake",
  "id": "recipe-123",
  "language": "en"
}
```

**Request - Haiku Model**:
```json
{
  "url": "https://example.com/recipes/chocolate-cake",
  "id": "recipe-123",
  "language": "en",
  "model": "haiku"
}
```

**Request - Sonet Model (Explicit)**:
```json
{
  "url": "https://example.com/recipes/chocolate-cake",
  "id": "recipe-123",
  "language": "en",
  "model": "sonet"
}
```

**Response** (200 OK):
```json
{
  "jobId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "message": "Job submitted successfully. Poll /status/{jobId} to check progress."
}
```

**Error Responses**:
- `400`: Invalid request (invalid model value, missing fields, invalid format)
- `429`: Rate limit exceeded (weighted consumption exceeds budget)
- `500`: Internal server error

**Rate Limit Headers** (429 response):
- `X-RateLimit-Limit: 10.0` (budget in points per minute)
- `X-RateLimit-Remaining: 2.0` (remaining budget in current window)
- `Retry-After: 45` (seconds until window resets)

### 2. Check Job Status

**Endpoint**: `GET /status/{jobId}`

**Response - Completed** (200 OK):
```json
{
  "jobId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "createdAt": "2025-01-27T10:00:00Z",
  "updatedAt": "2025-01-27T10:01:30Z",
  "completedAt": "2025-01-27T10:01:30Z",
  "model": "haiku",
  "result": {
    "recipe": {
      "id": "recipe-123",
      "name": "Chocolate Cake",
      "description": "A delicious chocolate cake recipe",
      "preparationDuration": "PT15M",
      "cookingDuration": "PT45M",
      "sourceUrl": "https://example.com/recipes/chocolate-cake",
      "ingredients": [...],
      "steps": [...]
    }
  }
}
```

## Rate Limiting Examples

### Example 1: Haiku Requests Only

**Scenario**: User makes 10 haiku requests in one minute.

- Request 1-10: Each consumes 1.0 point
- Total consumption: 10.0 points
- Request 11: Would consume 1.0 point → Total: 11.0 > 10.0 → **Rejected (429)**

### Example 2: Sonet Requests Only

**Scenario**: User makes 5 sonet requests in one minute.

- Request 1-5: Each consumes 2.0 points
- Total consumption: 10.0 points
- Request 6: Would consume 2.0 points → Total: 12.0 > 10.0 → **Rejected (429)**

### Example 3: Mixed Requests

**Scenario**: User makes 5 haiku + 2 sonet requests in one minute.

- Haiku requests: 5 × 1.0 = 5.0 points
- Sonet requests: 2 × 2.0 = 4.0 points
- Total consumption: 9.0 points
- Next haiku request: 9.0 + 1.0 = 10.0 ≤ 10.0 → **Allowed**
- Next sonet request: 9.0 + 2.0 = 11.0 > 10.0 → **Rejected (429)**

### Example 4: Default Model (No Parameter)

**Scenario**: User makes requests without `model` parameter.

- All requests default to "sonet"
- Each request consumes 2.0 points
- Behavior identical to explicit `"model": "sonet"` requests

## Usage Patterns

### Pattern 1: Quick Conversions (Haiku)

Use haiku for faster, cost-effective conversions when quality requirements are lower:

```bash
curl -X POST https://api.example.com/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/recipes/simple-salad",
    "id": "recipe-456",
    "language": "en",
    "model": "haiku"
  }'
```

**Benefits**:
- Faster processing
- Lower rate limit consumption (1.0 vs 2.0 points)
- Can make 2x more requests within same window

### Pattern 2: High-Quality Conversions (Sonet)

Use sonet for complex recipes or when higher quality is needed:

```bash
curl -X POST https://api.example.com/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/recipes/complex-pastry",
    "id": "recipe-789",
    "language": "en",
    "model": "sonet"
  }'
```

**Benefits**:
- Higher quality output
- Better handling of complex recipes
- More accurate ingredient and step extraction

### Pattern 3: Backward Compatible (No Model Parameter)

Existing clients continue to work without changes:

```bash
curl -X POST https://api.example.com/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/recipes/chocolate-cake",
    "id": "recipe-123",
    "language": "en"
  }'
```

**Behavior**: Defaults to "sonet" model, consumes 2.0 rate limit points.

## Error Handling

### Invalid Model Parameter

**Request**:
```json
{
  "url": "https://example.com/recipes/chocolate-cake",
  "id": "recipe-123",
  "language": "en",
  "model": "invalid-model"
}
```

**Response** (400 Bad Request):
```json
{
  "error": {
    "code": "INVALID_REQUEST",
    "message": "Invalid request format: model must be 'haiku' or 'sonet'",
    "details": {
      "field": "model",
      "provided": "invalid-model",
      "validValues": ["haiku", "sonet"]
    }
  }
}
```

### Rate Limit Exceeded

**Response** (429 Too Many Requests):
```json
{
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Too many requests. Please try again later.",
    "details": {
      "budget": 10.0,
      "consumed": 10.0,
      "requestedWeight": 2.0,
      "remaining": 0.0
    }
  }
}
```

**Headers**:
```
X-RateLimit-Limit: 10.0
X-RateLimit-Remaining: 0.0
Retry-After: 45
```

## Best Practices

1. **Use Haiku for Simple Recipes**: Faster processing, lower rate limit impact
2. **Use Sonet for Complex Recipes**: Better quality for intricate instructions
3. **Monitor Rate Limits**: Check `X-RateLimit-Remaining` header to track budget
4. **Respect Retry-After**: Wait for the specified duration before retrying
5. **Batch Strategically**: Mix haiku and sonet requests based on priority

## Migration Guide

### For Existing Clients

**No changes required** - the feature is backward compatible:
- Requests without `model` parameter continue to work
- Default behavior (sonet) is maintained
- Rate limiting for default requests uses sonet weight (2.0 points)

### For New Clients

**Optional enhancement** - add `model` parameter when needed:
- Add `"model": "haiku"` for faster, cost-effective conversions
- Add `"model": "sonet"` for explicit high-quality conversions
- Omit parameter to use default (sonet) behavior

## Testing

### Test Model Selection

```bash
# Test haiku model
curl -X POST http://localhost:3000/convert \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/recipe", "id": "test-1", "language": "en", "model": "haiku"}'

# Test sonet model
curl -X POST http://localhost:3000/convert \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/recipe", "id": "test-2", "language": "en", "model": "sonet"}'

# Test default (no model parameter)
curl -X POST http://localhost:3000/convert \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/recipe", "id": "test-3", "language": "en"}'
```

### Test Rate Limiting

```bash
# Make 10 haiku requests (should all succeed)
for i in {1..10}; do
  curl -X POST http://localhost:3000/convert \
    -H "Content-Type: application/json" \
    -d "{\"url\": \"https://example.com/recipe\", \"id\": \"test-$i\", \"language\": \"en\", \"model\": \"haiku\"}"
done

# 11th request should be rejected (429)
curl -X POST http://localhost:3000/convert \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/recipe", "id": "test-11", "language": "en", "model": "haiku"}'
```

