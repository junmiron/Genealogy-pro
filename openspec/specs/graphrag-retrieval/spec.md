# Spec Delta

## Purpose

Answers a question from the corpus inside the window the loaded model can hold, and refuses when the corpus cannot support an answer instead of filling the gap with something plausible.

## Requirements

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

### Requirement: The embedding model is chosen from a fallback chain

The system SHALL try the embedding-model candidates in order and MUST use the first that loads, preferring `multilingual-e5-small`, then `paraphrase-multilingual-MiniLM-L12-v2`, then `granite-embedding-278m-multilingual`. When none loads, the vector half MUST report that it is unavailable and the search MUST still answer from the lexical index.

#### Scenario: The primary model cannot load

- **WHEN** `multilingual-e5-small` fails to load and the MiniLM model loads
- **THEN** the vector half uses the MiniLM model

### Requirement: Embeddings are role-aware

The system SHALL embed a search query with the query convention its model documents and a stored document with the passage convention, so a query and a passage are never embedded under the wrong one.

#### Scenario: An E5 model gets its prefixes

- **WHEN** `multilingual-e5-small` embeds a search query and a stored document
- **THEN** the query text carries `query: ` and the document text carries `passage: `

### Requirement: Vectors are read at their stored width and can be replaced

The system SHALL read a stored embedding at the width its bytes hold, and MUST offer a re-index that replaces existing vectors, because vectors from two models cannot be compared.

#### Scenario: A re-index replaces vectors of another model

- **WHEN** `gpro retrieval index --reindex` runs on a database holding 384-dim vectors while a 768-dim model is loaded
- **THEN** every row is re-embedded and no old vector remains
