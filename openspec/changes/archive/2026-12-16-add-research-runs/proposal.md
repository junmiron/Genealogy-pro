# Proposal

## Why

The deep research agent returns one person's gaps and a list of links. Nothing remembers what was searched, what came back or what found nothing, so the user repeats work and the app cannot plan the next step.

## What Changes

- A research run builds a queue of searches from the gaps of one person or many, merged so the same search appears once.
- A research log records every search and its outcome, including "nothing found".
- Each queue item can take pasted results, which go through the existing arrival and intake readers into the review queue.
- Living people are never searched, and people of unknown living status need the user's confirmation.
- Unattended items run only where `add-source-access-audit` says they may and an executor exists. Everything else waits for the user.

## Capabilities

### New Capabilities
- `research-runs`: a repeatable queue of searches built from research gaps, with a durable log and review-gated results.

### Modified Capabilities
- None.

## Impact

- Code: new `research/runs.py`, a storage migration, `app/routes/research_agent.py`, `web/src/components/deep-research-panel.tsx`.
- Depends on `add-source-access-audit` for each source's method.
- No new dependencies and no live calls.
