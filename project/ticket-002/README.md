# Ticket 002: Define alternate cache declaration location for FM-213

- **ID**: ticket-002
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-20

## Goal and scope

FM-213 explicitly requests a common alternate declaration location. The operator approved continuation and retirement of the integrated previous ticket. Propose `.cache.json` alongside a real `.cache` directory, retain the v1 JSON payload, preserve both paths and reject ambiguity. Independent standard review is required before Fixmem and Wellman consume the new contract.

## Acceptance criteria

- [x] AC-01: Operator requested FM-213 and approved the continuation.
- [x] AC-02: Existing primary declaration works; alternate regular file works only beside a real directory; missing, ambiguous, or unsafe combinations fail closed.
- [ ] AC-03: Independent review accepts the standard before downstream adoption.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 56/100 |
| Complexity | M |
| Estimated effort | 58 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
