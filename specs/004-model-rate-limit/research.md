# Research: Model Selection with Weighted Rate Limiting

**Date**: 2025-01-27  
**Feature**: Model Selection with Weighted Rate Limiting

## Research Questions

1. What are the exact Anthropic API model identifiers for haiku and sonet?
2. What are best practices for implementing weighted rate limiting?
3. How should rate limit weights be configured and what are reasonable weight values?

## Findings

### 1. Anthropic API Model Identifiers

**Decision**: Use model identifiers based on Anthropic's naming convention.

**Rationale**: 
- Current codebase uses `"claude-sonnet-4-20250514"` format
- Anthropic models follow pattern: `claude-{model-name}-{version}-{date}`
- Haiku models: `claude-3-5-haiku-20241022` or similar (latest version)
- Sonet models: `claude-sonnet-4-20250514` (current in codebase)

**Alternatives Considered**:
- Using short names like "haiku" and "sonet" internally, mapping to full identifiers
  - **Rejected**: Direct API identifiers are clearer and avoid mapping complexity
- Hardcoding model names in client
  - **Rejected**: Need flexibility for model selection per request

**Implementation Approach**:
- Accept user-friendly values: "haiku" or "sonet" in API
- Map internally to full Anthropic model identifiers:
  - "haiku" → `"claude-3-5-haiku-20241022"` (or latest available)
  - "sonet" → `"claude-sonnet-4-20250514"` (current default)
- Store mapping in configuration or constants for easy updates

### 2. Weighted Rate Limiting Best Practices

**Decision**: Implement token bucket with weighted consumption tracking.

**Rationale**:
- Current implementation uses sliding window with timestamp tracking
- Weighted approach: track consumption as points/weights rather than simple request count
- Maintains simplicity: extend existing `RateLimiter` class
- No new infrastructure needed (in-memory tracking sufficient for single-user scale)

**Alternatives Considered**:
- Separate rate limiters per model
  - **Rejected**: More complex, doesn't allow mixing models within budget
- Fixed request count with model-based queuing
  - **Rejected**: Over-engineered for single-user scale
- External rate limiting service (Redis, etc.)
  - **Rejected**: Violates Simplicity First principle, adds infrastructure cost

**Implementation Approach**:
- Extend `RateLimiter` to track weighted consumption per IP
- Store consumption as floating-point values (weights) instead of integer counts
- Weight configuration:
  - Haiku: 1.0 (base weight)
  - Sonet: 2.0 (double weight, reflecting higher cost/complexity)
- Budget: 10.0 points per minute (allows 10 haiku or 5 sonet requests)
- Check: `current_consumption + request_weight <= budget`

### 3. Rate Limit Weight Configuration

**Decision**: Use fixed weights: haiku=1.0, sonet=2.0, budget=10.0 per minute.

**Rationale**:
- Simple 2:1 ratio reflects typical cost/performance difference
- Allows 2x more haiku requests than sonet within same window
- Easy to understand and debug
- Configurable via constants for future adjustments

**Alternatives Considered**:
- 1:1 ratio (equal weights)
  - **Rejected**: Doesn't reflect resource cost difference
- 3:1 or 4:1 ratio
  - **Rejected**: Too restrictive, may limit sonet usage unnecessarily
- Dynamic weights based on API response time
  - **Rejected**: Over-engineered, violates Simplicity First

**Implementation Approach**:
- Define constants in `rate_limiter.py`:
  ```python
  MODEL_WEIGHTS = {
      "haiku": 1.0,
      "sonet": 2.0,
  }
  RATE_LIMIT_BUDGET = 10.0  # points per minute
  ```
- Default model (sonet when not specified) uses sonet weight
- Weight lookup by model identifier from request

## Technical Decisions Summary

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Model identifier format | Full Anthropic API identifiers | Direct API compatibility, no mapping layer needed |
| User-facing model names | "haiku" and "sonet" | Simple, user-friendly |
| Rate limiting algorithm | Weighted token bucket (extended sliding window) | Extends existing implementation, maintains simplicity |
| Weight values | Haiku=1.0, Sonet=2.0 | Reflects 2:1 cost ratio, allows 2x more haiku requests |
| Budget | 10.0 points/minute | Maintains current effective limit (10 requests) for sonet |
| Configuration | Constants in code | Simple, no external config needed for single-user scale |

## Dependencies and Integration Points

- **Anthropic SDK**: Must support model parameter in `messages.create()` call
- **Pydantic Models**: `ConversionRequest` needs optional `model` field with validation
- **Rate Limiter**: Extend `is_allowed()` to accept model parameter and track weighted consumption
- **API Handler**: Extract model from request, pass to rate limiter and Claude client
- **Job Service**: Store model selection in job record for tracking/auditing

## Open Questions Resolved

- ✅ Model identifier format: Use full Anthropic API identifiers
- ✅ Weight values: 1.0 for haiku, 2.0 for sonet
- ✅ Budget calculation: Floating-point weights with 10.0 point budget
- ✅ Default behavior: Sonet when model not specified (backward compatibility)

## References

- Anthropic API Documentation: Model identifiers and usage
- Current codebase: `src/services/claude_client.py`, `src/utils/rate_limiter.py`
- Existing rate limiting implementation: In-memory sliding window pattern

