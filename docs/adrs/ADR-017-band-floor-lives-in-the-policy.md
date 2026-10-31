# ADR-017 — The tree band floor is a policy field, not a display constant

Status: accepted (Task 1.13, SPEC §3 "Derived tree projection", §4, §13).

## The problem

SPEC §3 says an edge is drawn "if any claim for that pair has status `PROVEN` or `HIGHLY_LIKELY`".
That sentence names a band, and three readers now need it: the CLI tree, the API tree, and the
browser. Three readers means three chances to write the rule down differently, and a tree whose
lines differ by surface is not a tree — it is three arguments wearing one picture.

The obvious first move is to put the check where the tree is printed:

```python
if band is ConfidenceBand.HIGHLY_LIKELY or band is ConfidenceBand.PROVEN:
    draw(edge)
```

That is exactly how v3's display code did it, and it is the same defect the policy object was built
to remove: a threshold stated at the point of use, invisible to the thing that decides the
threshold.

There is also a tempting reuse. `ConfidencePolicy` already carries `proof_gate_score` (95). Could
the tree just ask "is this proven?" No — SPEC §3 draws lines at `HIGHLY_LIKELY`, which is 85, and
`PROVEN` is a *research-grade* claim, not a *displayable* one. Conflating them would hide every
probable-but-uncorroborated line, which is precisely the gap SPEC §4 insists be reported.

## Decision

`ConfidencePolicy` gains one field:

```python
tree_band_floor: ConfidenceBand = ConfidenceBand.HIGHLY_LIKELY
```

`evidence/tree_view.py` takes the policy as an argument and asks it for the floor. No CLI, route,
component or report may name a band literal, and no caller may pass a floor as a parameter: the
floor comes from the policy that produced the score, so a display cannot lower the bar for the
thing it is displaying. The built tree echoes the floor it used (`TreeView.band_floor`), so every
surface can print which floor the picture was drawn at — a tree is only readable if the reader
knows what was left out and why.

This is a **display** floor, not a scoring rule. It decides what a tree shows; it does not change
what a stored score means. It therefore does **not** move `policy_version`: bumping the version
would claim a change in the arithmetic that scores conclusions, and there is none.

## Alternatives considered

- **Filter in each reader.** Rejected: three copies of one rule, and the drift is silent. A CLI
  that stops applying the floor looks like a tree with more evidence, not like a broken CLI.
- **Reuse `proof_gate_score`.** Rejected: `PROVEN` and "drawn in the tree" are different claims
  (SPEC §3 vs §5), and merging them hides the weak lines SPEC §4 requires be surfaced.
- **A `min_band` parameter on the read call.** Rejected: it lets a caller choose a weaker floor
  per surface, which is the failure mode the policy object exists to prevent. The projection does
  take `min_band` — but only as an argument the caller received from the policy, never as a free
  parameter a UI can set.
- **Leave the floor out of `ConfidencePolicy` and put it in a region pack.** Deferred: packs can
  already override weights, and a pack that wants stricter trees sets this field. Putting it
  nowhere would mean the default is not a policy value at all.

## Consequences

- A pack tightening trees changes one field and every reader follows; nothing else has to be
  touched.
- The floor is now inspectable: `TreeView.band_floor` and the CLI's `lines drawn at: highly likely
  or better` line both state it, so a reader can see what the picture excluded.
- Harder: a reader who wants a weaker tree must change the policy, not tick a UI box. That is
  deliberate. A dashed-edge toggle exists for showing unproven links on request, and it is
  labelled as such, because a dashed line in a printed tree is easy to mistake for a real one.
- Measured, not assumed: a 500-node tree read end-to-end (walk + projection + layout) came in at
  p50 19.0 ms, p95 25.3 ms against SPEC §13's 200 ms target.
