"""`gpro ai preflight`: ask the model server what it is, and say so plainly (Tasks 1.9, 1.17, 1.19).

SPEC §14 acceptance 7 is the reason this command exists as a *report*: when the model server is
off, the AI affordances must be visibly off rather than crash. A command that exits non-zero when
the server is simply not running would make "AI is optional" look like "the app is broken", so an
unreachable server is reported with its reason and its fix, and the process still exits 0 — the
probe itself succeeded, and the answer is "nothing is there".

Nothing here writes. The probe opens no database at all.
"""

from __future__ import annotations

import argparse
import sys

from genealogy_pro.ai.backends import resolve_backend
from genealogy_pro.ai.lmstudio import ModelCapabilities, Preflight
from genealogy_pro.app.exit_codes import EXIT_OK


def _describe(model: ModelCapabilities) -> str:
    """One line per model, stating only what the server actually reported.

    Callers pass only loaded models (`Preflight.selected_models()`), so there is no
    "not loaded" case to describe here — an unloaded model is absent from the report,
    not described as unavailable.
    """
    context = f"{model.context_length} tokens" if model.context_length else "context unknown"
    extras: list[str] = []
    if model.vision:
        extras.append("vision")
    if model.embeddings:
        extras.append("embeddings")
    capability = ", ".join(extras) if extras else "text only"
    return f"    {model.model_id} — loaded, {context}, {capability}"


def render_preflight(result: Preflight, backend: str = "LM Studio") -> str:
    """The report a researcher reads: state, then what is there, then what to do."""
    lines = [f"{backend}: {result.base_url}"]
    if result.available:
        loaded = result.selected_models()
        if not loaded:
            lines.append("  reachable, but no model is loaded — AI features stay off until one is")
        else:
            lines.append(f"  {len(loaded)} loaded model(s):")
            for model in loaded:
                lines.append(_describe(model))
            chat = result.chat_model
            lines.append(f"  chat: {chat or 'none'}")
            vision = result.vision_model
            lines.append(f"  vision (transcription): {vision.model_id if vision else 'none'}")
            embeddings = result.embeddings_model
            lines.append(f"  embeddings: {embeddings.model_id if embeddings else 'none'}")
        if result.note:
            lines.append(f"  note: {result.note}")
        return "\n".join(lines)

    lines.append("  not reachable — AI features are disabled, and everything else still works")
    lines.append(
        "  what is off: page transcription, field extraction, place resolution, proof argument "
        "drafting, embedding search — none of them is load-bearing"
    )
    if result.reason:
        lines.append(f"  why: {result.reason}")
    if result.guidance:
        lines.append(f"  to enable: {result.guidance}")
    return "\n".join(lines)


def handle_ai_preflight(args: argparse.Namespace) -> int:
    """Probe the configured server and print what it says. Always exits 0: a probe that reports
    'no server' is a successful probe."""
    backend = resolve_backend(getattr(args, "backend", None))
    root = args.base_url if args.base_url is not None else backend.base_url()
    result = backend.probe(root, timeout=args.timeout)
    print(render_preflight(result, backend.name))
    if not result.available:
        # The point of acceptance 7: the absence of AI is a state, not a failure of the command.
        print("AI features: disabled (no other capability depends on them)", file=sys.stderr)
    return EXIT_OK
