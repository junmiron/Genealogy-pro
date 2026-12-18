# Design

## Context

`lmstudio._from_native` reads `loaded_context_length` or `max_context_length` and accepts any positive `int`. `strata._positive_int` now encodes the strict rule for the Strata parsers, and `strata.py` already imports from `lmstudio.py`. A boolean is an `int` subclass, so `true` becomes a one-token context in the LM Studio path.

## Goals / Non-Goals

**Goals:** one definition of a stated context length, used by every parser; a boolean field reports no context.

**Non-Goals:** changing string handling in `_context_from_engine`; changing any budget formula or default.

## Decisions

- **The predicate lives in `lmstudio.py`.** It is the provider-neutral module; `strata.py` imports it like the other shared types.
- **`_from_native` keeps its `or` selection.** The existing choice between loaded and maximum context is unchanged; only the final acceptance is tightened.
- **No string parsing for the native catalog.** It states integers; `_context_from_engine` keeps its documented `128K` handling.

## Risks / Trade-offs

- **A server that legitimately sends `true` for a context loses it.** A boolean is not a length; reporting none is the honest answer.

## Migration Plan

No schema or data migration. Only gateways that send a boolean context field change output, from a one-token context to no context.

## Detailed Implementation Plan

**Target files:** `src/genealogy_pro/ai/lmstudio.py`, `src/genealogy_pro/ai/strata.py`, `tests/unit/ai/test_lmstudio.py`.

1. Move `_positive_int` from `strata.py` to `lmstudio.py` (keeping its docstring), and in `_from_native` select `_positive_int(loaded_context_length) or _positive_int(max_context_length)` so an invalid loaded value falls back to the maximum.
2. In `strata.py`, import `_positive_int` from `.lmstudio` and delete the local definition.
3. In `tests/unit/ai/test_lmstudio.py`, add a case where a native entry reports `loaded_context_length: True` and `max_context_length: 131072` and the reported context is 131072, and a case where only `true` is reported and the context is `None`.
4. Verify: `uv run pytest tests/unit/ai/test_lmstudio.py tests/unit/ai/test_strata.py` exits 0; `uv run python scripts/gate.py --slice ai` exits 0; `openspec validate tighten-context-parsing --strict` exits 0.
