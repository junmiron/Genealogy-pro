# Proposal

## Why

A boolean is an `int` in Python, so a server answer of `true` for a context field can be read as a one-token window. The Strata parsers now reject it, but LM Studio's native catalog parser still accepts it, and the same rule is written in more than one place.

## What Changes

- One private `_positive_int` predicate in `lmstudio.py` decides what counts as a stated context length: a positive integer that is not a boolean.
- The LM Studio native parser uses it for `loaded_context_length` and `max_context_length`; the Strata listing and engine parsers import it instead of defining their own.
- Behavior change: a boolean context field is reported as no context instead of a one-token context.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-bridge`: a context length is a positive non-boolean integer from any backend.

## Impact

- `src/genealogy_pro/ai/lmstudio.py`, `src/genealogy_pro/ai/strata.py`
- `tests/unit/ai/test_lmstudio.py`, `tests/unit/ai/test_strata.py`
- No new dependency, schema or route.
