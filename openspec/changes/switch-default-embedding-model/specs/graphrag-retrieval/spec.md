# Spec Delta

## ADDED Requirements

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
