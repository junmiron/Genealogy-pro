# Design: research runs

## Context

The deep research agent answers one question per person: it lists gaps and a pile of links.
Nothing remembers what was already searched, what came back, or what found nothing, so the same
search is repeated and the app cannot plan the next step.

A run is one working session over chosen people. It builds a queue of searches from their gaps,
keeps a durable log of every outcome, and sends what is found to review without accepting any of
it.

What the design must respect:

- The browser decides nothing: proposals stay pending until a person decides them
  (`review/queue.py`).
- A person judged living is never sent to an external site; an unknown status waits for the user.
- Search terms are the identity: the same terms must mean the same search across restarts.
- A pack (`packs/<country>/pack.yaml`) is the declarative record catalog. A source is one open
  register in a pack; a lead is the existing ranked link to one source.
- `research/agent.py` already computes a person's gaps and one lead per source.
- `review/arrivals.py` reads a pasted delimited arrival table without a model.
- `privacy/living.py` answers living status, given a reference year.
- `storage/research_runs.py` holds the run, item and log records (`0013_research_run.sql`).

## Goals / Non-Goals

**Goals:** a queue and a log shared by the user and future executors, proved by two properties: a
completed search is never queued twice, and a run survives a restart.

**Non-Goals:** browser automation (`add-assisted-search`), follow-up searches planned from
accepted findings (not in this change), model-generated spelling suggestions, and any run setting
a claim's status.

## Decisions

### Search identity

An item's key is the source's catalog id, the folded given name, the folded surname set (sorted,
joined by `+`) and the year window (`from-to`, or `*` when none). Folding ignores case, accents
and extra whitespace. One builder in `research/runs.py` produces it and nothing else formats it.
The key de-duplicates items inside one run; the log's outcome, not the key, decides whether a
search is queued again.

### Living status

Living status is evaluated before an item is keyed. A person judged living is never searched, and
the run records a `skipped` item with the reason. An unknown status queues the item as
`needs_confirmation` until the user confirms it. The run stores the reference year it used (its
creation year), and reads the effective status: stored when the researcher overruled the
heuristic, otherwise derived.

### People on one item

An item keeps person links, each with its own clearance (`eligible`, `needs_confirmation`,
`excluded`). It is runnable only when every link is cleared; its rank is the best rank among its
links; the run lists every excluded link with its reason. Editing a person does not rewrite an
existing item: new terms make a new item, and the old log entry keeps answering for the old ones.

### Item lifecycle

`pending` -> `needs_confirmation` (unknown living status) -> `pending` (user confirmed);
`pending` -> `running` (claimed by an executor) -> `done`. `waiting_user` means an assisted search
waits for the user's captcha or paste. The log is authoritative for the outcome (`found`,
`nothing_found`, `failed`, `skipped`), and the item state never repeats it. One operation records
an outcome: it appends the log entry, sets the item to `done` and creates the proposals in one
transaction, modelled on `review/queue.py`.

### Source fit

A gap is typed (`birth`, `death`, `parents`), and one table maps each to the record types that
answer it, reusing the packs' record-type vocabulary and `review/intake` where it fits. A source
fits when its record types intersect the gap's types. Year fit waits until pack registers declare
their coverage; until then an item never claims a source covers its years. Ranking reuses the
existing lead order (priority, tier) and the pack corridors. "Recorded places" means the person's
event places, read from the place-linked claims.

### Year window

An arrival item's window is `[first_known_year, last_known_year]`: the start is the earliest known
life date (birth, baptism), and the end is the earliest of the death or burial year, the birth year
plus `ARRIVAL_SPAN_YEARS` (60, the span within which a migrant can arrive), and the source's
declared last year. With no known year the item carries no window and its key says so (`*`); the
user may enter one, and a wider window supersedes the narrower item.

### Results and outcomes

Pasted text goes through the arrival reader and intake. A parsed page with at least one row is
`found`; a parsed page with no rows is `nothing_found`; an unparseable page or a refused host is
`failed` and stays eligible. When the row count equals the source's limit, the response says the
list may be short. Proposals are always pending; a run never accepts one.

### Re-running, order and size

The log's latest outcome blocks a key when it is `found` or `nothing_found`; a forced re-run records
a new entry and keeps the old. Items are ordered by gap kind (birth, death, parents), source tier,
source id and key, and the queue is read a page at a time (50), one item per person per source.
Items are built once at run creation from a snapshot, and a person edit builds a new item. Any
search started from the lead list writes the log through the same writer. Log rows are kept;
deleting a completed run deletes its items and leaves the log as the record of what was searched.

### The paste action, not an executor interface

The paste action is an ordinary route. The assisted search adds its executor later, reading
`AccessDecision` for permission instead of re-deriving it.

### Spellings

Spellings come from the pack's variant rules and recorded name variants only.

## Alternatives considered

- Queue storage: the planner's JSON session file. Rejected: backup and restore already cover the
  database, and a JSON file has no referential checks.
- Item identity: one row per person. Rejected: the same search would repeat for every sibling.
- Year window: exact match on the window. Rejected: a widened search would repeat the narrower one.
- Item states: the seven-state list. Rejected: four states restate the log and two both mean "the
  user must act".
- Executor interface: ship it now. Rejected: a protocol with one implementation and no caller is
  speculative; the assisted search will add it against `AccessDecision`.
- Spellings: model-generated. Rejected: the spec requires the same queue with every model server
  off.
- Gap vocabulary: prose gaps. Rejected: a prose gap cannot be matched against record types.

## Architecture

1. **Create a run** for chosen people. Build items from a snapshot of each person's gaps: type the
   gap, filter living status, fit sources, key the search, merge people with the same key. Persist
   the run, its items and the skipped reasons.
2. **Work an item.** An executor (assisted) or the user (paste) produces a result.
3. **Record the outcome.** Arrival text goes through `review/arrivals.py` and intake into pending
   proposals; then the transactional "record outcome" writes the log entry, the item state and the
   proposals together.
4. **Read.** The panel shows one source at a time, every candidate row, and none preselected.

## Risks / Trade-offs

- [A possibly living person's name is sent to a third-party site] -> living status gates the item
  before keying; an unknown status waits for confirmation, and the access method gates unattended
  runs.
- [A whole-tree run makes a huge queue] -> one item per person per source, a capped and paged read,
  and ordering by gap kind.
- [The window misses a late migrant] -> a wider window supersedes the old item, and the span is a
  named constant.
- [Pasted text is untrusted] -> it goes through intake, which only creates pending proposals.
- [The log suppresses a search forever] -> a forced re-run exists and records a new entry.
- [A key mismatch silently disables de-duplication] -> one builder, with a property test that
  equivalent inputs give equal keys.
- [Migration or restore fails] -> a backup runs before every migration, and the tables are
  ordinary record tables.

## Migration Plan

`0013_research_run.sql` adds three tables and their indexes; existing databases get them empty.
Backup and restore cover them because they are ordinary record tables. Reverting the code leaves
the tables and their data in place, and nothing else reads them.

## Traceability

| Design section | `research-runs` requirement |
|---|---|
| Search identity, Living status, People on one item | A run is a repeatable queue of searches; Living people are not sent to external sites |
| Item lifecycle, Re-running, order and size | Every search is remembered |
| Results and outcomes, The paste action | Results are reviewed, never accepted by the run |
