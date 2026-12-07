# Spec Delta

## Purpose

Answers a question from the corpus inside the window the loaded model can hold, and refuses when the corpus cannot support an answer instead of filling the gap with something plausible.

## ADDED Requirements

### Requirement: Retrieval combines lexical and vector search

The system SHALL answer from full-text search and, when vectors exist, from similarity search, merging both into one ordered package. Query text MUST be sanitised so punctuation cannot break the search, and the vector half MUST be skipped entirely when the corpus holds no vectors.

#### Scenario: The vector half reaches what the words cannot

- **WHEN** a record matches the question by meaning but not by words
- **THEN** it appears in the package when vectors are indexed

#### Scenario: No vectors means no model is loaded

- **WHEN** the corpus holds no vectors
- **THEN** the lexical answer is produced without loading an embedding model

### Requirement: The package fits the model's window and says what it cut

The system SHALL size the answer to the loaded model's context, MUST report the token count and budget it used, and MUST list the evidence it omitted instead of dropping it silently. A budget too small to answer MUST produce a refusal, not a truncated answer.

#### Scenario: A small budget refuses rather than truncating

- **WHEN** the configured budget cannot hold a usable answer
- **THEN** the result is a refusal and names what was cut

#### Scenario: The result discloses what it cut

- **WHEN** the package fills the window
- **THEN** the omitted evidence is listed with the package

### Requirement: The engine refuses to answer without evidence

The system SHALL refuse with a stated reason when the corpus holds nothing relevant or the answer would be too thin, and MUST return that refusal as a normal result.

#### Scenario: A question nothing matches is refused

- **WHEN** the corpus contains no matching evidence
- **THEN** the answer is a refusal naming what was searched

### Requirement: Every citation in an answer comes from the package

The system SHALL cite only the identifiers it retrieved, and MUST NOT produce an answer that names a record the package never contained.

#### Scenario: An answer citing an unretrieved record is refused

- **WHEN** a drafted answer names a record absent from the package
- **THEN** the answer is refused rather than shown
