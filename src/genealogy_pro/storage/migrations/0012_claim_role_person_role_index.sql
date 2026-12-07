-- 0012_claim_role_person_role_index.sql - cover the graph walk origin lookup.
-- The ancestor/descendant walk filters claim_role by (person_id, role). The existing
-- ix_claim_role_person(person_id) covers person_id only; this covering index lets SQLite
-- seek by person and role and read claim_id without touching the table row.

CREATE INDEX IF NOT EXISTS ix_claim_role_person_role
    ON claim_role (person_id, role, claim_id);
