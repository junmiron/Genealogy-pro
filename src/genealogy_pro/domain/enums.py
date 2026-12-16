"""The domain vocabulary (SPEC §4, §5).

Two separate axes live here on purpose:

* :class:`ConfidenceBand` — how strongly a claim is supported, from exactly one score table.
* :class:`ClaimStatus` — where a claim sits in the adjudication lifecycle.

The v3 design defined "PROVEN" four incompatible ways, so a single claim could be proven and
not-proven at the same time. Splitting gradation from lifecycle — and keeping every number in
one place — removes that class of bug at the type level.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import Final, Self


class ConfidenceBand(StrEnum):
    """Confidence gradation for a claim or relationship. See SPEC §5."""

    SPECULATIVE = "speculative"
    POSSIBLE = "possible"
    PROBABLE = "probable"
    HIGHLY_LIKELY = "highly_likely"
    PROVEN = "proven"

    @classmethod
    def from_score(cls, score: int) -> Self:
        """Map a 0-100 confidence score onto its band.

        Raises:
            ValueError: scores outside 0-100 indicate a scoring bug, not bad data.
        """
        if not 0 <= score <= 100:
            raise ValueError(f"confidence score must be 0-100, got {score}")
        for lower_bound, band in _BAND_LOWER_BOUNDS:
            if score >= lower_bound:
                return band
        raise AssertionError(f"unreachable: score {score} fell through the band table")

    @property
    def lower_bound(self) -> int:
        """The smallest score still inside this band.

        `evidence/policy.py` has to express "at least proven" without writing 95 down a second
        time, and the boundary is already declared below. Reading it back off that table keeps
        SPEC §5's single copy of the number single; restating it in policy would create a
        second boundary free to drift.
        """
        return _LOWER_BOUND_BY_BAND[self]


#: Band boundaries ARE SPEC §5, declared once. `evidence/policy.py` consumes them; it must not
#: redefine them. Ordered highest first so `from_score` can scan and stop at the first match.
_BAND_LOWER_BOUNDS: tuple[tuple[int, ConfidenceBand], ...] = (
    (95, ConfidenceBand.PROVEN),
    (85, ConfidenceBand.HIGHLY_LIKELY),
    (70, ConfidenceBand.PROBABLE),
    (50, ConfidenceBand.POSSIBLE),
    (0, ConfidenceBand.SPECULATIVE),
)

#: Inverse view of the table above -- derived rather than declared a second time, so the two cannot
#: disagree about where a band starts. `test_the_band_table_covers_every_band_exactly_once` is what
#: guarantees a lookup here can never miss.
_LOWER_BOUND_BY_BAND: Final[dict[ConfidenceBand, int]] = {
    band: lower_bound for lower_bound, band in _BAND_LOWER_BOUNDS
}


class ClaimStatus(StrEnum):
    """Adjudication lifecycle. Gradation is :class:`ConfidenceBand`, not this enum."""

    HYPOTHESIS = "HYPOTHESIS"
    PROVEN = "PROVEN"
    REJECTED = "REJECTED"


class ProposalStatus(StrEnum):
    """Where a machine suggestion sits in the review queue (SPEC §6 rule 1).

    `PENDING` is the only state a model can reach on its own. Leaving it requires a human, so
    the words here describe a decision rather than a confidence level: an accepted proposal has
    been endorsed, not proven — proof is the gate's job (SPEC §5), and it runs afterwards.
    """

    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class ScoreComponent(StrEnum):
    """The five parts a confidence score is built from (SPEC §5), in weight order.

    These words are stored one row per component in `claim_score_component.component`, so they
    are vocabulary and not code: renaming a member changes what rows written years ago mean.
    The numbers attached to them live in `evidence/policy.py`; naming the axes here is what
    lets storage read a component back without importing the evidence engine (openspec/config.yaml
    forbids that edge).
    """

    SOURCE_QUALITY = "source_quality"
    INDEPENDENCE = "independence"
    CORROBORATION = "corroboration"
    CONSISTENCY = "consistency"
    EVENT_PROXIMITY = "event_proximity"


class SourceTier(IntEnum):
    """Source quality hierarchy carried over from the v3 design (SPEC §5).

    Scores for these tiers live in ``evidence/policy.py``. This enum carries identity, the GEDCOM
    QUAY mapping, and whether a tier can ever stand on its own as proof.
    """

    PRIMARY = 1
    SECONDARY = 2
    CONTEMPORARY_NARRATIVE = 3
    USER_GENERATED_TREE = 4
    ORAL_HISTORY = 5

    @property
    def user_generated(self) -> bool:
        """Was this assembled by other researchers rather than issued by an authority?"""
        return self in (SourceTier.USER_GENERATED_TREE, SourceTier.ORAL_HISTORY)

    @property
    def can_alone_establish_proof(self) -> bool:
        """A tree or an oral tradition never satisfies the proof gate on its own (SPEC §5)."""
        return not self.user_generated

    @property
    def quay(self) -> int:
        """GEDCOM ``QUAY`` value: 3 primary evidence, 0 unreliable/user estimate.

        Trees map to 1 ("weak data"), not v3's 2. They often hold real pointers, but treating them
        as secondary evidence is precisely how unsourced lineages spread.
        """
        return _QUAY_BY_TIER[self]


_QUAY_BY_TIER: dict[SourceTier, int] = {
    SourceTier.PRIMARY: 3,
    SourceTier.SECONDARY: 2,
    SourceTier.CONTEMPORARY_NARRATIVE: 1,
    SourceTier.USER_GENERATED_TREE: 1,
    SourceTier.ORAL_HISTORY: 0,
}


class ProviderKind(StrEnum):
    """How a provider produces data — this decides whether its output may ever be a conclusion."""

    RECORDS = "records"
    TREES = "trees"
    MANUAL = "manual"

    @property
    def produces_conclusions(self) -> bool:
        """Tree repositories emit hypotheses only ("trust but verify", SPEC §3 AD-9)."""
        return self is not ProviderKind.TREES


class EvidenceType(StrEnum):
    """What a single piece of evidence asserts. Catalogue from SPEC §4."""

    BIRTH_DATE = "birth_date"
    BIRTH_PLACE = "birth_place"
    DEATH_DATE = "death_date"
    DEATH_PLACE = "death_place"
    OCCUPATION = "occupation"
    RELIGION = "religion"
    RESIDENCE = "residence"
    IMMIGRATION = "immigration"
    NATURALIZATION = "naturalization"
    MILITARY_SERVICE = "military_service"
    PARENT_RELATIONSHIP = "parent_relationship"
    MARRIAGE_RELATIONSHIP = "marriage_relationship"
    BURIAL = "burial"
    WITNESS = "witness"
    GODPARENT = "godparent"
    NEIGHBOUR = "neighbour"
    TRAVEL_ASSOCIATE = "travel_associate"
    NAME_VARIANT = "name_variant"


class ClaimType(StrEnum):
    """Genealogical assertion kinds. Catalogue from SPEC §4."""

    PARENT_CHILD = "parent_child"
    MARRIAGE = "marriage"
    BIRTH = "birth"
    DEATH = "death"
    OCCUPATION = "occupation"
    RESIDENCE = "residence"
    MIGRATION = "migration"
    IDENTITY_MATCH = "identity_match"
    NAME_VARIANT = "name_variant"


class LineageRole(StrEnum):
    """The lineage subset of `claim_role.role` -- the only roles traversal understands.

    A parent-child claim links one person as `child` and each candidate as `parent`; that is what
    lets two competing sets of parents coexist for one child (SPEC §4), because nothing chooses
    between them until a status and a score do. Not named `ClaimRole`, which is the role-edge row
    itself in `domain/entities.py`: the vocabulary and the row are different things.

    `mother` and `father` are stated positions, not a second kind of parenthood: a GEDCOM family
    record names its husband and wife explicitly (HUSB/WIFE), and discarding that would leave two
    competing mothers indistinguishable from one mother and one father -- the exact case SPEC §4's
    conflict rule exists for. A claim may still use plain `parent` when the record states only
    parenthood; projection then falls back to recorded sex (ADR-011, refined by ADR-012).

    `claim_role.role` stays free TEXT in the schema: marriage, witness and godparent roles arrive
    with their own tasks, and a CHECK here would make every new role a migration. Traversal simply
    ignores roles it does not know rather than guessing what they connect.
    """

    CHILD = "child"
    PARENT = "parent"
    MOTHER = "mother"
    FATHER = "father"


class ParentSlot(StrEnum):
    """Which parent position a candidate occupies -- what separates two candidates from a family.

    SPEC §4's "two *different* parents both proven" is about candidates competing for **one
    position**, and nothing else distinguishes positions: an ordinary child with a recorded mother
    and father would otherwise read as a conflict on every screen. The slot therefore comes only
    from what was recorded, in this order (ADR-012):

    1. the position the claim itself stated -- `mother`/`father` role edges come straight from a
       family record's HUSB/WIFE and outrank everything else;
    2. the person's recorded sex, mapped by whoever read the record; plain `parent` falls back here.

    Absent both, :attr:`UNKNOWN` -- never inferred from a surname or given name, which would put an
    invention into the one structure that has to show alternatives (SPEC §12).
    """

    FATHER = "father"
    MOTHER = "mother"
    UNKNOWN = "unknown"


class EventType(StrEnum):
    """Life events, spelled as GEDCOM spells them."""

    BIRTH = "Birth"
    BAPTISM = "Baptism"
    MARRIAGE = "Marriage"
    DEATH = "Death"
    BURIAL = "Burial"
    IMMIGRATION = "Immigration"
    EMIGRATION = "Emigration"
    NATURALIZATION = "Naturalization"
    MILITARY = "Military"
    CENSUS = "Census"
    PROPERTY_PURCHASE = "PropertyPurchase"
    WILL = "Will"
    PROBATE = "Probate"


class ComparisonResult(StrEnum):
    """Three-valued comparison for uncertain genealogical values.

    ``INDETERMINATE`` exists so that missing information never masquerades as a contradiction — an
    approximate 1884 and an exact 12 Mar 1884 do not conflict, they simply cannot be decided.
    """

    CONSISTENT = "consistent"
    CONFLICTING = "conflicting"
    INDETERMINATE = "indeterminate"


class ConflictSeverity(StrEnum):
    """How much a contradiction costs the conclusion it sits on (SPEC §5 `consistency`).

    The two words are not adjectives of emphasis: they select different policy values, major
    scoring consistency at 0.0 and minor at 0.4, and only *major* conflicts block `PROVEN`.
    Severity that nobody could derive would make "proven" rest on how strongly the recorder
    felt about it.

    Severity is therefore derived rather than typed — see
    :func:`genealogy_pro.evidence.contradictions.classify_severity`, which produces it from
    :class:`ComparisonResult`. Nothing here is guessed when a comparison cannot speak, which is why
    ``INDETERMINATE`` yields no conflict at all and has deliberately no severity of its own.
    """

    #: The two assertions cannot both be true of the same fact: competing parentage, two dates
    #: whose stated extents exclude each other, two places that exclude one another.
    MAJOR = "major"

    #: A real discrepancy that leaves the conclusion standing — a name spelled otherwise, a place
    #: recorded at a coarser level that still contains the finer one.
    MINOR = "minor"


class ResolutionOutcome(StrEnum):
    """How a contradiction was closed. `NULL` in storage means it is still open.

    SPEC §5 needs more than a timestamp: "conflict resolved in this claim's favour" scores 0.7
    while an unresolved one scores 0.4 or 0.0, and `resolved_at` alone cannot tell those apart
    from a conflict that was simply dropped. Recording the outcome is what keeps §12's "never
    delete contradictions" honest — the row stays and says why it stopped mattering.
    """

    #: One side was preferred over the other; `contradiction.preferred_side` names which.
    RESOLVED_IN_FAVOUR = "resolved_in_favour"

    #: Both statements turn out true under a better reading — old-style and new-style dates for a
    #: single baptism, or a widow remarrying under both surnames. Neither side is discarded.
    RECONCILED = "reconciled"


class TriState(StrEnum):
    """Yes / no / we-do-not-know. Used for `living`, where silence is not evidence."""

    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


class ProvenanceAction(StrEnum):
    """Mutations recorded in the append-only provenance log (SPEC §4)."""

    CREATED = "created"
    UPDATED = "updated"
    TOMBSTONED = "tombstoned"
    STATUS_CHANGED = "status_changed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class ActorKind(StrEnum):
    """Who did it: the audit trail separates human work from machine suggestions."""

    USER = "user"
    SYSTEM = "system"
    AI_SUGGESTION = "ai_suggestion"


@dataclass(frozen=True, slots=True)
class ProofGate:
    """The counts a conclusion needs alongside the `proven` band to be recorded as `PROVEN`.

    SPEC §5 keeps every number in one place and forbids any module from hardcoding a threshold. The
    score half of that gate is already here as the band table: asking for `ConfidenceBand.PROVEN`
    is asking for 95, so restating it would create a second boundary free to drift.

    These two counts live in `domain` rather than `evidence/policy.py`, where they might
    otherwise belong, because storage enforces them on every write and openspec/config.yaml forbids
    `storage-sqlite` importing the evidence engine. The band table above sets that precedent:
    normative numbers go in the module everything may read, and policy consumes rather than
    defines them.
    """

    #: Distinct sources supporting the claim. One document cannot corroborate itself.
    min_sources: int = 2

    #: Distinct *root originals* behind those sources (SPEC §5, "Counting witnesses"). Copies of
    #: one register page on two websites count once, which is what stops a duplicate proving
    #: anything.
    min_independent_originals: int = 2

    #: Distinct supporting sources issued by an authority -- tiers that can stand on their own as
    #: proof (`SourceTier.can_alone_establish_proof`). SPEC §5's tree rule, enforced at write time:
    #: a T4 user-generated tree record can never by itself satisfy `PROVEN`. Under the ratified
    #: weights this changes nothing observable (an all-tree claim caps below `proven`), which is
    #: precisely why behaviour tests alone could never catch its absence -- a pack re-weighting
    #: `source_quality` would let hearsay reach 95 and pass every other condition.
    min_authority_backed_sources: int = 1


class ResearchItemState(StrEnum):
    """Where one queued search sits. `failed` stays eligible; a finished search does not."""

    PENDING = "pending"
    NEEDS_CONFIRMATION = "needs_confirmation"
    WAITING_USER = "waiting_user"
    FOUND = "found"
    NOTHING_FOUND = "nothing_found"
    FAILED = "failed"
    SKIPPED = "skipped"


class ResearchLogOutcome(StrEnum):
    """What one search came back with, kept even when it found nothing."""

    FOUND = "found"
    NOTHING_FOUND = "nothing_found"
    FAILED = "failed"
    SKIPPED = "skipped"


#: The single instance every gate check reads. Changing proof standards means changing this and the
#: policy version, never editing a comparison in whichever module happens to be checking.
PROOF_GATE: Final[ProofGate] = ProofGate()
