# Name-variant corpus (Task 0.4)

`variant_pairs.json` is the acceptance corpus for name comparison: it is what "real variant pairs match,
non-pairs stay below" means in practice (SPEC §11, unit level).

## Provenance — read before adding pairs

Pairs are **constructed** from attested Galician/Spanish orthographic and scribal variation. None was
copied from a user's tree, an export, or a published genealogy, and the surnames are common ones chosen
so this file can be committed without carrying anyone's family data. Keep it that way: personal values
from `tests/fixtures/gedcom/myheritage_sample/` must never be copied here.

| Group | Meaning | Asserted |
|---|---|---|
| `variants` | two writings of one name | score ≥ 0.90 |
| `distinct` | different people whose names share parts | score ≤ 0.80 |
| `unsolvable_by_name_alone` | different people whose names genuinely look alike | score > 0.80 — on purpose |

## Measured separation

Scored with the Galicia rule set (`x_j_g_swap`, `u_o_confusion`, `ll_y_swap`, `b_v_swap`,
`iberian_phonetics`) via `compare_names`:

| Group | n | min | max |
|---|---|---|---|
| variants | 20 | 0.9489 | 1.0000 |
| distinct | 7 | 0.4500 | 0.7250 |
| unsolvable_by_name_alone | 3 | 0.9031 | 0.9700 |

Thresholds live in `tests/unit/normalization/test_names.py`, not in the engine: SPEC §5 keeps
`evidence/policy.py` as the only home for decision thresholds, and this corpus proves the scores are
*separable* rather than choosing where the line sits.

## The blind spot is part of the fixture

`unsolvable_by_name_alone` asserts these pairs score **high**. They are different people — brother and
sister one letter apart (`Felipe` / `Felipa`), or surnames sharing most letters (`Caballero` /
`Carballa`) — and no spelling metric can separate them. Recording that as expected behaviour is the
point: it is why SPEC §5 requires parents, birth year and place in any merge decision, and why nothing
in this app merges on a name score alone. If a future change starts separating them, the test fails and
someone has to look at why.

## Adding a pair

Add it under `variants` or `distinct` with a one-line `why`. If it belongs in neither — a real case the
scores get wrong — put it in `unsolvable_by_name_alone` with an explanation rather than deleting it or
moving the thresholds. A pair that only passes after the thresholds move is a finding about the metric,
not a reason to move them.
