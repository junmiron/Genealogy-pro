# ADR-027 — AI behaviour is tested by replaying recorded bytes, not by faking a model

Status: accepted (Task 1.20, SPEC §11). Ratified 2026-11-10.

Code: `scripts/record_llm_fixtures.py`, `tests/fixtures/llm/strata.json`,
`tests/fixtures/llm/strata-page.jpg`, `tests/integration/test_ai_recorded_fixtures.py`.

## Context

SPEC §11 says CI has "no live model and no network — AI calls replay from recorded fixtures
(`tests/fixtures/llm/`), captured once against your actual models." The directory did not exist.
What the suite had instead were in-process fake transports: objects with a `request` method that
returns a canned dict. Those satisfy "no live model" but not "recorded fixtures", and they carry a
quiet failure mode. A fake returns what the person writing the test expected the server to return.
Every assertion built on it verifies the test author's guess about the wire, not the corridor's
behaviour on the wire. When the real Strata instance answered a page with 32 segments, two of them
identical, a confidence of 0.2 on a garbled name and a 404 on `/v1/embeddings`, none of that was in
the suite's reach.

## Decision

Fixtures are captured by running the real corridor against the real server and recording every
exchange, refusals included. `scripts/record_llm_fixtures.py <backend> <page-image>` wraps
`HttpTransport` in a `RecordingTransport` that logs method, URL, payload and response (or the error
the transport raised) for each call, and writes them to `tests/fixtures/llm/<backend>.json` next to
the page image it used. A transport that records only successes would let a bug hide in the shape
of a failure, so the recording path catches `AiError` and stores the refusal as the fixture's answer.

The replay test drives that JSON through the same objects production uses — `RecordingTransport` fed
into `ChatClient`, then `preflight_for`, `transcribe_page`, `extract_record` and
`proposals_from_extraction`, ending in the real review queue — and asserts on the observed values:
the segment count, the exact confidences, that a repeated line is stored once, that every extracted
quote is on the page, that proposals arrive as `pending` with no claim and no evidence row behind
them, and that embeddings stay unclaimed because the recorded probe answered 404.

Re-capture is a command, not a ceremony. It is run when a model is swapped out, and the diff in the
JSON is the evidence of what changed.

## Alternatives considered

- **Keep the hand-written fakes.** Rejected: they are not fixtures, and the SPEC sentence the suite
  claims to satisfy names a directory that does not exist. The fakes stay in the suite — they are the
  right tool for exercising a specific malformed response on demand — but they no longer stand in for
  "what the model actually does".
- **Run the real model in CI.** Rejected outright by SPEC §11, and practically: a GPU inference pass
  makes a 4-minute suite into an hour, and the answer is not reproducible run to run.
- **Store the model's prose in the test file as a string.** Rejected: it loses the method, the URL and
  the call order, which is precisely what a provider's API contract is made of. A transcription that
  arrives through the wrong endpoint is not a transcription.
- **Record a synthetic page.** Rejected: a solid-colour PNG proves the gateway accepts a picture, not
  that the corridor survives a model reading handwriting badly. The captured page is a real 1905
  metric extract of an 1812 baptism record, and the model's reading of it is genuinely poor in places.
  That is the value being preserved.

## Consequences

- A model change now shows up as a fixture diff, and any change to the prompt, the token budget or the
  segment parser that alters behaviour on a genuine page fails the replay suite without a GPU.
- The fixtures are a snapshot of one machine's models. `scripts/record_llm_fixtures.py` must be re-run
  per developer's server before the replay tests can be trusted locally; the CI suite itself only
  needs the recorded bytes.
- The recorded page is a real archival scan checked into the repository. It is public-domain
  Wikimedia material, and the recording script writes it alongside the JSON so the two cannot drift
  apart.
- Harder: the replay tests are sensitive to how many calls the corridor makes. A refactor that merges
  two calls changes the fixture's length, and the assertion has to be re-recorded rather than patched
  by hand — which is the point.
