"""Region packs (SPEC §7): declarative data per geography, validated at the load seam.

The engine reads only pack fields; this package turns `pack.yaml` into frozen values that
normalization and future evidence code consume explicitly — nothing registers itself
globally, and no geography enters the engine another way.
"""
