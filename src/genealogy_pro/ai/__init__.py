"""The AI bridge: LM Studio talk, and nothing else.

SPEC §6 rule 1 makes this package structurally incapable of writing conclusions: the only
database surface here is the read-only connection in ``guard.py``, and an AST test holds the
package away from every layer that writes. Outputs of this bridge are proposals for a human
to accept — until the review queue gives them a home, they are simply what the caller was
handed; nothing here persists them on its own.
"""
