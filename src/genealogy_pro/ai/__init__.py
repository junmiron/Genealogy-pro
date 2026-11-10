"""The AI bridge: a local model server, and nothing else.

Two backends speak here — LM Studio and Strata — through one registry (`backends.py`) and one
shared transport, so the corridor above never has to ask which server answered.

SPEC §6 rule 1 makes this package structurally incapable of writing conclusions: the only
database surface here is the read-only connection in ``guard.py``, and an AST test holds the
package away from every layer that writes. Outputs of this bridge are proposals for a human
to accept — until the review queue gives them a home, they are simply what the caller was
handed; nothing here persists them on its own.
"""
