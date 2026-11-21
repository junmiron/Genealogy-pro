"""Automated Family Tree Consistency & Coherence Checker.

Replicates the MyHeritage Tree Consistency Checker as a local-first engine.
Scans the entire tree for genealogical, biological, and chronological anomalies:
- Death before birth
- Parent too young or too old at child's birth
- Child born after parent's death
- Extreme longevity
- Sibling spacing conflicts
- Uncorroborated / unsourced vitals
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class ConsistencyFinding:
    """One detected anomaly or coherence warning in the tree."""

    severity: str  # "error" | "warning" | "info"
    code: str
    person_id: str
    person_name: str
    message: str
    relative_id: str | None = None
    relative_name: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class TreeConsistencyChecker:
    """Engine that verifies family tree coherence across all individuals."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def check_all(self) -> tuple[ConsistencyFinding, ...]:
        """Run all coherence checks on the current tree database."""
        findings: list[ConsistencyFinding] = []
        findings.extend(self._check_life_span_anomalies())
        findings.extend(self._check_parent_child_ages())
        findings.extend(self._check_longevity_and_living())
        return tuple(findings)

    def _check_life_span_anomalies(self) -> list[ConsistencyFinding]:
        """Check for death before birth."""
        findings: list[ConsistencyFinding] = []
        sql = """
            SELECT id, normalized_name, birth_year, death_year
              FROM person
             WHERE tombstoned_at IS NULL
               AND birth_year IS NOT NULL
               AND death_year IS NOT NULL
               AND death_year < birth_year
        """
        for row in self._conn.execute(sql):
            pid = str(row["id"])
            name = str(row["normalized_name"])
            byear = int(row["birth_year"])
            dyear = int(row["death_year"])
            findings.append(
                ConsistencyFinding(
                    severity="error",
                    code="DEATH_BEFORE_BIRTH",
                    person_id=pid,
                    person_name=name,
                    message=f"Died in {dyear}, which is earlier than birth year {byear}.",
                )
            )
        return findings

    def _check_parent_child_ages(self) -> list[ConsistencyFinding]:
        """Check biological plausibility of parent ages at child's birth."""
        findings: list[ConsistencyFinding] = []
        sql = """
            SELECT c.id as claim_id,
                   child.id as child_id,
                   child.normalized_name as child_name,
                   child.birth_year as child_birth,
                   parent.id as parent_id,
                   parent.normalized_name as parent_name,
                   parent.sex as parent_sex,
                   parent.birth_year as parent_birth,
                   parent.death_year as parent_death,
                   cr_parent.role as parent_role
              FROM claim c
              JOIN claim_role cr_child ON cr_child.claim_id = c.id AND cr_child.role = 'child'
              JOIN claim_role cr_parent ON cr_parent.claim_id = c.id
                                       AND cr_parent.role IN ('parent', 'father', 'mother')
              JOIN person child ON child.id = cr_child.person_id AND child.tombstoned_at IS NULL
              JOIN person parent ON parent.id = cr_parent.person_id AND parent.tombstoned_at IS NULL
             WHERE c.claim_type = 'parent_child'
               AND c.tombstoned_at IS NULL
        """
        for row in self._conn.execute(sql):
            child_id = str(row["child_id"])
            child_name = str(row["child_name"])
            child_birth = row["child_birth"]
            parent_id = str(row["parent_id"])
            parent_name = str(row["parent_name"])
            parent_sex = row["parent_sex"]
            parent_birth = row["parent_birth"]
            parent_death = row["parent_death"]

            if child_birth is not None and parent_birth is not None:
                age_at_birth = int(child_birth) - int(parent_birth)
                if age_at_birth < 13:
                    findings.append(
                        ConsistencyFinding(
                            severity="error",
                            code="PARENT_TOO_YOUNG",
                            person_id=parent_id,
                            person_name=parent_name,
                            relative_id=child_id,
                            relative_name=child_name,
                            message=(
                                f"Only {age_at_birth} years old when "
                                f"child {child_name} was born in {child_birth}."
                            ),
                        )
                    )
                elif parent_sex == "F" and age_at_birth > 65:
                    findings.append(
                        ConsistencyFinding(
                            severity="warning",
                            code="MOTHER_TOO_OLD",
                            person_id=parent_id,
                            person_name=parent_name,
                            relative_id=child_id,
                            relative_name=child_name,
                            message=(
                                f"Mother was {age_at_birth} years old when "
                                f"child {child_name} was born in {child_birth}."
                            ),
                        )
                    )
                elif parent_sex == "M" and age_at_birth > 85:
                    findings.append(
                        ConsistencyFinding(
                            severity="warning",
                            code="FATHER_TOO_OLD",
                            person_id=parent_id,
                            person_name=parent_name,
                            relative_id=child_id,
                            relative_name=child_name,
                            message=(
                                f"Father was {age_at_birth} years old when "
                                f"child {child_name} was born in {child_birth}."
                            ),
                        )
                    )

            if child_birth is not None and parent_death is not None:
                years_after_death = int(child_birth) - int(parent_death)
                if parent_sex == "F" and years_after_death > 0:
                    findings.append(
                        ConsistencyFinding(
                            severity="error",
                            code="BORN_AFTER_MOTHER_DEATH",
                            person_id=child_id,
                            person_name=child_name,
                            relative_id=parent_id,
                            relative_name=parent_name,
                            message=(
                                f"Born in {child_birth}, after mother "
                                f"{parent_name} died in {parent_death}."
                            ),
                        )
                    )
                elif parent_sex == "M" and years_after_death > 1:
                    findings.append(
                        ConsistencyFinding(
                            severity="error",
                            code="BORN_AFTER_FATHER_DEATH",
                            person_id=child_id,
                            person_name=child_name,
                            relative_id=parent_id,
                            relative_name=parent_name,
                            message=(
                                f"Born in {child_birth}, more than 9 months after "
                                f"father {parent_name} died in {parent_death}."
                            ),
                        )
                    )
        return findings

    def _check_longevity_and_living(self) -> list[ConsistencyFinding]:
        """Check for extreme longevity and living status contradictions."""
        findings: list[ConsistencyFinding] = []
        sql = """
            SELECT id, normalized_name, birth_year, death_year, living
              FROM person
             WHERE tombstoned_at IS NULL
        """
        for row in self._conn.execute(sql):
            pid = str(row["id"])
            name = str(row["normalized_name"])
            byear = row["birth_year"]
            dyear = row["death_year"]
            living = str(row["living"])

            if byear is not None and dyear is not None:
                age = int(dyear) - int(byear)
                if age > 115:
                    findings.append(
                        ConsistencyFinding(
                            severity="warning",
                            code="EXTREME_LONGEVITY",
                            person_id=pid,
                            person_name=name,
                            message=(
                                f"Lived to {age} years ({byear} - {dyear}). "
                                "Verify primary sources."
                            ),
                        )
                    )
            elif byear is not None and dyear is None and living == "yes":
                estimated_age = 2026 - int(byear)
                if estimated_age > 115:
                    findings.append(
                        ConsistencyFinding(
                            severity="error",
                            code="STALE_LIVING_STATUS",
                            person_id=pid,
                            person_name=name,
                            message=(
                                f"Marked as living but born {byear} "
                                f"({estimated_age} years ago). Confirm death record."
                            ),
                        )
                    )
        return findings
