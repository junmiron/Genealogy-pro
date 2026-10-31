"""The review queue: a machine's suggestion, and the human decision that ends it (Task 1.12).

SPEC §6 rule 1 is a one-way door. Model output enters `proposed_evidence` and cannot leave it
except through a decision made by a person. Accepting writes an evidence extract citing the
source the model was shown and a HYPOTHESIS claim built from it; rejecting writes nothing but
the decision. See docs/adrs/ADR-016-review-queue-as-a-one-way-door.md.
"""
