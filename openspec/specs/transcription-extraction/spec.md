# Spec Delta

## Purpose

Reads a handwritten or printed page with a local vision model and turns the reading into suggestions a human decides on, never into conclusions the model wrote.

## Requirements

### Requirement: Transcription carries per-segment confidence and a review band

The system SHALL return transcribed text with a confidence for each segment and MUST classify the result for review: trusted at ninety-five or above, review recommended from eighty to ninety-four, manual review required from seventy to seventy-nine, and uncertain below seventy. No band MAY be auto-accepted.

#### Scenario: A low-confidence reading is never accepted on its own

- **WHEN** a transcription scores below seventy
- **THEN** it is marked uncertain and waits for a human

#### Scenario: A trusted reading is still a proposal

- **WHEN** a transcription scores ninety-five or above
- **THEN** it is marked trusted and still enters the review queue

### Requirement: Extraction produces proposals, not conclusions

The system SHALL turn an extracted record into proposed evidence carrying the model id, prompt hash, raw response and timestamp, and MUST NOT write a claim, a status or a person from model output.

#### Scenario: A validated extraction lands only in the queue

- **WHEN** an extraction passes validation
- **THEN** its rows appear in the review queue and nothing appears in the conclusion tables

#### Scenario: A proposal keeps the page and prompt it came from

- **WHEN** a proposal is stored
- **THEN** it names the source page and the prompt that produced it

### Requirement: The review queue is the only door and every decision is audited

The system SHALL decide only pending proposals, MUST require a reason to reject, MUST record an optional human correction without discarding the model's words, and MUST write the decision with provenance naming the model that suggested and the human who decided. A decided proposal MUST leave the pending queue but stay readable.

#### Scenario: A model cannot withdraw its own suggestion

- **WHEN** the AI layer attempts to decide or remove a proposal
- **THEN** the attempt fails

#### Scenario: Rejecting at second glance

- **WHEN** a proposal has already been decided and a second decision is attempted
- **THEN** the second decision is refused

#### Scenario: Accepting reaches the scored tree

- **WHEN** a pending proposal is accepted
- **THEN** evidence citing the source and a hypothesis claim are written, and the tree read path shows them

### Requirement: Lineage suggestions are queued but never accepted as facts

The system SHALL queue a suggested parent or spouse relationship and MUST refuse to accept it as an established conclusion, because a relationship needs evidence the model did not supply.

#### Scenario: A lineage suggestion cannot be accepted as a fact

- **WHEN** a queued lineage suggestion is accepted
- **THEN** the acceptance is refused rather than writing a proven relationship

### Requirement: Transcription time is pinned to recorded bytes

The system SHALL hold one 300 dpi page to sixty seconds at p95, with a hard three-hundred-second cap and cancellation, and MUST check the timing against recorded fixture bytes rather than a claim.

#### Scenario: A recorded page proves the budget is reachable

- **WHEN** the recorded fixture is replayed
- **THEN** its measured round-trip stays inside the target and exceeding it fails the check

### Requirement: Arrival records are read row by row from the source text

The system SHALL read an arrival record as rows of name, age, origin, birth place, departure port, ship, arrival date and destination. Every value MUST appear in its row's text, or, for departure port, ship, arrival date and destination, in a heading quoted from the same transcript. A value found in neither MUST reject the whole extraction.

#### Scenario: A value borrowed from another passenger is refused

- **WHEN** an extraction gives one passenger an origin that appears only in another passenger's row
- **THEN** the extraction is rejected and nothing is queued

#### Scenario: A missing field stays empty

- **WHEN** a record names no destination
- **THEN** the destination is empty and none is inferred from the archive or the region pack

#### Scenario: The page heading names the destination

- **WHEN** the pasted CEMLA page includes the sentence saying its records are arrivals to Argentina
- **THEN** the destination is Argentina and the extract quotes that sentence

#### Scenario: A departure port is not a destination

- **WHEN** a results table has a `Puerto` column naming the port of departure and no destination column
- **THEN** the port is read as the departure port and the destination stays empty

#### Scenario: A birth place is not an origin

- **WHEN** a results table has a `Lugar de Nacimiento` column
- **THEN** its value is read as the birth place and the origin stays empty

#### Scenario: A two-digit age is kept

- **WHEN** a row states an age of 19
- **THEN** the age is read from that row without being refused as too short

### Requirement: Delimited arrival text is read without a model

The system SHALL parse arrival text separated by tabs, semicolons or commas that has a recognised Spanish or English header row, with every model server off. Text it cannot parse MUST NOT be guessed at.

#### Scenario: A pasted results table is read with no model server

- **WHEN** a tab-separated table with recognised headers is submitted and no model server is running
- **THEN** one row is read for each passenger line

#### Scenario: Page text around the table is ignored

- **WHEN** a copied CEMLA page has controls above the table and a result count below it
- **THEN** only the passenger lines are read as rows

#### Scenario: Only part of the results was copied

- **WHEN** the page says there are more results than the passenger lines submitted
- **THEN** the response says how many were read out of how many

#### Scenario: Unrecognised free text with no model

- **WHEN** free text is submitted and no model server is running
- **THEN** no row is read, nothing is queued, and the reason is reported

### Requirement: Row names decide which rows are proposed

The system SHALL compare each row's name with the selected person's name using the existing name comparison. With several rows, only matching rows MUST be proposed. A single row whose name does not match MUST be proposed as uncertain. Every row not proposed MUST be reported with a reason.

#### Scenario: Other passengers are not attributed to the person

- **WHEN** a table lists three passengers and one matches the selected person
- **THEN** one proposal is queued and the other two rows are reported as not proposed

#### Scenario: Two rows carry the same name

- **WHEN** two rows of one table match the selected person
- **THEN** both are queued as uncertain and deciding one leaves the other pending

#### Scenario: A rewritten surname on a single record

- **WHEN** a record with one row spells the name too differently to match
- **THEN** the proposal is queued as uncertain with the reason

### Requirement: An arrival row proposes a migration and nothing else

The system SHALL turn a proposed row into one pending migration proposal whose value is the stated destination, whose date is the stated arrival date, and whose extract is the source text it was read from. A row with no ship, arrival date or destination MUST NOT be proposed.

#### Scenario: Accepting an arrival reaches the scored tree

- **WHEN** a pending arrival proposal is accepted
- **THEN** evidence quoting the row and a migration hypothesis are written and scored

#### Scenario: A year-first date is stored in a readable form

- **WHEN** a row states the arrival date as 1950/05/28
- **THEN** the proposal date is 1950-05-28 and the extract still shows 1950/05/28

#### Scenario: A birth year on a manifest is not an arrival

- **WHEN** a row also states a birth year
- **THEN** that year is not used as the arrival date

#### Scenario: Command-line transcription uses the same rules

- **WHEN** `gpro ai transcribe` reads a page whose record type is an arrival type
- **THEN** its proposals follow the arrival rules
