<!--
Sync Impact Report:
Version change: 1.1.0 → 1.2.0 (non-goals amended)
Modified principles: N/A
Added sections: N/A
Removed sections: N/A
Modified sections: Non-Goals — user authentication and per-user job isolation are in scope; full multi-tenant product remains out of scope
Templates requiring updates:
  ✅ plan-template.md - No constitution Check wording change required
  ✅ spec-template.md - No direct constitution references, compatible
  ✅ tasks-template.md - No direct constitution references, compatible
Follow-up TODOs: None
-->

# Recipe Converter API Constitution

## Core Principles

### I. Simplicity First

Choose the simplest solution that works. Avoid over-engineering. When choosing between options, prioritize solutions that are easy to understand, debug, and modify. Complexity must be justified with clear benefits. YAGNI (You Aren't Gonna Need It) principles apply.

**Rationale**: For a single-user, personal testing project, simplicity enables faster iteration, easier debugging, and lower maintenance burden. Complex architectures add unnecessary overhead.

### II. AI-Native Development

Leverage Claude heavily for code generation, testing, and documentation. Use AI assistance for boilerplate generation, schema creation, test fixture generation, debugging validation errors, and prompt optimization. AI tools are first-class development resources.

**Rationale**: AI assistance accelerates development and reduces manual work, aligning with the project's goal of rapid iteration and personal testing.

### III. Fail Fast

Quick validation over perfect architecture. Iterate based on real usage. Prefer rapid feedback loops and early error detection over comprehensive upfront design. Validate assumptions quickly through implementation and testing.

**Rationale**: For personal testing at low scale, fast iteration provides more value than perfect architecture. Real usage data informs better decisions than theoretical design.

### IV. Observable

Every operation must be loggable and debuggable. All API calls, validation steps, and errors must produce structured logs. Use console logging for development and ensure logs are accessible in production (Vercel logs or CloudWatch). Track processing times, validation failure rates, and common error patterns.

**Rationale**: Debugging is critical for a single-developer project. Comprehensive logging enables quick problem identification and resolution without complex debugging tools.

### V. Type Safety

Use TypeScript type hints and Zod schemas to catch errors early. All API responses, request bodies, and internal data structures must have explicit types. Validation schemas must be defined with Zod and used for runtime validation.

**Rationale**: Type safety prevents runtime errors and enables better IDE support. For a project leveraging AI code generation, strong types help ensure correctness.

### VI. Commit Often

Commit changes frequently with clear, descriptive messages. Prefer small, focused commits over large monolithic changes. Each commit should represent a logical unit of work that can be understood and potentially reverted independently. Commit after completing each task or logical group of related changes.

**Rationale**: Frequent commits create a clear history, enable easier debugging through git bisect, allow independent review of changes, and reduce the risk of losing work. Small commits are easier to understand, test, and revert if needed.

## Technical Constraints

### Budget

Free/minimal cost for personal testing. Total monthly cost target: <$5. Prefer free tiers of services (Vercel free tier, minimal Claude API usage).

### Scale

Single user, <100 recipes/day. Architecture must support this scale efficiently but need not scale beyond it.

### Performance

Response within 30 seconds acceptable. Serverless function timeout of 30 seconds is sufficient. No need for sub-second response times.

### Infrastructure

Serverless only (no container orchestration). Use Vercel Serverless Functions or AWS Lambda + API Gateway. No Kubernetes, Docker orchestration, or long-running services.

### Dependencies

Minimize external services. No Redis, no queue systems, no complex infrastructure. Prefer direct API calls and simple state management.

## Decision Framework

When choosing between options, prioritize in this order:

1. **Does it work for single-user testing?** - Solution must function correctly for personal use case.

2. **Can I understand and debug it alone?** - Code must be readable and debuggable by a single developer.

3. **Can Claude help me build/modify it?** - Prefer solutions that AI can assist with for faster development.

4. **Is the cost near zero?** - Free tiers and minimal-cost options are preferred.

5. **Can I deploy it in <10 minutes?** - Deployment complexity should be minimal.

## Non-Goals (Out of Scope)

The following are explicitly out of scope for this project:

-   Full multi-tenancy (orgs, roles, billed tenants). Cognito email/password auth and per-user job isolation are in scope.
-   High availability or load balancing
-   Complex retry mechanisms (simple single retry is acceptable)
-   Real-time WebSocket updates
-   Image preprocessing/OCR optimization
-   Recipe recommendation engine

**Rationale**: Full multi-tenant product features add complexity without providing value at this scale. Cognito accounts and per-user jobs are required for the app client. Focus remains on core recipe conversion.

## Governance

This constitution supersedes all other development practices and guidelines. All code, architecture decisions, and feature additions must comply with these principles.

### Amendment Procedure

-   Amendments require documentation of rationale and impact assessment
-   Version must increment according to semantic versioning:
    -   **MAJOR**: Backward incompatible governance/principle removals or redefinitions
    -   **MINOR**: New principle/section added or materially expanded guidance
    -   **PATCH**: Clarifications, wording, typo fixes, non-semantic refinements
-   All amendments must include a Sync Impact Report documenting changes to dependent templates and artifacts

### Compliance Review

-   All implementation plans must include a "Constitution Check" section verifying compliance
-   Violations of principles must be explicitly justified in complexity tracking tables
-   When principles conflict, Simplicity First takes precedence, followed by the Decision Framework order

### Development Guidance

-   Use project specification documents for detailed technical requirements
-   Reference this constitution when making architectural decisions
-   When in doubt, choose the simpler option that still meets functional requirements

**Version**: 1.2.0 | **Ratified**: 2025-01-27 | **Last Amended**: 2026-09-09
