# Data Model: Model Selection with Weighted Rate Limiting

**Date**: 2025-01-27  
**Feature**: Model Selection with Weighted Rate Limiting

## Overview

This feature extends the existing Recipe Converter API data model to support model selection and weighted rate limiting. The changes are additive and maintain backward compatibility.

## Modified Entities

### ConversionRequest

Extended to include optional model selection parameter.

**New Fields**:
- `model` (string, optional): AI model to use for conversion
  - Valid values: `"haiku"` or `"sonet"`
  - Default: `"sonet"` (when not provided, maintains backward compatibility)
  - Validation: Must be one of the valid values if provided

**Existing Fields** (unchanged):
- `url` (HttpUrl, required): Recipe URL to extract and convert
- `language` (string, required): Target language code (ISO 639-1)

**Validation Rules**:
- If `model` is provided, it must be exactly `"haiku"` or `"sonet"` (case-sensitive)
- If `model` is not provided, default to `"sonet"`
- All existing validation rules for `url` and `language` remain unchanged

**State Transitions**: N/A (request model, no state)

---

## New Entities

### ModelSelection

Represents the user's choice of AI model for recipe conversion.

**Fields**:
- `identifier` (string): User-facing model identifier ("haiku" or "sonet")
- `api_model_name` (string): Full Anthropic API model identifier
  - "haiku" → `"claude-3-5-haiku-20241022"` (or latest)
  - "sonet" → `"claude-sonnet-4-20250514"`

**Mapping**:
- Internal mapping from user-friendly names to API identifiers
- Stored as constants or configuration for easy updates

**Validation Rules**:
- `identifier` must be one of: "haiku", "sonet"
- `api_model_name` must be a valid Anthropic model identifier

**Relationships**:
- Used by `ConversionRequest` to specify model
- Used by `BedrockClient` to select API model
- Used by `RateLimiter` to determine consumption weight

---

### RateLimitWeight

Represents the weight/cost of a request for rate limiting purposes.

**Fields**:
- `model` (string): Model identifier ("haiku" or "sonet")
- `weight` (float): Consumption weight for rate limiting
  - "haiku": 1.0
  - "sonet": 2.0

**Configuration**:
- Stored as constants in `rate_limiter.py`:
  ```python
  MODEL_WEIGHTS = {
      "haiku": 1.0,
      "sonet": 2.0,
  }
  ```

**Validation Rules**:
- Weight must be positive float
- Model must be valid identifier

**Relationships**:
- Used by `RateLimiter` to calculate consumption
- Applied per request based on model selection

---

### WeightedConsumption

Represents the current rate limit consumption for an IP address.

**Fields**:
- `ip_address` (string): Client IP address (key)
- `consumption` (float): Current weighted consumption in points
- `window_start` (float): Timestamp of current window start
- `request_history` (list[tuple[float, float]]): List of (timestamp, weight) tuples

**Storage**:
- In-memory dictionary: `Dict[str, List[tuple[float, float]]]`
- Key: IP address
- Value: List of (timestamp, weight) tuples within current window

**Validation Rules**:
- Consumption must be non-negative
- Window is 60 seconds (sliding window)
- Old entries outside window are automatically cleaned up

**State Transitions**:
- **Initial**: Empty history, consumption = 0.0
- **Request Allowed**: Add (timestamp, weight) to history, increment consumption
- **Request Rejected**: No change (consumption already at/above budget)
- **Window Expired**: Clean up old entries, recalculate consumption

**Relationships**:
- Tracked per IP address by `RateLimiter`
- Updated on each rate limit check

---

## Rate Limiting Logic

### Budget and Weights

- **Budget**: 10.0 points per minute
- **Haiku Weight**: 1.0 point per request
- **Sonet Weight**: 2.0 points per request

### Consumption Calculation

1. Extract model from request (default: "sonet")
2. Look up weight: `weight = MODEL_WEIGHTS[model]`
3. Calculate current consumption:
   - Filter request history to entries within last 60 seconds
   - Sum weights: `consumption = sum(weight for _, weight in recent_requests)`
4. Check if request allowed:
   - `if consumption + weight <= 10.0: allow`
   - `else: reject`

### Examples

**Scenario 1**: 5 sonet requests
- Consumption: 5 × 2.0 = 10.0 points
- Next sonet request: 10.0 + 2.0 = 12.0 > 10.0 → **Rejected**
- Next haiku request: 10.0 + 1.0 = 11.0 > 10.0 → **Rejected**

**Scenario 2**: 10 haiku requests
- Consumption: 10 × 1.0 = 10.0 points
- Next haiku request: 10.0 + 1.0 = 11.0 > 10.0 → **Rejected**
- Next sonet request: 10.0 + 2.0 = 12.0 > 10.0 → **Rejected**

**Scenario 3**: Mixed requests (5 haiku + 2 sonet)
- Consumption: (5 × 1.0) + (2 × 2.0) = 5.0 + 4.0 = 9.0 points
- Next haiku request: 9.0 + 1.0 = 10.0 ≤ 10.0 → **Allowed**
- Next sonet request: 9.0 + 2.0 = 11.0 > 10.0 → **Rejected**

---

## Data Flow

1. **Request Received**: API handler receives `ConversionRequest` with optional `model` field
2. **Model Resolution**: 
   - If `model` not provided → default to "sonet"
   - If `model` provided → validate (must be "haiku" or "sonet")
3. **Rate Limit Check**:
   - Extract IP address from request
   - Look up model weight
   - Calculate current consumption
   - Check if `consumption + weight <= budget`
   - If allowed: record request with weight and timestamp
4. **Model Mapping**: Map user-friendly model name to API identifier
5. **API Call**: Use mapped model identifier in Claude API call
6. **Response**: Return conversion result (unchanged)

---

## Backward Compatibility

- Requests without `model` parameter continue to work
- Default model ("sonet") maintains existing behavior
- Rate limiting for default model uses sonet weight (2.0)
- No breaking changes to existing API contracts

---

## Validation Summary

| Entity | Validation Rules |
|--------|------------------|
| `ConversionRequest.model` | Optional, if provided must be "haiku" or "sonet" |
| `ModelSelection.identifier` | Required, must be "haiku" or "sonet" |
| `RateLimitWeight.weight` | Must be positive float (1.0 or 2.0) |
| `WeightedConsumption.consumption` | Must be non-negative, ≤ 10.0 for allowed requests |

