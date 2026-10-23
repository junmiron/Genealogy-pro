"""Genealogy Pro — local-first, evidence-driven genealogy research.

Every conclusion is derived from cited sources and traceable through its full provenance chain:
claim -> evidence -> source -> provider -> citation -> confidence calculation -> contradictions.

The deterministic core (``domain``, ``normalization``, ``evidence``, ``gedcom``) never imports the
AI or provider layers — that boundary is what makes confidence scores reproducible. See SPEC.md §3.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
