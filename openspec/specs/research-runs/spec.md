# research-runs Specification

## Purpose

Turns research gaps into a queue of searches that can be worked through over days, remembers every outcome, and sends what is found to review without accepting any of it.

## Requirements

### Requirement: A run is a repeatable queue of searches

The system SHALL build queue items from the chosen people's gaps, each naming a source, surname spellings and a year window, limited to sources whose record types and years fit the gap. Identical searches for different people MUST appear once. The same data MUST produce the same queue in the same order.

#### Scenario: Siblings share one search

- **WHEN** two chosen people need the same source, surname and years
- **THEN** the queue holds one item that names both

#### Scenario: No model is needed

- **WHEN** every local model server is off
- **THEN** the run builds the same queue from the pack's spelling rules

### Requirement: Living people are not sent to external sites

The system MUST NOT create a search for a person judged living, and MUST NOT send the name of a person whose living status is unknown until the user confirms it.

#### Scenario: A living person is skipped

- **WHEN** a chosen person is judged living
- **THEN** no item is created for them and the run says why

#### Scenario: Unknown status waits

- **WHEN** a chosen person's living status is unknown
- **THEN** their items wait for the user's confirmation

### Requirement: Every search is remembered

The system SHALL record each search's source, terms, date and outcome, including searches that found nothing, and MUST keep the log across restarts. A completed search MUST NOT run again unless the user asks.

#### Scenario: Nothing found is kept

- **WHEN** a search returns no records
- **THEN** the log records that outcome and a later run does not queue it again

#### Scenario: A failure is not an empty result

- **WHEN** a search cannot be completed
- **THEN** the item is marked failed and stays eligible to run

### Requirement: Results are reviewed, never accepted by the run

The system SHALL show every candidate record a search returned and MUST create only pending proposals. It MUST say when a source may have cut the list short.

#### Scenario: Several passengers match

- **WHEN** results hold more than one row resembling a person
- **THEN** all of them are shown and none is preselected as accepted

#### Scenario: Pasted results close an item

- **WHEN** the user pastes results into a queue item
- **THEN** they are read by the same intake as an upload and the item records the outcome
