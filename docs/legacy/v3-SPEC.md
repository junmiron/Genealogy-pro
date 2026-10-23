# Genealogy Pro v3

Version: 3.0

Status: Specification

Authors:

- System Architect
- Coding Agent

---

# Purpose

Hermes Genealogy Pro v3 is an evidence-driven genealogy platform.

The purpose of the system is to discover, validate, store,
reason over, and export genealogical information while preserving
full provenance and auditability.

The system is designed to assist amateur and professional genealogists.

Every genealogical assertion must be traceable to primary or
secondary source evidence.

The system must never create unsupported lineage relationships.

The platform combines:

- Archive Retrieval
- OCR
- Transcription
- GEDCOM
- Evidence Analysis
- FAN Analysis
- Migration Reconstruction
- GraphRAG
- Neo4j Knowledge Graph
- MCP Connectors

---

# Objectives

The platform shall:

1. Search genealogical repositories

2. Retrieve historical records

3. Extract structured entities

4. Evaluate evidence quality

5. Build evidence chains

6. Construct family trees

7. Generate GEDCOM exports

8. Create professional research reports

9. Generate proof arguments

10. Explain every conclusion

---

# Core Principles

## Principle 1

Evidence Before Conclusion.

The system shall store evidence before
creating genealogical conclusions.

---

## Principle 2

Provenance Everywhere.

Every extracted fact must have:

- source
- citation
- confidence
- retrieval timestamp

---

## Principle 3

No Unsupported Relationships.

Parent-child relationships shall never
be created without supporting evidence.

---

## Principle 4

Auditability.

Users must be able to trace every conclusion
back to source documents.

---

## Principle 5

Hypothesis Preservation.

The system must not delete competing hypotheses.

Conflicting evidence must coexist.

---

# User Types

## Casual Researcher

Uses platform to build personal family tree.

Capabilities:

- search ancestors
- create reports
- export GEDCOM

---

## Professional Genealogist

Uses platform to produce formal research.

Capabilities:

- evidence adjudication
- FAN analysis
- migration reconstruction
- proof arguments

---

## Archivist

Uses platform to process records.

Capabilities:

- OCR
- transcription
- metadata extraction

---

## Research Team

Uses platform collaboratively.

Capabilities:

- work queues
- review workflow
- evidence approval

---

# Scope

Included:

- Spain
- Argentina
- Poland
- France
- Belgium

Supported archives:

- FamilySearch
- PARES
- AGN
- CEMLA
- Geneteka
- Szukaj
- Geneanet

Future archives must be integrated through MCP.

---

# Out Of Scope

The platform will not:

- modify archive websites
- bypass authentication protections
- store archival credentials in clear text
- generate fake evidence
- fabricate people
- fabricate records

---

# High-Level Architecture

User

↓

Research API

↓

Research Planner

↓

MCP Router

↓

Archive Connectors

↓

Evidence Extraction

↓

Neo4j Graph

↓

GraphRAG

↓

Reasoning Engine

↓

GEDCOM / Reports

---

# Major Components

## MCP Layer

Provides archive abstraction.

Responsibilities:

- search records
- retrieve metadata
- normalize outputs

---

## OCR Layer

Transforms scans into structured text.

Responsibilities:

- handwritten recognition
- transcription
- language detection

---

## Evidence Layer

Stores and evaluates evidence.

Responsibilities:

- confidence scoring
- source ranking
- conflict detection

---

## Neo4j Layer

Stores evidence graph.

Responsibilities:

- genealogy entities
- lineage relationships
- provenance

---

## GraphRAG Layer

Performs retrieval and reasoning.

Responsibilities:

- evidence retrieval
- graph traversal
- citation generation

---

## Research Layer

Coordinates investigations.

Responsibilities:

- planning
- task generation
- evidence collection
- report generation

---

# Supported Record Types

Birth

Baptism

Marriage

Death

Burial

Immigration

Naturalization

Military

Land Ownership

Notarial

Census

Newspaper

Passenger Manifest

Parish Register

Civil Registry

---

# Supported Languages

Spanish

French

Polish

German

English

Latin

Italian

Portuguese

---

# Success Criteria

Given:

Person Name

Approximate Birth Year

Country

The platform should:

1. Search repositories

2. Retrieve evidence

3. Extract entities

4. Resolve identities

5. Build timeline

6. Build family graph

7. Generate proof argument

8. Export GEDCOM

9. Generate report

10. Provide evidence chain for every conclusion

---

# Repository Deliverables

The complete repository must contain:

backend/

api/

graph/

graphrag/

mcp/

ocr/

evidence/

fan-club/

migration/

reports/

gedcom/

docker/

tests/

docs/

.github/

All modules must compile independently.

All services must run via Docker Compose.

The entire platform must be executable locally.

# Repository Layout and Runtime Architecture

Version: 3.0

Status: Required

---

# Purpose

This section defines:

- Repository structure
- Service boundaries
- Runtime architecture
- Container architecture
- Build process
- Development standards
- CI/CD standards
- Dependency management
- Configuration standards

A coding agent must strictly follow the structure defined here.

---

# Repository Structure

```text
hermes-genealogy-pro/

├── SPEC.md
│
├── README.md
├── CHANGELOG.md
├── LICENSE
│
├── backend/
│
├── api/
│
├── graph/
│
├── graphrag/
│
├── mcp/
│
├── ocr/
│
├── evidence/
│
├── archives/
│
├── research/
│
├── migration/
│
├── fan-club/
│
├── gedcom/
│
├── reports/
│
├── workers/
│
├── tests/
│
├── docker/
│
├── docs/
│
└── .github/
```

---

# Architectural Style

The platform shall use:

```text
Modular Monolith

with Service Boundaries
```

Initial deployment:

```text
Single docker compose deployment
```

Future deployment:

```text
Kubernetes-compatible
```

Every module must expose:

```text
API

Domain

Persistence

Tests
```

---

# Top-Level Components

The platform consists of:

```text
Frontend

↓

Research API

↓

Orchestration Layer

↓

MCP Layer

↓

Evidence Layer

↓

Graph Layer

↓

Storage Layer
```

---

# Backend Service

Directory:

```text
backend/
```

Technology:

```yaml
language:
  python

version:
  3.12

framework:
  fastapi
```

Responsibilities:

```text
REST API

Authentication

Job Creation

Research Workflow

Graph Access

GEDCOM Export

Report Generation
```

---

# API Module

Directory:

```text
api/
```

Responsibilities:

```text
Request Validation

Response Validation

OpenAPI

JSON Schemas
```

Structure:

```text
api/

├── openapi.yaml

├── paths/

├── schemas/

├── examples/

└── responses/
```

---

# Neo4j Module

Directory:

```text
graph/
```

Responsibilities:

```text
Genealogy Graph

Evidence Graph

Provenance Graph

Migration Graph

FAN Graph
```

Structure:

```text
graph/

├── migrations/

├── schema/

├── queries/

├── indexes/

└── procedures/
```

---

# GraphRAG Module

Directory:

```text
graphrag/
```

Purpose:

Evidence-based retrieval.

Responsibilities:

```text
Graph Search

Vector Search

Hybrid Search

Context Construction

Citation Generation
```

Structure:

```text
graphrag/

├── ingestion/

├── retrieval/

├── ranking/

├── prompts/

└── synthesis/
```

---

# MCP Layer

Directory:

```text
mcp/
```

Purpose:

Archive abstraction layer.

Responsibilities:

```text
Search Repositories

Retrieve Records

Normalize Outputs

Emit Evidence Objects
```

Connectors:

```text
FamilySearch

PARES

AGN

CEMLA

Geneteka

Szukaj

Geneanet
```

Structure:

```text
mcp/

├── common/

├── familysearch/

├── pares/

├── agn/

├── cemla/

├── geneteka/

├── szukaj/

├── geneanet/

└── router/
```

---

# OCR Layer

Directory:

```text
ocr/
```

Responsibilities:

```text
Image Processing

OCR

Transcription

Entity Extraction
```

Supported:

```text
Kraken

Tesseract
```

Future:

```text
Qwen-VL

Gemma Vision

Llama Vision
```

Structure:

```text
ocr/

├── preprocessing/

├── kraken/

├── tesseract/

├── extraction/

└── confidence/
```

---

# Evidence Layer

Directory:

```text
evidence/
```

Responsibilities:

```text
Confidence Scoring

QUAY Scoring

Conflict Detection

Claim Generation

Claim Validation
```

Structure:

```text
evidence/

├── scoring/

├── validation/

├── provenance/

├── conflict-resolution/

└── rules/
```

---

# GEDCOM Module

Directory:

```text
gedcom/
```

Responsibilities:

```text
Import

Export

Repair

Merge

Validate

Deduplicate
```

Structure:

```text
gedcom/

├── import/

├── export/

├── repair/

├── merge/

└── validation/
```

---

# FAN Analysis Module

Directory:

```text
fan-club/
```

Responsibilities:

```text
Witness Analysis

Godparent Analysis

Neighbour Analysis

Travel Group Analysis

Cluster Analysis
```

Structure:

```text
fan-club/

├── witness/

├── neighbours/

├── godparents/

├── clusters/

└── reports/
```

---

# Migration Analysis Module

Directory:

```text
migration/
```

Responsibilities:

```text
Route Detection

Immigration Analysis

Passenger Manifests

Settlement Analysis
```

Supported:

```text
Spain → Argentina

Poland → Argentina

France → Argentina
```

---

# Report Module

Directory:

```text
reports/
```

Reports:

```text
Evidence Report

Timeline Report

Migration Report

Proof Argument

Research Report
```

Formats:

```text
Markdown

PDF

HTML
```

---

# Worker System

Directory:

```text
workers/
```

Responsibilities:

```text
Long Running Tasks

OCR Processing

Archive Crawling

Graph Ingestion

Embeddings
```

Queue:

```yaml
redis:
  required
```

---

# Runtime Containers

Required containers:

```yaml
backend

neo4j

qdrant

redis

worker

graphrag

frontend
```

---

# Docker Compose

Location:

```text
docker/docker-compose.yml
```

Services:

```yaml
neo4j:

qdrant:

redis:

backend:

worker:

frontend:
```

Required:

```yaml
restart: unless-stopped
```

---

# Neo4j Configuration

Version:

```yaml
neo4j:5
```

Plugins:

```yaml
apoc

graph-data-science
```

Persistent Volume:

```yaml
required: true
```

---

# Qdrant Configuration

Purpose:

```text
Embeddings

GraphRAG

Semantic Search
```

Vector Dimensions:

```yaml
default:
  1536
```

Configurable.

---

# Configuration Management

Directory:

```text
config/
```

Files:

```text
development.yaml

test.yaml

production.yaml
```

No secrets committed.

---

# Secrets Management

Allowed:

```text
Environment Variables

Docker Secrets

Vault
```

Forbidden:

```text
Hardcoded Passwords

Secrets In Git
```

---

# API Conventions

All APIs must:

```text
Versioned

JSON

REST-first
```

Base URL:

```text
/api/v1
```

Example:

```text
/api/v1/persons/search

/api/v1/archives/search

/api/v1/graphrag/query
```

---

# Logging Standards

Format:

```json
{
  "timestamp": "",
  "service": "",
  "request_id": "",
  "level": "",
  "message": ""
}
```

Required:

```text
Structured Logging
```

---

# Error Handling

Every error must return:

```json
{
  "error": {
    "code": "",
    "message": "",
    "details": []
  }
}
```

No stack traces returned.

---

# Testing Standards

Directory:

```text
tests/
```

Subdirectories:

```text
unit/

integration/

e2e/
```

Coverage:

```yaml
api: 90%

graph: 90%

evidence: 90%

mcp: 85%

ocr: 80%
```

---

# CI/CD

Location:

```text
.github/workflows/
```

Pipelines:

```text
lint

test

security-scan

docker-build

release
```

---

# Linting

Required:

```yaml
ruff

black

mypy

pytest
```

---

# Documentation Requirements

Every module must include:

```text
README.md

ARCHITECTURE.md

API.md

TESTS.md
```

---

# Architecture Decision Records

Directory:

```text
docs/adrs/
```

Required ADRs:

```text
ADR-001 FastAPI

ADR-002 Neo4j

ADR-003 GraphRAG

ADR-004 MCP

ADR-005 Qdrant

ADR-006 Docker

ADR-007 Evidence Model
```

---

# Performance Targets

Person Search:

```yaml
target:
  under 2 seconds
```

Graph Search:

```yaml
target:
  under 1 second
```

Archive Query:

```yaml
target:
  under 5 seconds
```

GraphRAG Query:

```yaml
target:
  under 10 seconds
```

---

# Deliverables

A completed implementation shall contain:

- Source Code
- OpenAPI
- Docker Stack
- Tests
- Documentation
- MCP Connectors
- Neo4j Migrations
- GraphRAG Pipelines
- OCR Pipelines
- Evidence Engine
- GEDCOM Engine

The system must be runnable locally through a single docker compose command.

# Domain Model and Neo4j Evidence Graph

Version: 3.0

Status: Mandatory

---

# Purpose

This section defines:

- Canonical Domain Model
- Neo4j Graph Schema
- Provenance Model
- Evidence Model
- Claim Model
- FAN Model
- Migration Model
- GraphRAG Entities
- Confidence Scoring
- Hypothesis Handling

This model is authoritative.

All services must conform to it.

The graph is the source of truth.

GEDCOM exports, reports, GraphRAG answers,
timelines, family trees and proof arguments
must derive from this model.

---

# Fundamental Principle

Traditional genealogy software stores:

Person
→ Parent

Person
→ Spouse

Person
→ Child

This platform SHALL NOT use lineage-first storage.

This platform uses:

Source

↓

Evidence

↓

Claim

↓

Person

Conclusions are derived from evidence.

Conclusions are never primary objects.

---

# Canonical Entity Types

Required node labels:

```text
Person

Source

Evidence

Claim

Archive

Event

Place

Migration

NameVariant

Associate

ResearchQuestion

Hypothesis

ResearchTask

ResearchReport

Chunk

Embedding

EvidenceScore
```

---

# Person

Represents a human individual.

```cypher
(:Person {
    id,
    given_name,
    surname,
    normalized_name,
    sex,
    birth_year,
    death_year,
    confidence,
    created_at,
    updated_at
})
```

---

# Person Identifier

Requirements:

```yaml
unique: true

immutable: true

uuid_v7: preferred
```

Example:

```text
PER-bebdf6a6-9775
```

Never use names as identifiers.

---

# Person Confidence

Range:

```yaml
minimum: 0

maximum: 100
```

Meaning:

```yaml
90-100:
  proven

80-89:
  highly_likely

60-79:
  probable

40-59:
  possible

0-39:
  speculative
```

---

# Source

Represents an archival source.

Examples:

```text
Birth Certificate

Marriage Record

Baptism

Passenger Manifest

Census

Military Record
```

Definition:

```cypher
(:Source {
    id,
    repository,
    source_type,
    title,
    citation,
    image_url,
    language,
    quay,
    confidence,
    retrieval_timestamp
})
```

---

# Repository Enumeration

Allowed repositories:

```yaml
familysearch

pares

agn

cemla

geneteka

szukaj

geneanet

manual
```

Future repositories must be added through migrations.

---

# Source Quality

GEDCOM QUAY mapping:

```yaml
0:
  unreliable

1:
  weak

2:
  secondary

3:
  primary
```

Examples:

```yaml
birth_certificate:
  quay: 3

parish_register:
  quay: 3

census:
  quay: 2

immigration_manifest:
  quay: 2

geneanet_tree:
  quay: 2

oral_history:
  quay: 1
```

---

# Evidence

Evidence is extracted from a source.

Definition:

```cypher
(:Evidence {
    id,
    evidence_type,
    extracted_text,
    confidence,
    created_at
})
```

---

# Evidence Types

Allowed:

```yaml
birth_date

birth_place

death_date

death_place

occupation

religion

residence

immigration

military_service

parent_relationship

marriage_relationship

burial

witness

godparent

travel_associate
```

---

# Claim

A genealogical assertion.

Examples:

```text
Jose is father of Antonio

Antonio was born in Lugo

Maria married Juan
```

Definition:

```cypher
(:Claim {
    id,
    claim_type,
    value,
    confidence,
    status
})
```

Status:

```yaml
PROVEN

LIKELY

HYPOTHESIS

REJECTED
```

---

# Claim Types

Supported:

```yaml
parent_child

marriage

birth

death

occupation

residence

migration

identity_match

name_variant
```

---

# Archive

Represents an archive source system.

```cypher
(:Archive {
    id,
    repository,
    country,
    url
})
```

Examples:

```text
FamilySearch

PARES

AGN

CEMLA

Geneteka

Szukaj
```

---

# Place

Represents a normalized location.

```cypher
(:Place {
    id,
    name,
    country,
    region,
    latitude,
    longitude
})
```

---

# Event

Represents a dated occurrence.

```cypher
(:Event {
    id,
    type,
    date,
    confidence
})
```

---

# Event Types

Supported:

```yaml
Birth

Baptism

Marriage

Death

Burial

Immigration

Naturalization

Military

Census

PropertyPurchase

Will

Probate
```

---

# Associate

FAN model participant.

Definition:

```cypher
(:Associate {
    id,
    name,
    role
})
```

Roles:

```yaml
Witness

Godparent

Neighbour

TravelCompanion

BusinessPartner

MilitaryAssociate
```

---

# Migration

Represents a migration path.

```cypher
(:Migration {
    id,
    confidence,
    source_count
})
```

---

# NameVariant

```cypher
(:NameVariant {
    id,
    variant,
    language
})
```

Examples:

```yaml
Jimenez:
  Ximenez

Kowalski:
  Kowalsky

Muñoz:
  Munoz

Lefevre:
  Lefèvre
```

---

# Graph Relationships

## Provenance Chain

Mandatory.

```cypher
(Source)
    -[:CONTAINS]->
(Evidence)

(Evidence)
    -[:SUPPORTS]->
(Claim)

(Claim)
    -[:ABOUT]->
(Person)
```

Every claim MUST trace back to evidence.

Every evidence MUST trace back to a source.

---

# Archive Relationships

```cypher
(Source)
    -[:FROM_ARCHIVE]->
(Archive)
```

---

# Event Relationships

```cypher
(Person)
    -[:PARTICIPATED_IN]->
(Event)

(Event)
    -[:LOCATED_IN]->
(Place)

(Source)
    -[:SUPPORTS]->
(Event)
```

---

# Parent Child Claims

The graph SHALL NOT directly store:

```cypher
(Person)-[:CHILD_OF]->(Person)
```

Instead:

```cypher
(:Claim {
  claim_type:'parent_child'
})
```

Relationships:

```cypher
(claim)
    -[:CHILD]->
(child)

(claim)
    -[:PARENT]->
(parent)
```

Rationale:

Supports conflicting evidence.

Supports multiple hypotheses.

Preserves provenance.

---

# Marriage Claims

```cypher
(claim)
    -[:SPOUSE_A]->
(person_a)

(claim)
    -[:SPOUSE_B]->
(person_b)
```

---

# FAN Relationships

```cypher
(Person)
    -[:WITNESSED_BY]->
(Associate)

(Person)
    -[:GODPARENTED_BY]->
(Associate)

(Person)
    -[:TRAVELLED_WITH]->
(Associate)

(Person)
    -[:NEIGHBOUR_OF]->
(Associate)
```

---

# Migration Relationships

```cypher
(Person)
    -[:MIGRATED_VIA]->
(Migration)

(Migration)
    -[:ORIGIN]->
(Place)

(Migration)
    -[:TRANSIT]->
(Place)

(Migration)
    -[:DESTINATION]->
(Place)
```

---

# Name Variant Relationships

```cypher
(Person)
    -[:ALSO_KNOWN_AS]->
(NameVariant)
```

---

# GraphRAG Model

GraphRAG requires:

```cypher
(:Chunk)

(:Embedding)
```

---

# Chunk Definition

```cypher
(:Chunk {
    id,
    text,
    source_id,
    embedding_id
})
```

---

# Chunk Relationships

```cypher
(Source)
    -[:HAS_CHUNK]->
(Chunk)

(Chunk)
    -[:MENTIONS]->
(Person)

(Chunk)
    -[:MENTIONS]->
(Event)

(Chunk)
    -[:MENTIONS]->
(Place)
```

---

# Evidence Score

Definition:

```cypher
(:EvidenceScore {
    id,

    source_quality,

    source_count,

    independence,

    consistency,

    event_proximity,

    final_score
})
```

---

# Scoring Formula

Default weights:

```yaml
source_quality:
  30

independence:
  25

source_count:
  20

consistency:
  15

event_proximity:
  10
```

Total:

```yaml
100
```

---

# Hypothesis Model

Hypotheses must never be deleted.

```cypher
(:Hypothesis {
    id,
    statement,
    confidence,
    status
})
```

Status:

```yaml
active

resolved

rejected
```

---

# Identity Resolution

The platform may suggest a merge.

It may never automatically merge.

Required confidence:

```yaml
90
```

Merge candidate scoring:

```yaml
same_name:
  30

same_birth_year:
  20

same_location:
  20

same_parents:
  40

same_spouse:
  20
```

---

# Research Entities

## Research Question

```cypher
(:ResearchQuestion {
  id,
  question,
  created_at
})
```

---

## Research Task

```cypher
(:ResearchTask {
  id,
  description,
  priority,
  status
})
```

---

## Research Report

```cypher
(:ResearchReport {
  id,
  title,
  generated_at
})
```

---

# Graph Integrity Rules

The system shall reject:

- orphan evidence
- orphan claims
- claims without evidence
- evidence without source

The system shall allow:

- conflicting evidence
- multiple hypotheses
- duplicate candidates

The system shall never:

- delete provenance
- overwrite source records
- fabricate claims

---

# Graph Success Criteria

For every genealogical conclusion:

The platform must be able to return:

1. Claim

2. Evidence

3. Source

4. Repository

5. Citation

6. Confidence Score

7. Contradictory Evidence

8. Reasoning Path

If any of those cannot be retrieved,
the conclusion shall not be considered PROVEN.

# MCP Archive Layer Specification

Version: 3.0

Status: Mandatory

---

# Purpose

The MCP Layer provides a unified abstraction over genealogy
repositories, archives, and record collections.

It ensures:

- Common querying
- Common response formats
- Provenance preservation
- Evidence normalization
- Archive-independent workflows

The rest of the platform MUST NEVER directly query archives.

All archive interactions SHALL pass through MCP.

---

# Architectural Overview

```text
Research Engine

↓

MCP Router

↓

Archive Connectors

↓

Normalizer

↓

Evidence Generator

↓

Neo4j
```

---

# Design Goals

Provide:

1. Unified Search

2. Repository Independence

3. Evidence Consistency

4. Provenance Preservation

5. Traceability

6. Extensibility

Future repositories must be added
without modifying downstream systems.

---

# Connector Types

The system supports:

## Record Connectors

Provide historical records.

Examples:

```text
FamilySearch

PARES

AGN

CEMLA

Geneteka

Szukaj
```

---

## Tree Connectors

Provide genealogical assertions.

Examples:

```text
Geneanet

Future:
Ancestry
Geni
```

Tree connectors are treated differently.

They emit hypotheses, not conclusions.

---

# MCP Router

Directory:

```text
mcp/router/
```

Responsibilities:

```text
Connector selection

Parallel execution

Aggregation

Deduplication

Normalization

Routing
```

---

# Routing Rules

Spain:

```yaml
primary:

  - pares

secondary:

  - familysearch

tree:

  - geneanet
```

---

Argentina:

```yaml
primary:

  - agn

  - cemla

secondary:

  - familysearch

tree:

  - geneanet
```

---

Poland:

```yaml
primary:

  - szukaj

  - geneteka

secondary:

  - familysearch

tree:

  - geneanet
```

---

France:

```yaml
primary:

  - familysearch

secondary:

  - geneanet
```

---

Belgium:

```yaml
primary:

  - familysearch

secondary:

  - geneanet
```

---

# Common Request Schema

Every connector MUST support:

```json
{
  "surname": "Perez",
  "given_name": "Antonio",
  "birth_year": 1888,
  "country": "Spain",
  "location": "Lugo"
}
```

---

# Person Search Interface

Tool:

```text
search_person
```

Purpose:

Locate records mentioning a person.

Input:

```json
{
  "surname": "",
  "given_name": "",
  "birth_year": 0,
  "country": "",
  "location": ""
}
```

Output:

```json
{
  "persons": [],
  "sources": [],
  "evidence": [],
  "confidence": 0.0
}
```

---

# Record Search Interface

Tool:

```text
search_record
```

Input:

```json
{
  "record_type": "Birth",
  "surname": "",
  "location": "",
  "year_from": 1800,
  "year_to": 1820
}
```

Output:

```json
{
  "records": [],
  "total_matches": 0
}
```

---

# Source Retrieval Interface

Tool:

```text
get_source
```

Input:

```json
{
  "source_id": ""
}
```

Output:

```json
{
  "source": {},
  "image_url": "",
  "citation": ""
}
```

---

# Archive Metadata Interface

Tool:

```text
get_archive_metadata
```

Output:

```json
{
  "repository": "",
  "collection": "",
  "series": "",
  "call_number": ""
}
```

---

# Common Evidence Object

Every connector MUST emit:

```json
{
  "record_id": "",

  "repository": "",

  "source_type": "",

  "citation": "",

  "image_url": "",

  "quay": 0,

  "confidence": 0,

  "language": "",

  "entities": []
}
```

---

# Required Provenance

Mandatory fields:

```json
{
  "connector": "",

  "repository": "",

  "collection": "",

  "record_identifier": "",

  "retrieved_at": "",

  "source_url": ""
}
```

No evidence may enter Neo4j without provenance.

---

# Connector: FamilySearch

Directory:

```text
mcp/familysearch/
```

Classification:

```yaml
type:
  record_repository
```

Supported Records:

```yaml
birth

marriage

death

census

military

immigration

naturalization
```

Tool Set:

```yaml
search_person

search_records

search_family

get_source
```

Evidence Quality:

```yaml
records:
  quay: 3
```

FamilySearch trees SHALL NOT be ingested
through this connector.

---

# Connector: PARES

Directory:

```text
mcp/pares/
```

Repository:

```text
Portal de Archivos Españoles
```

Collections:

```yaml
Archivo General de Indias

Archivo Histórico Nacional

Archivo General de Simancas

Military Archives

Colonial Archives

Notarial Archives
```

Tool Set:

```yaml
search_people

search_military

search_notarial

search_immigration

get_metadata
```

Output Example:

```json
{
  "archive": "",
  "collection": "",
  "series": "",
  "call_number": ""
}
```

---

# Connector: AGN

Directory:

```text
mcp/agn/
```

Collections:

```yaml
immigration

census

military

naturalization

administrative
```

Tool Set:

```yaml
search_person

search_collection

get_source

get_image
```

---

# Connector: CEMLA

Directory:

```text
mcp/cemla/
```

Collections:

```yaml
passenger_manifests

ship_arrivals

family_groups
```

Tool Set:

```yaml
search_passenger

search_ship

search_family
```

Output:

```json
{
  "ship": "",
  "arrival_date": "",
  "arrival_port": "",
  "origin": "",
  "destination": ""
}
```

---

# Connector: Geneteka

Directory:

```text
mcp/geneteka/
```

Collections:

```yaml
parish_indexes

civil_indexes
```

Primary Usage:

```yaml
Polish genealogy
```

Tool Set:

```yaml
search_person

search_parish

search_index
```

---

# Connector: Szukaj

Directory:

```text
mcp/szukaj/
```

Collections:

```yaml
civil_records

military

land

parish

municipal
```

Tool Set:

```yaml
search_record

search_collection

get_scan
```

---

# Connector: Geneanet

Directory:

```text
mcp/geneanet/
```

Classification:

```yaml
tree_repository
```

Special Rules:

```yaml
all_results:
  hypothesis

requires_verification:
  true

default_quay:
  2
```

Generated Evidence:

```yaml
status:
  hypothesis
```

Until confirmed by:

```yaml
civil_record

parish_record

archive_record
```

---

# Evidence Promotion Workflow

```text
Geneanet Match

↓

Hypothesis

↓

Archive Verification

↓

Evidence

↓

Claim

↓

Adjudication

↓

Proven
```

---

# Name Variant Support

All connectors must support:

```yaml
name_variants:
  enabled
```

Examples:

```yaml
Jimenez:
  Ximenez

Muñoz:
  Munoz

Kowalski:
  Kowalsky

Lefevre:
  Lefèvre
```

---

# Connector Response Normalization

Every connector result must be transformed into:

```json
{
  "source": {},
  "evidence": [],
  "persons": [],
  "events": [],
  "places": []
}
```

Internal format only.

---

# Caching

Cache Type:

```yaml
redis
```

Cache Levels:

```yaml
record

metadata

person_search
```

Default TTL:

```yaml
24h
```

---

# Rate Limiting

Default:

```yaml
30 requests/minute
```

Per connector.

Configurable.

---

# Deduplication

Records retrieved from multiple archives
must be deduplicated.

Matching fields:

```yaml
record_id

citation

repository

source_url
```

Deduplication never deletes records.

Duplicates become references.

---

# Error Handling

Every connector must return:

```json
{
  "repository": "",

  "success": false,

  "error_code": "",

  "error_message": ""
}
```

---

# Audit Logging

Required fields:

```json
{
  "timestamp": "",

  "connector": "",

  "tool": "",

  "parameters": {},

  "results_count": 0
}
```

---

# Connector Health Checks

Endpoint:

```text
/health
```

Response:

```json
{
  "status": "healthy"
}
```

Required for every MCP service.

---

# Compliance Rules

Connectors SHALL:

- Preserve provenance
- Preserve archive references
- Preserve source identifiers
- Preserve image URLs
- Preserve citations

Connectors SHALL NOT:

- Fabricate data
- Modify archival records
- Remove provenance
- Invent citations

---

# Success Criteria

Given a search request:

1. Router selects repositories.

2. Connectors execute.

3. Results normalize.

4. Provenance preserved.

5. Evidence objects created.

6. Neo4j ingestion succeeds.

7. GraphRAG may reason over results.

Every returned fact must be traceable
to a source document and repository.

# Evidence Engine Specification

Version: 3.0

Status: Mandatory

---

# Purpose

The Evidence Engine is the most important component of the platform.

Archives retrieve records.

OCR extracts data.

Neo4j stores data.

GraphRAG reasons over data.

The Evidence Engine determines whether a genealogical conclusion is valid.

All lineage assertions shall pass through the Evidence Engine before becoming accepted claims.

---

# Core Design Principle

The system shall always distinguish between:

Evidence

Claims

Hypotheses

Conclusions

These concepts are not interchangeable.

---

# Definitions

## Source

Original or derivative document.

Examples:

- Birth Certificate
- Passenger Manifest
- Census
- Baptism Register

---

## Evidence

Information extracted from a source.

Example:

```text
Source:
Birth record.

Evidence:
Antonio Perez was born 12 March 1884.
```

---

## Claim

Statement made from evidence.

Example:

```text
Antonio Perez was born in Lugo.
```

---

## Hypothesis

Possible conclusion that lacks sufficient proof.

Example:

```text
Antonio Perez may be the son of Jose Perez.
```

---

## Conclusion

A claim accepted after adjudication.

Example:

```text
Antonio Perez is the son of Jose Perez.
```

---

# Evidence Hierarchy

Sources are assigned quality tiers.

---

## Tier 1 - Primary Evidence

Highest quality.

Examples:

```yaml
birth_certificate

marriage_certificate

death_certificate

parish_baptism

parish_marriage

parish_burial

naturalization_record
```

Default Score:

```yaml
100
```

Default QUAY:

```yaml
3
```

---

## Tier 2 - Secondary Evidence

Examples:

```yaml
census

military_record

immigration_manifest

land_record

tax_record
```

Default Score:

```yaml
80
```

Default QUAY:

```yaml
2
```

---

## Tier 3 - Contemporary Narrative Evidence

Examples:

```yaml
obituary

newspaper

directory_listing
```

Default Score:

```yaml
60
```

---

## Tier 4 - User Generated Genealogy

Examples:

```yaml
geneanet_tree

familysearch_tree

gedcom_import

public_genealogy_tree
```

Default Score:

```yaml
25
```

Tree information is never treated as proof.

---

## Tier 5 - Oral History

Examples:

```yaml
interview

family_story

personal_notes
```

Default Score:

```yaml
10
```

---

# Evidence Weighting Model

The final score is calculated with:

```yaml
source_quality:
  weight: 30

source_independence:
  weight: 25

corroboration_count:
  weight: 20

consistency:
  weight: 15

event_proximity:
  weight: 10
```

Total:

```yaml
100
```

---

# Source Quality Calculation

Example:

```yaml
birth_certificate:
  100

parish_register:
  95

census:
  80

immigration_manifest:
  75

newspaper:
  60

genealogy_tree:
  25
```

---

# Source Independence

Independent sources receive higher value.

Example:

```text
Two census records

NOT independent.
```

Example:

```text
Birth certificate

+

Marriage record

Independent.
```

Scoring:

```yaml
same_repository:
  5

different_repository:
  20

different_record_type:
  30
```

---

# Corroboration Score

Examples:

```yaml
1_source:
  20

2_sources:
  60

3_sources:
  85

4_sources:
  100
```

---

# Event Proximity Score

Closer records receive higher scores.

Example:

Birth event.

Birth certificate created same day:

```yaml
100
```

Marriage record referencing birth decades later:

```yaml
60
```

Obituary:

```yaml
40
```

---

# Confidence Categories

Final classification:

```yaml
95-100:
  Proven

85-94:
  HighlyLikely

70-84:
  Probable

50-69:
  Possible

0-49:
  Speculative
```

---

# Claim Validation Rules

All claims must pass validation.

---

## Parent Child Claim

Required:

```yaml
minimum:

  1 primary source

and

  1 corroborating source
```

Alternative:

```yaml
2 independent primary sources
```

Examples:

Valid:

```text
Birth certificate

+

Marriage certificate
```

Invalid:

```text
Geneanet tree only
```

Invalid:

```text
FamilySearch tree only
```

---

## Marriage Claim

Required:

```yaml
marriage_record

or

parish_marriage
```

Minimum confidence:

```yaml
90
```

---

## Death Claim

Required:

```yaml
death_record

or

burial_record

plus

corroboration
```

---

# Identity Resolution Rules

Two people are never merged automatically.

---

## Similarity Scoring

```yaml
same_name:
  30

same_birth_year:
  20

same_birth_place:
  20

same_parents:
  40

same_spouse:
  20

same_residence:
  15
```

---

## Merge Threshold

```yaml
>= 90:
  merge_candidate

>= 70:
  manual_review

< 70:
  reject
```

---

# Trust But Verify Rule

Genealogy websites produce hypotheses.

Never conclusions.

Workflow:

```text
Geneanet Match

↓
Hypothesis

↓
Archive Validation

↓
Evidence

↓
Claim
```

Until archive validation succeeds:

```yaml
status:
  HYPOTHESIS
```

---

# Contradiction Engine

The system must detect conflicting evidence.

---

## Supported Conflicts

```yaml
birth_date

birth_place

death_date

death_place

parent_identity

spouse_identity

occupation

migration_path
```

---

# Conflict Storage

Conflicting evidence SHALL NOT be deleted.

Example:

```text
Birth:
1884

Birth:
1886
```

Both records remain.

The system stores:

```yaml
supporting_sources

confidence

reasoning
```

---

# Contradiction Resolution Workflow

```text
Locate conflicting claims

↓

Collect supporting evidence

↓

Rank evidence

↓

Generate recommendation

↓

Preserve alternatives
```

---

# Hypothesis Engine

Hypotheses represent unresolved conclusions.

Definition:

```yaml
status:

  active

  resolved

  rejected
```

---

# Hypothesis Promotion

Conditions:

```yaml
source_count >= 2

and

confidence >= 85

and

no_major_conflicts
```

Result:

```yaml
PROVEN
```

---

# Name Variant Evidence

Variant names support identities.

Examples:

```text
Jimenez

Ximenez

Gimenez
```

---

```text
Kowalski

Kowalsky
```

---

Variant names:

```yaml
support:
  yes

prove:
  no
```

A name variant cannot prove identity.

---

# FAN Evidence

A FAN relationship increases confidence.

Examples:

```text
Same witness

Same godparent

Same neighbour

Same travel companion
```

Additional confidence:

```yaml
witness_match:
  5

godparent_match:
  10

travel_group_match:
  15

repeated_associate_match:
  20
```

---

# Migration Evidence

Migration routes support identity.

Example:

```text
Lugo

↓

Vigo

↓

Buenos Aires

↓

Santa Fe
```

Every linked event increases confidence.

Migration evidence cannot independently prove parentage.

---

# OCR Confidence Rules

OCR confidence:

```yaml
95-100:
  trusted

80-94:
  review_recommended

70-79:
  manual_review

below_70:
  uncertain
```

---

# Uncertainty Preservation

The system must preserve uncertainty.

Allowed:

```text
[?]

[unclear]

[missing]
```

Forbidden:

```text
guessing
```

Never invent missing text.

---

# Proof Standard (GPS Inspired)

A conclusion must satisfy:

1. Reasonably exhaustive search

2. Complete source citations

3. Analysis of evidence

4. Resolution of conflicting evidence

5. Written conclusion

---

# Acceptance Criteria

A claim is PROVEN only if:

```yaml
confidence >= 95

and

sources >= 2

and

independent_sources >= 2

and

provenance_complete

and

no_unresolved_major_conflicts
```

---

# Evidence Engine Outputs

Every adjudication generates:

```json
{
  "claim_id": "",
  "status": "PROVEN",
  "confidence": 97,
  "supporting_evidence": [],
  "conflicting_evidence": [],
  "reasoning": ""
}
```

---

# Required Explainability

For any conclusion the platform must return:

1. Claim

2. Supporting Sources

3. Supporting Evidence

4. Contradictions

5. Confidence Calculation

6. Reasoning Chain

7. Provenance Chain

If any element is unavailable:

```yaml
status:
  NOT_PROVEN
```

---

# Success Criteria

For any genealogical statement produced by the system:

The platform must explain:

- Why it believes it
- Which evidence supports it
- Which evidence contradicts it
- Which archives provided it
- How confidence was calculated

No conclusion may exist without an explainable evidence trail.

# GraphRAG Specification

Version: 3.0

Status: Mandatory

---

# Purpose

The GraphRAG layer is responsible for transforming:

- archive records
- evidence
- claims
- people
- events
- locations

into explainable genealogical reasoning.

The platform SHALL NOT use traditional vector-only RAG.

The platform SHALL implement:

Graph Retrieval

+

Vector Retrieval

+

Evidence Reasoning

+

Citation Generation

---

# Goals

The GraphRAG layer shall:

1. Retrieve relevant evidence

2. Traverse genealogical relationships

3. Discover hidden associations

4. Generate evidence-based

# GraphRAG Specification

Version: 3.0

Status: Mandatory

---

# Purpose

GraphRAG is the reasoning layer of Hermes Genealogy Pro.

Its purpose is to answer genealogical questions using:

- Neo4j graph traversal
- Vector search
- Evidence retrieval
- Provenance tracking
- Relationship analysis

GraphRAG SHALL reason over evidence.

GraphRAG SHALL NOT reason solely over LLM memory.

Every answer must be evidence-backed.

---

# Primary Goals

GraphRAG shall:

1. Retrieve relevant evidence.

2. Retrieve related entities.

3. Assemble reasoning context.

4. Generate answers.

5. Produce citations.

6. Explain reasoning.

7. Surface contradictions.

8. Preserve provenance.

---

# Architecture Overview

```text
User Query

↓

Intent Analysis

↓

Graph Search

↓

Vector Search

↓

Evidence Collection

↓

Context Builder

↓

Reasoning Engine

↓

Citation Generator

↓

Answer
```

---

# Core Components

GraphRAG consists of:

```text
Query Processor

Graph Retriever

Vector Retriever

Evidence Ranker

Context Builder

Reasoning Engine

Citation Engine

Explainability Engine
```

---

# Query Processor

Purpose:

Interpret user questions.

Example:

```text
Who were the parents of Antonio Perez?
```

Converted into:

```yaml
intent:
  parent_discovery

person:
  Antonio Perez
```

---

# Query Types

Supported:

```yaml
person_search

relationship_analysis

timeline_reconstruction

migration_analysis

fan_analysis

evidence_lookup

proof_argument

source_lookup

conflict_analysis
```

---

# Graph Retrieval Layer

Uses Neo4j.

Purpose:

Retrieve connected entities.

Traversal Types:

```yaml
1_hop

2_hop

3_hop

custom
```

---

# Example Traversal

Question:

```text
Who were Antonio Perez's parents?
```

Traversal:

```cypher
Person

↓

Claim

↓

Evidence

↓

Source
```

---

# Relationship Traversal

Supported:

```yaml
PARENT

CHILD

SPOUSE

PARTICIPATED_IN

LOCATED_IN

WITNESSED_BY

TRAVELLED_WITH

GODPARENTED_BY
```

---

# Vector Retrieval Layer

Purpose:

Retrieve semantically relevant records.

Storage:

```yaml
Qdrant
```

---

# Indexed Objects

```yaml
Source

Evidence

Chunk

ResearchReport

ProofArgument
```

---

# Embedding Strategy

Every chunk receives:

```yaml
embedding_id

source_id

language

repository
```

---

# Embedding Models

Default:

```yaml
multilingual:
  bge-m3
```

Alternatives:

```yaml
nomic-embed

e5-large

gte-large
```

---

# Chunking Rules

Chunk Size:

```yaml
target:
  500 words
```

Maximum:

```yaml
1000 words
```

Overlap:

```yaml
100 words
```

---

# Chunk Metadata

Required:

```json
{
  "chunk_id": "",
  "source_id": "",
  "repository": "",
  "language": "",
  "record_type": ""
}
```

---

# Named Entity Extraction

Extract:

```yaml
Person

Place

Event

Date

Archive

Occupation

Witness

Godparent
```

---

# Chunk Graph Links

```cypher
(Source)-[:HAS_CHUNK]->(Chunk)

(Chunk)-[:MENTIONS]->(Person)

(Chunk)-[:MENTIONS]->(Place)

(Chunk)-[:MENTIONS]->(Event)
```

---

# Hybrid Retrieval

GraphRAG SHALL use:

```text
Graph Retrieval

+

Vector Retrieval
```

Graph retrieval alone is insufficient.

Vector retrieval alone is insufficient.

---

# Retrieval Workflow

Step 1

Graph Retrieval

```text
Find connected people.
```

Step 2

Vector Retrieval

```text
Find relevant text.
```

Step 3

Merge Results

```text
Build evidence package.
```

---

# Evidence Package

Internal structure:

```json
{
  "persons": [],
  "events": [],
  "places": [],
  "claims": [],
  "evidence": [],
  "sources": []
}
```

---

# Context Builder

Purpose:

Create LLM context.

Must include:

```yaml
supporting_evidence

contradictory_evidence

confidence_scores

citations
```

---

# Context Window Priority

Highest priority:

```yaml
primary_sources
```

Then:

```yaml
secondary_sources
```

Then:

```yaml
hypotheses
```

---

# Reasoning Engine

Purpose:

Generate conclusions.

Rules:

```yaml
evidence_first:
  true

hallucination_tolerance:
  zero
```

---

# Allowed Conclusions

```yaml
parent_child

marriage

identity_match

migration_route

residence

occupation
```

---

# Required Output Structure

Every reasoning result:

```json
{
  "answer": "",
  "confidence": 0,
  "supporting_evidence": [],
  "contradicting_evidence": [],
  "citations": []
}
```

---

# Citation Engine

Purpose:

Create evidence chains.

Every answer must cite:

```yaml
Source

Archive

Repository

Evidence
```

---

# Citation Format

Internal:

```json
{
  "citation_id": "",
  "repository": "",
  "record_id": "",
  "source_type": ""
}
```

---

# Explainability Engine

Purpose:

Explain why a conclusion was reached.

---

# Explainability Requirements

Every answer must support:

```yaml
why

how

based_on_what

what_conflicts_exist
```

---

# Reasoning Chain Output

Example:

```yaml
claim:
  Antonio Perez is son of Jose Perez

supporting_sources:
  3

independent_sources:
  2

contradictions:
  1

confidence:
  94
```

---

# Contradiction Identification

GraphRAG must return:

```yaml
birth_date_conflict

birth_place_conflict

parent_conflict

migration_conflict

identity_conflict
```

When applicable.

---

# Hypothesis Generation

GraphRAG may create:

```yaml
Hypothesis
```

GraphRAG may not create:

```yaml
Conclusion
```

without evidence.

---

# Hypothesis Output

```json
{
  "statement": "",
  "confidence": 0,
  "supporting_evidence": [],
  "missing_evidence": []
}
```

---

# Evidence Path Generation

Every answer must have:

```yaml
Person

↓

Claim

↓

Evidence

↓

Source

↓

Archive
```

Available on demand.

---

# Parent Discovery Workflow

Question:

```text
Who were the parents of Antonio Perez?
```

GraphRAG:

```text
Retrieve Antonio

↓

Find Parent Claims

↓

Retrieve Evidence

↓

Retrieve Sources

↓

Rank Evidence

↓

Generate Answer

↓

Generate Explanation
```

---

# Migration Workflow

Question:

```text
Did Antonio Perez migrate from Spain?
```

GraphRAG:

```text
Locate Migration Events

↓

Locate Passenger Records

↓

Locate Census Records

↓

Build Route

↓

Generate Confidence
```

---

# FAN Workflow

Question:

```text
Who appears repeatedly in Antonio's records?
```

Traversal:

```text
Witnesses

Godparents

Neighbours

Travel Companions
```

---

# Proof Argument Generation

GraphRAG must be able to generate:

```yaml
Research Question

Evidence

Conflict Analysis

Resolution

Conclusion

Confidence
```

---

# Confidence Requirements

Answers classified:

```yaml
95+:
  proven

85-94:
  highly_likely

70-84:
  probable

50-69:
  possible

0-49:
  speculative
```

---

# Performance Targets

Entity Search:

```yaml
< 1 second
```

Graph Query:

```yaml
< 2 seconds
```

Hybrid Retrieval:

```yaml
< 5 seconds
```

Reasoning:

```yaml
< 10 seconds
```

---

# LLM Safety Rules

GraphRAG SHALL NOT:

- Invent people
- Invent dates
- Invent relationships
- Resolve contradictions silently
- Remove provenance

GraphRAG SHALL:

- Surface uncertainty
- Preserve contradictions
- Explain confidence
- Provide source chains

---

# GraphRAG Success Criteria

Given:

```text
Antonio Perez
Born 1888
Spain
```

GraphRAG must:

1. Retrieve evidence.

2. Retrieve related entities.

3. Build context.

4. Generate answer.

5. Generate citations.

6. Explain reasoning.

7. Show contradictions.

8. Produce confidence score.

Every generated claim must be traceable
back to at least one evidence object and one source.

# OCR and Transcription Specification

Version: 3.0

Status: Mandatory

---

# Purpose

This section defines:

- OCR Architecture
- Transcription Workflows
- Paleography Pipelines
- Entity Extraction
- Language Handling
- Confidence Scoring
- Quality Assurance
- Evidence Generation

The OCR layer converts archival documents into structured evidence.

The OCR layer SHALL preserve uncertainty.

The OCR layer SHALL NOT invent text.

---

# Architectural Overview

```text
Image

↓

Preprocessing

↓

Language Detection

↓

OCR Engine Selection

↓

Transcription

↓

Paleography Processing

↓

Entity Extraction

↓

Confidence Scoring

↓

Evidence Creation

↓

Neo4j Ingestion
```

---

# Design Principles

## Accuracy Over Completeness

Prefer:

```text
Unknown
```

instead of:

```text
Incorrect Guess
```

---

## Preserve Original Meaning

The platform shall preserve:

- Original spelling
- Original punctuation
- Original abbreviations

---

## Preserve Uncertainty

Unreadable text must not be guessed.

---

## Traceability

Every extracted field must point to:

- Source image
- OCR result
- Confidence score

---

# Supported Input Formats

Images:

```yaml
jpg

jpeg

png

tiff

webp
```

---

Scanned Documents:

```yaml
pdf
```

---

Archive Images:

```yaml
iiif

archive_scan

microfilm_scan
```

---

# Supported Languages

Primary:

```yaml
Spanish

French

Polish

English

German

Latin

Italian

Portuguese
```

---

Future:

```yaml
Russian

Ukrainian

Romanian

Hungarian
```

---

# OCR Engines

## Kraken

Primary handwritten OCR engine.

Responsibilities:

```yaml
Historical Documents

Parish Registers

Civil Records

Handwritten Text
```

---

## Tesseract

Primary printed OCR engine.

Responsibilities:

```yaml
Printed Material

Indexes

Directories

Newspapers
```

---

# Future Vision Models

Optional:

```yaml
Qwen-VL

Gemma Vision

Llama Vision
```

Used only for:

```yaml
layout_understanding

visual_context

image_description
```

---

# OCR Engine Selection

Decision Matrix:

---

Printed Document

```yaml
engine:
  tesseract
```

---

Clean Handwriting

```yaml
engine:
  kraken
```

---

Historical Handwriting

```yaml
engine:
  kraken
```

---

Unknown

```yaml
engine:
  auto_detect
```

---

# Image Preprocessing

Directory:

```text
ocr/preprocessing/
```

Pipeline:

```text
Load

↓

Deskew

↓

Contrast Enhancement

↓

Noise Reduction

↓

Binarization

↓

Region Detection
```

---

# Region Detection

Identify:

```yaml
Header

Body

Margin Notes

Signatures

Stamp

Seal

Table
```

---

# Layout Analysis

Extract:

```yaml
Columns

Blocks

Tables

Marginal Notes

Annotations
```

---

# Historical Record Categories

Supported:

```yaml
Birth

Baptism

Marriage

Death

Burial

Military

Passenger Manifest

Naturalization

Notarial

Probate

Land Record

Census
```

---

# Paleography Layer

Purpose:

Interpret historical handwriting.

Directory:

```text
ocr/paleography/
```

---

# Spanish Paleography

Supported Years:

```yaml
1500-1950
```

Tasks:

```yaml
Abbreviation Expansion

Archaic Spellings

Ecclesiastical Terms

Civil Registry Terms
```

Examples:

```text
q̃ → que

dho → dicho

bauptizado → bautizado
```

---

# Polish Paleography

Supported Languages:

```yaml
Polish

Russian

German

Latin
```

Supported Years:

```yaml
1700-1950
```

Tasks:

```yaml
House Number Detection

Parish Interpretation

Surname Variants

Military Terminology
```

---

# Latin Record Decoder

Supported:

```yaml
Parish Registers

Ecclesiastical Documents
```

Normalization Examples:

```text
filius = son

filia = daughter

baptizatus = baptised

uxor = wife
```

---

# Language Detection

Automatically detect:

```yaml
Spanish

French

Polish

German

Latin

English
```

---

Confidence Output:

```json
{
  "language": "Latin",
  "confidence": 0.94
}
```

---

# Named Entity Extraction

The platform must extract:

```yaml
Person

Place

Date

Occupation

Religion

Witness

Godparent

Spouse

Parent

Child

HouseNumber

ArchiveReference
```

---

# Person Extraction

Output:

```json
{
  "given_name": "",
  "surname": "",
  "confidence": 0
}
```

---

# Date Extraction

Supported:

```yaml
ISO

Historical Formats

Ecclesiastical Formats
```

Normalize to:

```yaml
YYYY-MM-DD
```

When possible.

---

# Place Extraction

Output:

```json
{
  "name": "",
  "country": "",
  "region": ""
}
```

---

# Relationship Extraction

Supported:

```yaml
Father

Mother

Spouse

Witness

Godparent

Child

Neighbour
```

---

# Occupation Extraction

Examples:

```yaml
farmer

carpenter

shoemaker

merchant

soldier
```

Stored as evidence.

---

# Confidence Scoring

Every extraction receives:

```yaml
confidence:
  0-100
```

---

# Confidence Categories

```yaml
95-100:
  trusted

80-94:
  review_recommended

70-79:
  manual_review

below_70:
  uncertain
```

---

# Uncertainty Preservation

Unknown words:

```text
[?]
```

Unknown letters:

```text
_
```

Unreadable region:

```text
[unreadable]
```

Missing page area:

```text
[missing]
```

---

# Forbidden Behaviour

OCR SHALL NOT:

- Guess names
- Guess dates
- Guess parents
- Invent missing text

---

# Human Review Queue

Records requiring review:

```yaml
confidence < 80
```

Create:

```json
{
  "review_required": true
}
```

---

# Entity Verification

Extracted entities must be checked against:

```yaml
Known Places

Known Surnames

Known Occupations

Known Historical Terms
```

Warnings only.

Never automatic correction.

---

# Evidence Creation

Each extracted fact becomes:

```yaml
Evidence
```

Examples:

```text
Birth Date

Birth Place

Father

Mother

Occupation
```

---

# Evidence Structure

```json
{
  "evidence_id": "",

  "source_id": "",

  "evidence_type": "",

  "value": "",

  "confidence": 0
}
```

---

# Source Image Linking

Every evidence item must contain:

```json
{
  "image_reference": "",

  "page_number": 0,

  "region_coordinates": []
}
```

---

# OCR Audit Trail

Required:

```yaml
Original Image

Preprocessed Image

OCR Output

Corrected Text

Entity Extraction

Evidence Objects
```

Must be reproducible.

---

# Transcription Output

Required Structure:

```json
{
  "raw_text": "",

  "normalized_text": "",

  "language": "",

  "confidence": 0,

  "entities": []
}
```

---

# Mixed Register Reader

Purpose:

Handle records containing:

```yaml
Birth

Marriage

Death

Burial

Notarial
```

within a single volume.

---

Capabilities:

```yaml
Record Classification

Date Detection

Event Segmentation
```

---

# Quality Assurance

Random Review:

```yaml
10 percent
```

of processed records.

---

Mandatory Review:

```yaml
confidence < 80
```

---

# Performance Targets

Image Processing:

```yaml
< 5 seconds
```

Single Page OCR:

```yaml
< 15 seconds
```

Entity Extraction:

```yaml
< 3 seconds
```

---

# Success Criteria

Given a parish register image:

The platform shall:

1. Detect language.

2. Perform OCR.

3. Extract entities.

4. Preserve uncertainty.

5. Generate evidence objects.

6. Link evidence to source image.

7. Store confidence.

8. Ingest results into Neo4j.

No genealogical claim shall be created directly by OCR.

OCR creates evidence only.

All genealogical conclusions must be generated later by the Evidence Engine.

# GEDCOM Engine Specification

Version: 3.0

Status: Mandatory

---

# Purpose

The GEDCOM Engine provides:

- Import
- Export
- Validation
- Repair
- Deduplication
- Synchronization
- Timeline Generation
- Source Preservation

The GEDCOM Engine is responsible for interoperability
with external genealogy software.

Examples:

- Topola
- Gramps
- RootsMagic
- Family Tree Maker
- Legacy Family Tree
- GeneWeb
- WebTrees

The GEDCOM Engine SHALL preserve evidence integrity.

The GEDCOM Engine SHALL NOT introduce unsupported relationships.

---

# Supported Standards

Mandatory:

```yaml
GEDCOM 5.5.1

GEDCOM 7.0
```

---

# Internal Canonical Model

GEDCOM files SHALL NOT be treated
as the authoritative data source.

Authoritative source:

```text
Neo4j Evidence Graph
```

Workflow:

```text
GEDCOM

↓

Import

↓

Normalization

↓

Evidence Graph

↓

Research

↓

Export

↓

GEDCOM
```

---

# Design Principles

## Graph First

The graph is authoritative.

GEDCOM is an interchange format.

---

## Evidence First

Relationships must derive from evidence.

Not from GEDCOM structure.

---

## Round Trip Integrity

Importing and exporting a GEDCOM
must preserve genealogical meaning.

---

## Provenance Preservation

Sources must never be discarded.

---

# GEDCOM Import Pipeline

Workflow:

```text
GEDCOM

↓

Parser

↓

Normalizer

↓

Identity Resolver

↓

Evidence Generator

↓

Neo4j Ingestion
```

---

# Import Supported Elements

Mandatory:

```yaml
INDI

FAM

SOUR

NOTE

OBJE

REPO

SUBM
```

---

# Person Import

GEDCOM:

```text
INDI
```

Maps to:

```cypher
(:Person)
```

---

Supported Fields:

```yaml
NAME

SEX

BIRT

BAPM

DEAT

BURI

OCCU

RESI
```

---

# Family Import

GEDCOM:

```text
FAM
```

Maps to:

```text
Marriage Claims

Parent Child Claims
```

Direct imports are NOT accepted.

All relationships become:

```text
Claim Nodes
```

---

# Source Import

GEDCOM:

```text
SOUR
```

Maps to:

```cypher
(:Source)
```

---

Required Preservation:

```yaml
citation

repository

page

quality

title
```

---

# Repository Import

GEDCOM:

```text
REPO
```

Maps to:

```cypher
(:Archive)
```

---

# Media Import

GEDCOM:

```text
OBJE
```

Maps to:

```cypher
(:Media)
```

---

Supported Files:

```yaml
jpg

png

webp

pdf

tiff
```

---

# Media Relationships

```cypher
(Person)-[:HAS_MEDIA]->(Media)

(Source)-[:HAS_MEDIA]->(Media)
```

---

# Source Quality Mapping

GEDCOM:

```text
QUAY
```

Maps to:

```yaml
0:
  unreliable

1:
  questionable

2:
  secondary

3:
  primary
```

---

# Import Validation

Mandatory validation:

```yaml
valid_structure

valid_dates

valid_relationships

source_integrity

encoding_integrity
```

---

# Invalid Records

Invalid records SHALL NOT stop import.

Instead:

```yaml
status:
  warning
```

must be generated.

---

# GEDCOM Repair Engine

Purpose:

Repair malformed GEDCOM files.

---

Supported Repairs

```yaml
broken_references

missing_families

invalid_dates

invalid_encodings

duplicate_sources

duplicate_media
```

---

# GEDCOM Validation Engine

Every import must generate:

```json
{
  "individuals": 0,
  "families": 0,
  "sources": 0,
  "warnings": [],
  "errors": []
}
```

---

# Deduplication Engine

Purpose:

Identify duplicate persons.

---

# Duplicate Candidate Scoring

Name Match:

```yaml
30
```

Birth Year Match:

```yaml
20
```

Birth Place Match:

```yaml
20
```

Same Parents:

```yaml
40
```

Same Spouse:

```yaml
20
```

Same Residence:

```yaml
15
```

---

# Match Thresholds

```yaml
>= 90:
  duplicate_candidate

70-89:
  review_required

below_70:
  separate_individual
```

---

# Merge Rules

The platform SHALL NEVER:

```yaml
auto_merge_people
```

without review.

---

Required:

```yaml
human_review:
  true
```

when confidence:

```yaml
< 95
```

---

# Source-Aware Merge

When duplicates merge:

Sources remain separate.

Example:

```text
Birth Certificate

Marriage Certificate

Census
```

Remain independent sources.

---

# Relationship Validation

Parent-child relationships require:

```yaml
1 primary source

and

1 corroborating source
```

OR

```yaml
2 independent primary sources
```

---

# Unsupported Relationship Handling

On export:

Unsupported relationships:

```yaml
excluded:
  true
```

---

# GEDCOM Export Pipeline

Workflow:

```text
Neo4j

↓

Evidence Selection

↓

Claim Selection

↓

Validation

↓

GEDCOM Generation

↓

Export
```

---

# Export Rules

Only claims with:

```yaml
status:
  PROVEN
```

are exported by default.

---

Optional:

```yaml
include_hypotheses:
  true
```

---

# Exported Structures

Mandatory:

```yaml
INDI

FAM

SOUR

NOTE

OBJE

REPO
```

---

# Citation Preservation

Every exported relation must include:

```yaml
source_reference

citation

repository

confidence
```

where format allows.

---

# Timeline Engine

Purpose:

Generate chronological view.

---

Supported Events

```yaml
Birth

Baptism

Marriage

Residence

Immigration

Military

Naturalization

Land Purchase

Death

Burial
```

---

Timeline Object

```json
{
  "event_type": "",
  "event_date": "",
  "location": "",
  "source": ""
}
```

---

Timeline Ordering

Sort:

```yaml
date

confidence
```

---

Timeline Validation

Detect:

```yaml
birth_after_death

marriage_before_birth

impossible_age

duplicate_events
```

---

# Research Timeline

A second timeline shall exist.

Contains:

```yaml
archive_search

record_discovery

evidence_creation

claim_creation

report_generation
```

---

# Topola Integration

Purpose:

Visual genealogy browsing.

---

Requirements

Export:

```yaml
media_links

source_links

portraits

notes
```

Compatible with:

```yaml
Topola Viewer
```

---

# Portrait Selection

Default:

```yaml
first_portrait_image
```

Fallback:

```yaml
no_portrait
```

---

# Media Ordering

Sort:

```yaml
event_date
```

Oldest to newest.

---

# Interoperability Rules

The platform must support:

```yaml
Topola

Gramps

RootsMagic

Family Tree Maker

Legacy

GeneWeb
```

through GEDCOM.

---

# Research Commit System

Every export generates:

```json
{
  "export_id": "",
  "timestamp": "",
  "persons": 0,
  "families": 0,
  "sources": 0
}
```

---

# Audit Requirements

All operations logged:

```yaml
import

repair

validation

merge

export
```

---

# Performance Targets

Import:

```yaml
10000 individuals:
  < 60 seconds
```

---

Export:

```yaml
10000 individuals:
  < 60 seconds
```

---

Timeline Generation:

```yaml
< 5 seconds
```

---

# Success Criteria

Given:

```text
GEDCOM File
```

The platform shall:

1. Validate structure.

2. Import persons.

3. Import sources.

4. Preserve citations.

5. Build graph.

6. Identify duplicates.

7. Generate timelines.

8. Export valid GEDCOM.

9. Maintain round-trip integrity.

10. Preserve evidence provenance.

No genealogical relationship shall be generated solely because it exists in a GEDCOM file.

All exported conclusions must be supported by evidence stored in the graph.

# FAN Analysis and Social Network Intelligence

Version: 3.0

Status: Mandatory

---

# Purpose

FAN stands for:

Friends

Associates

Neighbours

FAN analysis is a core methodology in professional genealogy.

The purpose of FAN analysis is to solve genealogical problems that cannot be solved through direct records alone.

The FAN Engine shall identify:

- Recurring witnesses
- Recurring godparents
- Recurring neighbours
- Recurring travel companions
- Recurring military associates
- Business associates
- Extended kinship networks

The FAN Engine shall increase confidence in supported hypotheses.

The FAN Engine shall never independently prove relationships.

---

# Design Principles

## Community Before Individual

Individuals rarely exist in isolation.

The platform shall analyse:

- Family groups
- Parish groups
- Communities
- Migration groups

instead of focusing solely on individuals.

---

## Evidence Driven

FAN relationships must originate from evidence.

Accepted sources:

```yaml
Marriage Records

Baptism Records

Census

Passenger Manifests

Military Records

Notarial Records

Church Records
```

---

## Explainable Results

Every FAN relationship must include:

```yaml
source

evidence

confidence

reasoning
```

---

# FAN Graph Model

Directory:

```text
fan-club/
```

Primary Nodes:

```yaml
Person

Associate

Event

Place

Migration
```

---

# Associate Node

Definition:

```cypher
(:Associate {
    id,
    name,
    role,
    confidence
})
```

---

# Associate Types

Supported:

```yaml
Witness

Godparent

Neighbour

TravelCompanion

MilitaryAssociate

BusinessPartner

ExecutorOfEstate

LandWitness

MarriageWitness
```

---

# FAN Relationships

```cypher
(Person)
  -[:WITNESSED_BY]->
(Associate)
```

```cypher
(Person)
  -[:GODPARENTED_BY]->
(Associate)
```

```cypher
(Person)
  -[:TRAVELLED_WITH]->
(Associate)
```

```cypher
(Person)
  -[:NEIGHBOUR_OF]->
(Associate)
```

```cypher
(Person)
  -[:BUSINESS_ASSOCIATED_WITH]->
(Associate)
```

---

# Witness Analysis

Purpose:

Identify people who repeatedly appear as witnesses.

---

# Supported Sources

```yaml
Marriage

Baptism

Probate

Military

Land Transactions
```

---

# Witness Confidence Boost

Example:

```text
Person A
appears as witness
5 times

for

Person B
```

Additional score:

```yaml
+20
```

Maximum:

```yaml
+30
```

---

# Godparent Analysis

Historical baptism records often reveal:

```text
Close relatives

Siblings

Family allies

Future spouses

Migration companions
```

---

# Godparent Confidence

Repeated godparent appearances:

```yaml
1:
 +5

2:
 +10

3:
 +15

4+:
 +20
```

---

# Neighbour Analysis

Purpose:

Detect proximity relationships.

---

Sources:

```yaml
Census

Land Records

Directories

Tax Registers
```

---

# Neighbour Indicators

Examples:

```text
Adjacent households

Repeated census pages

Shared addresses

Shared farm names
```

---

# Travel Companion Detection

Purpose:

Identify migration groups.

---

Sources:

```yaml
Ship Manifests

Passenger Lists

Immigration Files

Naturalization Records
```

---

# Travel Group Relationship

```cypher
(Person)
  -[:TRAVELLED_WITH]->
(Person)
```

---

# Migration Cluster Analysis

Examples:

```text
A Coruña

↓

Buenos Aires
```

Multiple travellers from:

```text
same village

same surname cluster

same ship
```

create:

```yaml
MigrationCluster
```

---

# FAN Evidence Types

Allowed:

```yaml
Witness

Godparent

Neighbour

Shipmate

BusinessPartner

MilitaryAssociate

LandTransaction

Executor
```

---

# FAN Evidence Object

```json
{
  "person_id": "",
  "associate_id": "",
  "relationship_type": "",
  "source_id": "",
  "confidence": 0
}
```

---

# Network Construction

The FAN Engine creates:

```text
Ego Networks

Family Networks

Community Networks

Migration Networks
```

---

# Ego Network

Represents a single person's connections.

---

Example:

```text
Antonio Perez

├── Witness A
├── Witness B
├── Godparent C
├── Neighbour D
└── Travel Companion E
```

---

# Community Detection

Required Algorithms:

```yaml
Louvain

Label Propagation
```

Via:

```yaml
Neo4j Graph Data Science
```

---

# Community Outputs

```json
{
  "cluster_id": "",
  "members": [],
  "confidence": 0
}
```

---

# Family Cluster Discovery

Purpose:

Find probable kinship groups.

Signals:

```yaml
same_surname

same_location

same_godparents

same_witnesses

same_occupation
```

---

# Associate Repetition Scoring

Repeated appearances strengthen confidence.

Example:

```yaml
same_associate:

  1: 5

  2: 10

  3: 15

  4: 20

  5+: 25
```

---

# Surname Network Analysis

Purpose:

Identify surname clusters.

Examples:

```text
Jimenez

Ximenez

Gimenez
```

Can belong to same network.

---

# Place Network Analysis

Purpose:

Identify recurring locations.

Supported:

```yaml
Parish

Village

District

Province

Country
```

---

# Occupation Network Analysis

Purpose:

Identify recurring occupational communities.

Examples:

```text
Farmer

Shoemaker

Merchant

Blacksmith

Soldier
```

---

# FAN-Based Hypothesis Generation

The FAN Engine may generate:

```yaml
Hypothesis
```

The FAN Engine may not generate:

```yaml
Proven Relationship
```

---

# Example Hypothesis

```json
{
  "statement":
    "Antonio Perez may belong to the same kinship group as Jose Perez",

  "confidence":
    72,

  "supporting_factors": [

    "same witness",

    "same parish",

    "same surname",

    "same migration route"
  ]
}
```

---

# FAN Evidence Weight

Default Weights:

```yaml
Repeated Witness:
  10

Repeated Godparent:
  15

Repeated Neighbour:
  10

Travel Companion:
  20

Military Associate:
  15

Business Partner:
  10
```

---

# Evidence Limits

FAN evidence:

```yaml
supports:
  true
```

FAN evidence:

```yaml
proves:
  false
```

---

# FAN Explainability

Required Output:

```json
{
  "cluster": "",

  "members": [],

  "supporting_evidence": [],

  "confidence": 0,

  "reasoning": ""
}
```

---

# FAN Query API

Input:

```json
{
  "person_id": ""
}
```

Output:

```json
{
  "witnesses": [],

  "godparents": [],

  "neighbours": [],

  "travel_companions": [],

  "clusters": []
}
```

---

# FAN Visualization Requirements

Supported Visualizations:

```yaml
Network Graph

Community Graph

Migration Graph

Surname Clusters

Location Clusters
```

---

# GraphRAG Integration

GraphRAG must retrieve:

```yaml
Witnesses

Godparents

Neighbours

Travel Groups

Community Clusters
```

when relevant.

---

# Research Planner Integration

The planner should trigger FAN analysis when:

```yaml
parentage_uncertain

migration_unknown

duplicate_candidates

identity_conflict
```

---

# Performance Targets

Individual FAN Analysis:

```yaml
< 5 seconds
```

---

Cluster Detection:

```yaml
< 30 seconds
```

for:

```yaml
100000 nodes
```

---

# Success Criteria

Given a person with incomplete records:

The FAN Engine shall:

1. Identify associates.

2. Build networks.

3. Detect clusters.

4. Generate hypotheses.

5. Support identity resolution.

6. Support migration analysis.

7. Support parent-child investigations.

8. Explain all findings.

FAN analysis may strengthen evidence.

FAN analysis alone may never establish a genealogical relationship as PROVEN.

# Migration Reconstruction and Identity Resolution

Version: 3.0

Status: Mandatory

---

# Purpose

The Migration Engine reconstructs the movement of people,
families and communities across regions and countries.

The Identity Resolution Engine determines whether records
from multiple repositories refer to the same individual.

Together they support:

- Ancestor discovery
- Migration analysis
- Identity correlation
- Passenger research
- Settlement analysis
- Chain migration detection
- FAN-assisted genealogy

---

# Objectives

The platform shall:

1. Reconstruct migration routes.

2. Correlate records across archives.

3. Detect migration clusters.

4. Identify possible origin locations.

5. Build migration timelines.

6. Support identity resolution.

7. Generate evidence-based hypotheses.

8. Preserve provenance.

---

# Supported Migration Corridors

Mandatory:

```yaml
Spain_to_Argentina

Poland_to_Argentina

France_to_Argentina

Belgium_to_Argentina
```

---

# Future Corridors

```yaml
Italy_to_Argentina

Germany_to_Argentina

Portugal_to_Brazil

Eastern_Europe_to_USA
```

---

# Migration Sources

## Spain

```yaml
PARES

Parish Registers

Civil Registries

Military Records
```

---

## Argentina

```yaml
AGN

CEMLA

Provincial Archives

Church Records

Civil Registries
```

---

## Poland

```yaml
Geneteka

Szukaj

State Archives

Parish Records
```

---

## International

```yaml
FamilySearch

Geneanet

GEDCOM Imports
```

---

# Migration Workflow

```text
Person

↓

Known Events

↓

Migration Search

↓

Passenger Search

↓

Settlement Search

↓

Cluster Analysis

↓

Identity Resolution

↓

Evidence Scoring

↓

Migration Route
```

---

# Migration Model

Definition:

```cypher
(:Migration {
    id,
    confidence,
    route_type,
    created_at
})
```

---

# Migration Relationships

```cypher
(Person)
    -[:MIGRATED_VIA]->
(Migration)
```

```cypher
(Migration)
    -[:ORIGIN]->
(Place)
```

```cypher
(Migration)
    -[:TRANSIT]->
(Place)
```

```cypher
(Migration)
    -[:DESTINATION]->
(Place)
```

---

# Route Types

Supported:

```yaml
Confirmed

Probable

Hypothetical
```

---

# Migration Event Types

```yaml
Departure

Transit

Arrival

Settlement

Naturalization

ReturnMigration
```

---

# Migration Evidence Sources

Highest Value:

```yaml
PassengerManifest

ImmigrationRecord

NaturalizationFile
```

---

Medium Value:

```yaml
Census

MilitaryRecord

MarriageRecord
```

---

Supporting Value:

```yaml
FANEvidence

SurnameClusters

NeighbourRelationships
```

---

# Passenger Manifest Analysis

Purpose:

Identify migration journeys.

---

# Extracted Fields

```yaml
PassengerName

Age

BirthPlace

DeparturePort

ArrivalPort

ArrivalDate

ShipName

Occupation

Destination
```

---

# Passenger Evidence Object

```json
{
  "record_type": "PassengerManifest",

  "ship_name": "",

  "departure_port": "",

  "arrival_port": "",

  "arrival_date": "",

  "confidence": 0
}
```

---

# Departure Port Detection

Examples:

```yaml
Vigo

A_Coruna

Barcelona

Le_Havre

Gdansk

Hamburg
```

---

# Arrival Port Detection

Examples:

```yaml
Buenos_Aires

Rosario

Montevideo
```

---

# Settlement Analysis

Purpose:

Determine where immigrants settled.

---

# Sources

```yaml
Census

MarriageRecords

LandRecords

ChurchRecords

Directories
```

---

# Settlement Confidence

Supported Factors:

```yaml
RepeatedResidence

MarriageLocation

BirthsOfChildren

PropertyOwnership
```

---

# Chain Migration Detection

Definition:

Chain migration occurs when earlier migrants
are followed by:

- relatives
- neighbours
- village associates

---

# Detection Signals

```yaml
SameVillage

SameShip

SameSurnameCluster

SharedWitnesses

SharedGodparents

SharedSettlement
```

---

# Migration Cluster

Definition:

```cypher
(:MigrationCluster {
    id,
    confidence,
    size
})
```

---

# Cluster Membership

```cypher
(Person)
  -[:MEMBER_OF]->
(MigrationCluster)
```

---

# Example Cluster

```text
Village:
Lugo

↓

Passengers:
12

↓

Buenos Aires

↓

Same Settlement
```

---

# Origin Identification

Purpose:

Infer likely origins.

---

# Evidence Ranking

Highest:

```yaml
BirthRecords

BaptismRecords

MilitaryRecords
```

---

Medium:

```yaml
PassengerManifest

Naturalization
```

---

Supporting:

```yaml
FANAnalysis

SurnameNetwork
```

---

# Identity Resolution Engine

Purpose:

Determine whether multiple records
refer to the same person.

---

# Identity Resolution Principles

The system shall:

```yaml
suggest_matches

score_matches

generate_hypotheses
```

The system shall not:

```yaml
auto_merge
```

unless explicitly approved.

---

# Matching Signals

## Name

Match Score:

```yaml
30
```

---

## Birth Year

Match Score:

```yaml
20
```

---

## Birth Place

Match Score:

```yaml
20
```

---

## Parents

Match Score:

```yaml
40
```

---

## Spouse

Match Score:

```yaml
20
```

---

## Occupation

Match Score:

```yaml
10
```

---

## Residence

Match Score:

```yaml
15
```

---

## FAN Network Match

Match Score:

```yaml
20
```

---

# Identity Resolution Levels

```yaml
95-100:
  StrongMatch

85-94:
  LikelyMatch

70-84:
  PossibleMatch

below_70:
  WeakMatch
```

---

# Name Variant Resolution

Examples:

```text
Jimenez

Ximenez

Gimenez
```

---

```text
Kowalski

Kowalsky
```

---

Supported Sources:

```yaml
NameVariants

HistoricalSpellingRules

ArchiveSpecificVariants
```

---

# Cross-Repository Correlation

Supported:

```yaml
FamilySearch

PARES

AGN

CEMLA

Geneteka

Szukaj

Geneanet
```

---

# Correlation Workflow

```text
Record A

↓

Entity Extraction

↓

Identity Comparison

↓

Evidence Scoring

↓

Hypothesis

↓

Human Review

↓

Acceptance
```

---

# FAN-Assisted Resolution

The Identity Engine shall leverage:

```yaml
Witnesses

Godparents

Neighbours

TravelCompanions
```

to increase confidence.

---

# Migration-Assisted Resolution

Supported Signals:

```yaml
SameShip

SameVillage

SameSettlement

SameArrivalYear
```

---

# Hypothesis Generation

Example:

```json
{
  "statement":
    "Antonio Perez arriving in Buenos Aires in 1907 may be the same person appearing in Santa Fe in 1910",

  "confidence":
    82
}
```

---

# Contradiction Handling

Supported:

```yaml
DifferentBirthYears

DifferentBirthPlaces

DifferentParents

DifferentSpouses
```

---

# Rules

Contradictions SHALL:

```yaml
be_preserved
```

Contradictions SHALL NOT:

```yaml
be_deleted
```

---

# Migration Timeline Generation

Output:

```json
{
  "route": [
    {
      "location": "",
      "date": ""
    }
  ],

  "confidence": 0
}
```

---

# Explainability Requirements

Migration conclusions must provide:

```yaml
Route

Supporting Sources

Supporting Events

Confidence

Contradictions
```

---

# Research Planner Integration

Automatically run migration analysis when:

```yaml
CountryChanges

UnknownOrigins

PassengerRecordsFound

SettlementPatternsDetected
```

---

# GraphRAG Integration

GraphRAG shall retrieve:

```yaml
MigrationEvents

PassengerRecords

Clusters

SettlementHistory

TravelCompanions
```

when relevant.

---

# API Output

```json
{
  "migration_route": [],

  "supporting_evidence": [],

  "supporting_sources": [],

  "confidence": 0,

  "contradictions": [],

  "reasoning": ""
}
```

---

# Performance Targets

Identity Resolution:

```yaml
< 5 seconds
```

---

Migration Route Generation:

```yaml
< 10 seconds
```

---

Cluster Analysis:

```yaml
< 30 seconds
```

for:

```yaml
100000 persons
```

---

# Success Criteria

Given:

```text
Antonio Perez

Born: Spain

Later Found: Argentina
```

The platform shall:

1. Search archives.

2. Find migration evidence.

3. Build migration timeline.

4. Detect migration clusters.

5. Identify travel companions.

6. Generate origin hypotheses.

7. Resolve identities.

8. Assign confidence scores.

9. Preserve provenance.

10. Explain all conclusions.

Migration analysis may strengthen genealogical conclusions.

Migration analysis alone may never establish lineage without supporting evidence.

# Research Planner and Investigation Engine

Version: 3.0

Status: Mandatory

---

# Purpose

The Research Planner is the orchestration layer of the platform.

Its responsibility is to transform:

```text
Genealogical Question
```

into

```text
Evidence-Based Investigation
```

The planner coordinates:

- MCP Connectors
- OCR
- GraphRAG
- FAN Analysis
- Migration Analysis
- Evidence Adjudication
- GEDCOM Updates
- Report Generation

The planner acts as an autonomous genealogy researcher.

---

# Primary Objectives

The planner shall:

1. Determine research goals.

2. Create investigation plans.

3. Generate research tasks.

4. Prioritize activities.

5. Assign workflows.

6. Monitor evidence quality.

7. Detect dead ends.

8. Generate reports.

9. Preserve provenance.

10. Explain methodology.

---

# Design Principles

## Research Before Conclusion

The system shall:

```yaml
collect_evidence:
  first
```

before:

```yaml
drawing_conclusions
```

---

## Incremental Discovery

Research proceeds iteratively.

```text
Question

↓

Evidence

↓

Hypothesis

↓

Investigation

↓

Conclusion
```

---

## Explainability

Every task must exist for a reason.

The planner must explain:

```yaml
why_task_exists

why_priority_exists

why_source_selected
```

---

# Planner Architecture

```text
Research Request

↓

Research Question

↓

Task Generator

↓

Workflow Engine

↓

Evidence Collection

↓

Analysis

↓

Report
```

---

# Planner Components

```yaml
Question Analyzer

Task Generator

Priority Engine

Workflow Engine

Evidence Monitor

Hypothesis Manager

Progress Tracker

Report Coordinator
```

---

# Research Question

Definition:

```cypher
(:ResearchQuestion {
    id,
    question,
    status,
    priority,
    created_at
})
```

---

# Supported Questions

```yaml
FindParents

FindSpouse

FindBirthPlace

FindDeathPlace

FindMigrationRoute

VerifyRelationship

ResolveConflict

BuildTimeline

GenerateProofArgument
```

---

# Question Example

Input:

```text
Who were the parents of Antonio Perez?
```

Internal Representation:

```json
{
  "question_type": "FindParents",

  "target_person": "Antonio Perez"
}
```

---

# Research Task

Definition:

```cypher
(:ResearchTask {
    id,
    task_type,
    description,
    priority,
    status
})
```

---

# Task Status

```yaml
Pending

Running

Blocked

Completed

Cancelled
```

---

# Task Priorities

```yaml
Critical

High

Medium

Low
```

---

# Supported Task Types

```yaml
SearchArchive

SearchPerson

RetrieveSource

AnalyzeOCR

AnalyzeMigration

AnalyzeFAN

ResolveIdentity

EvaluateEvidence

GenerateTimeline

GenerateReport

GenerateGEDCOM
```

---

# Task Generation Rules

Example:

Question:

```text
Find parents of Antonio Perez
```

Generated Tasks:

```yaml
1:
  Search FamilySearch

2:
  Search PARES

3:
  Search Parish Records

4:
  Search Civil Registry

5:
  FAN Analysis

6:
  Evaluate Evidence

7:
  Generate Proof Argument
```

---

# Priority Engine

Purpose:

Determine research order.

Priority Factors:

```yaml
EvidenceAvailability

SourceQuality

ResearchValue

ConflictSeverity

UserRequest
```

---

# Priority Scoring

Example:

```yaml
PrimarySource:
  +50

SecondarySource:
  +20

FanEvidence:
  +10

MigrationEvidence:
  +15
```

---

# Evidence Gap Detection

Purpose:

Identify missing evidence.

Examples:

```text
Birth Record Missing

Marriage Unknown

No Parent Sources

Conflicting Census Data
```

Output:

```json
{
  "gap_type": "",

  "recommended_action": ""
}
```

---

# Hypothesis Manager

Purpose:

Track unresolved possibilities.

Definition:

```cypher
(:Hypothesis)
```

---

# Hypothesis Lifecycle

```text
Active

↓

Investigated

↓

Resolved

OR

Rejected
```

---

# Example Hypothesis

```json
{
  "statement":
    "Antonio Perez may be the son of Jose Perez",

  "confidence":
    72
}
```

---

# Workflow Engine

Purpose:

Execute research processes.

---

# Standard Parent Discovery Workflow

```text
Question

↓

FamilySearch

↓

National Archives

↓

Parish Records

↓

FAN Analysis

↓

Identity Resolution

↓

Evidence Adjudication

↓

Proof Argument
```

---

# Standard Marriage Workflow

```text
Locate Marriage

↓

Identify Spouses

↓

Validate Ages

↓

Validate Locations

↓

Evaluate Sources

↓

Generate Evidence
```

---

# Migration Workflow

```text
Locate Passenger Records

↓

Locate Arrival Records

↓

Find Settlement Records

↓

Find Marriage Records

↓

Build Migration Timeline

↓

Generate Route
```

---

# OCR Workflow

```text
Document

↓

OCR

↓

Entity Extraction

↓

Evidence Creation

↓

Neo4j Ingestion
```

---

# Research Loops

The planner shall support recursive investigations.

---

# Ancestor Discovery Loop

```text
Identify Person

↓

Find Parents

↓

Add Parents

↓

Repeat For Parents

↓

Stop When No Evidence Found
```

---

# Descendant Discovery Loop

```text
Identify Person

↓

Find Children

↓

Add Children

↓

Repeat For Children
```

---

# Branch Expansion

Example:

```text
Target

↓

Parents

↓

Grandparents

↓

Great Grandparents
```

---

# Research Depth Controls

Default:

```yaml
depth:
  5_generations
```

Configurable.

---

# Investigation Budget

Optional:

```yaml
max_tasks

max_api_calls

max_generations

max_runtime
```

---

# Dead-End Detection

A dead-end exists when:

```yaml
NoNewSources

NoNewEvidence

NoNewPersons
```

Detection Threshold:

```yaml
3 consecutive failures
```

---

# Recovery Strategies

Attempt:

```yaml
NameVariants

ParishExpansion

ProvinceExpansion

MigrationAnalysis

FANAnalysis
```

---

# Archive Escalation Strategy

Order:

```yaml
Local

Provincial

National

International
```

---

# Name Variant Expansion

Examples:

```yaml
Jimenez:
  Ximenez

Lefevre:
  Lefebvre

Kowalski:
  Kowalsky
```

---

# Research Progress Tracking

Metrics:

```yaml
TasksCreated

TasksCompleted

EvidenceFound

SourcesFound

HypothesesResolved
```

---

# Research Session

Definition:

```cypher
(:ResearchSession {
    id,
    created_at,
    completed_at
})
```

---

# Session Relationships

```cypher
(Session)

↓

Question

↓

Tasks

↓

Evidence

↓

Report
```

---

# Autonomous Investigation Mode

Supported:

```yaml
enabled:
  true
```

Capabilities:

```yaml
TaskGeneration

TaskExecution

EvidenceCollection

ReportGeneration
```

Limitations:

```yaml
NoAutomaticMerges

NoAutomaticDeletion

NoUnsupportedConclusions
```

---

# Human Review Triggers

Mandatory review for:

```yaml
IdentityMerge

LowConfidenceEvidence

MajorConflict

OCRBelow80

ContradictoryParentage
```

---

# Completion Criteria

A question is complete when:

```yaml
EvidenceCollected

AnalysisComplete

ConfidenceCalculated

ReportGenerated
```

---

# Report Coordination

Planner shall generate:

```yaml
ResearchReport

ProofArgument

Timeline

MigrationReport

GEDCOMExport
```

---

# Research Report Structure

```yaml
Question

KnownFacts

Evidence

Sources

Analysis

Contradictions

Conclusions

NextSteps
```

---

# Planner API

Input:

```json
{
  "question":
    "Who were the parents of Antonio Perez?"
}
```

Output:

```json
{
  "research_plan": [],

  "tasks": [],

  "priority": "High"
}
```

---

# Explainability Requirements

For every generated task:

```yaml
Reason

ExpectedOutcome

ExpectedEvidence

Priority
```

must be available.

---

# Performance Targets

Plan Generation:

```yaml
< 2 seconds
```

---

Task Creation:

```yaml
< 1 second
```

---

Workflow Construction:

```yaml
< 5 seconds
```

---

# Success Criteria

Given:

```text
Antonio Perez
Born circa 1888
Spain
```

The planner shall:

1. Create a research question.

2. Generate archive searches.

3. Generate OCR tasks.

4. Generate FAN analysis.

5. Generate migration analysis.

6. Generate evidence evaluation.

7. Generate proof argument.

8. Produce a research report.

9. Preserve provenance.

10. Explain every action.

No research action shall occur without a documented purpose and traceable workflow.

# Reporting and Professional Deliverables

Version: 3.0

Status: Mandatory

---

# Purpose

The Reporting Layer transforms evidence, claims,
research activity and graph analysis into
human-readable deliverables.

The Reporting Layer is responsible for:

- Research Reports
- Proof Arguments
- Evidence Summaries
- Migration Reports
- FAN Reports
- Timeline Reports
- Identity Resolution Reports
- GEDCOM Export Reports

Reports must be suitable for:

- Hobby genealogists
- Professional researchers
- Family historians
- Genealogical societies
- Academic publication support

---

# Design Principles

## Evidence First

Reports shall describe evidence.

Reports shall not describe unsupported conclusions.

---

## Explainability

Every conclusion must explain:

- Why it exists
- What supports it
- What contradicts it
- How confidence was calculated

---

## Reproducibility

Another researcher should be able to:

1. Follow the report.

2. Locate the sources.

3. Verify the conclusions.

---

## Transparency

Reports shall distinguish:

```yaml
Evidence

Observation

Hypothesis

Conclusion
```

These shall never be merged.

---

# Deliverable Types

Supported:

```yaml
ResearchReport

ProofArgument

EvidenceReport

TimelineReport

MigrationReport

FANReport

IdentityResolutionReport

ArchiveSearchReport

ResearchSessionReport
```

---

# Output Formats

Mandatory:

```yaml
Markdown

HTML

PDF

JSON
```

---

Optional:

```yaml
DOCX

EPUB
```

---

# Research Report

Purpose:

Document an entire investigation.

---

# Research Report Sections

Mandatory:

```yaml
ResearchQuestion

KnownFacts

ResearchScope

RepositoriesConsulted

SourcesLocated

EvidenceSummary

ConflictAnalysis

Timeline

Conclusions

Recommendations

ConfidenceAssessment
```

---

# Research Report Structure

```markdown
# Research Report

## Research Question

## Known Facts

## Research Scope

## Repositories Consulted

## Sources Located

## Evidence Summary

## Contradictory Evidence

## Timeline

## Analysis

## Conclusions

## Recommendations

## Confidence Assessment
```

---

# Research Question Section

Purpose:

Clearly define investigation objective.

Example:

```text
Identify the parents of Antonio Perez,
born approximately 1888 in Spain.
```

---

# Known Facts Section

Contains:

```yaml
PersonName

EstimatedDates

Locations

Relationships

ExistingSources
```

Must indicate confidence.

---

# Repository Summary

Every consulted archive must be listed.

Example:

```yaml
FamilySearch

PARES

AGN

CEMLA

Geneteka

Szukaj

Geneanet
```

---

# Source Summary

For every source:

Required:

```yaml
Repository

RecordType

RecordIdentifier

Citation

Confidence
```

---

# Evidence Summary

The report shall distinguish:

```yaml
SupportingEvidence

ConflictingEvidence

UnresolvedEvidence
```

---

# Proof Argument

Purpose:

Support a specific genealogical conclusion.

Inspired by Genealogical Proof Standard methodology.

---

# Supported Use Cases

```yaml
ParentChild

Marriage

IdentityResolution

BirthLocation

MigrationRoute

MilitaryService

Occupation
```

---

# Proof Argument Structure

Mandatory:

```markdown
# Proof Argument

## Research Question

## Evidence

## Analysis

## Conflicting Evidence

## Resolution

## Conclusion

## Confidence Assessment
```

---

# Evidence Section

Lists:

```yaml
Source

Repository

Evidence

Confidence
```

for every supporting record.

---

# Conflict Analysis

Purpose:

Describe contradictions.

Example:

```text
Birth year appears as 1884
in census records but 1886
in marriage records.
```

---

# Resolution Section

Must explain:

```yaml
WhyOneSourcePreferred

AlternativeInterpretations

RemainingUncertainty
```

---

# Evidence Report

Purpose:

Provide raw evidence review.

No conclusions required.

---

# Includes

```yaml
SourceList

EvidenceObjects

ConfidenceScores

Provenance
```

---

# Timeline Report

Purpose:

Present events chronologically.

---

# Supported Events

```yaml
Birth

Baptism

Marriage

Residence

Military

Immigration

Naturalization

Property

Death

Burial
```

---

# Timeline Structure

```json
{
  "events": [
    {
      "date": "",
      "event": "",
      "place": "",
      "source": ""
    }
  ]
}
```

---

# Timeline Validation

Highlight:

```yaml
MissingDates

ImpossibleDates

OverlappingEvents

Conflicts
```

---

# Migration Report

Purpose:

Describe movement of people.

---

# Migration Report Sections

```yaml
Origin

TransitLocations

Arrival

Settlement

SupportingSources

PassengerRecords

AssociatedMigrants

Confidence
```

---

# Route Visualization Model

```yaml
Origin

↓

Transit

↓

Destination
```

---

# FAN Report

Purpose:

Explain social and community connections.

---

# FAN Report Sections

```yaml
Witnesses

Godparents

Neighbours

TravelCompanions

Clusters

CommunityAnalysis
```

---

# Cluster Summary

Includes:

```yaml
ClusterID

Members

Evidence

Confidence
```

---

# Identity Resolution Report

Purpose:

Explain why records were matched.

---

# Required Sections

```yaml
CandidateRecords

SupportingEvidence

Contradictions

ScoringBreakdown

Recommendation
```

---

# Match Categories

```yaml
StrongMatch

LikelyMatch

PossibleMatch

WeakMatch

Rejected
```

---

# Explainability Report

Purpose:

Explain reasoning path.

---

# Required Chain

```text
Claim

↓

Evidence

↓

Source

↓

Archive
```

---

# Explainability Output

```json
{
  "claim": "",

  "supporting_sources": [],

  "evidence": [],

  "reasoning": "",

  "confidence": 0
}
```

---

# Confidence Reporting

Every report must provide:

```yaml
OverallConfidence

EvidenceCount

IndependentSourceCount

ContradictionsCount
```

---

# Confidence Presentation

Ranges:

```yaml
95-100:
  Proven

85-94:
  Highly Likely

70-84:
  Probable

50-69:
  Possible

0-49:
  Speculative
```

---

# Citation Engine

Purpose:

Generate citations.

---

# Citation Requirements

Every citation must contain:

```yaml
Repository

Collection

RecordID

Title

URL

AccessDate
```

---

# Citation Formats

Supported:

```yaml
Chicago

Evidence Explained Inspired

Internal Standard
```

---

# Provenance Appendix

Every report must contain:

```yaml
Sources

RetrievalDate

Connector

Archive
```

---

# GraphRAG Citation Requirements

Every AI-generated statement must reference:

```yaml
Evidence

Source

Repository
```

when available.

---

# Report Metadata

Required:

```yaml
ReportID

GeneratedAt

ResearchSession

User

Version
```

---

# Export Metadata

Required:

```yaml
ExportFormat

Timestamp

GeneratorVersion

RecordCounts
```

---

# PDF Requirements

PDF exports shall:

```yaml
EmbedFonts

PreserveLinks

PreserveCitations

GenerateBookmarks
```

---

# HTML Requirements

Must support:

```yaml
ExpandableEvidence

CitationLinks

TimelineViews

NetworkViews
```

---

# JSON Output Requirements

Designed for:

```yaml
APIConsumption

Automation

ExternalSystems

ResearchPipelines
```

---

# Research Session Report

Purpose:

Document complete investigative workflow.

---

# Session Sections

```yaml
Questions

Tasks

EvidenceGenerated

SourcesConsulted

ReportsProduced
```

---

# Audit Requirements

Reports must preserve:

```yaml
WhoGenerated

WhenGenerated

Version

SourceCounts

EvidenceCounts
```

---

# Retention Requirements

Research outputs shall be reproducible.

Every report must be regenerable from:

```yaml
Neo4j

Evidence

Sources

Claims
```

without manual intervention.

---

# Success Criteria

Given a completed investigation:

The platform shall generate:

1. Research Report

2. Proof Argument

3. Timeline

4. Migration Report

5. FAN Report

6. Citation Appendix

7. Explainability Report

8. Machine Readable JSON

All conclusions shall be traceable to evidence.

All evidence shall be traceable to sources.

All sources shall be traceable to archives.

The report set shall be sufficient for an independent genealogist to evaluate the conclusions without access to the original research session.

# API and Service Contract Specification

Version: 3.0

Status: Mandatory

---

# Purpose

This section defines:

- OpenAPI Standards
- REST Endpoints
- Request Schemas
- Response Schemas
- Pagination
- Filtering
- Error Handling
- Authentication
- MCP APIs
- GraphRAG APIs
- Research APIs

All services must comply with this contract.

The OpenAPI specification is the authoritative API definition.

---

# API Design Principles

## Principle 1

Contract First

OpenAPI drives implementation.

The API specification is written before implementation.

---

## Principle 2

Versioned APIs

All APIs must be versioned.

Example:

```text
/api/v1
```

---

## Principle 3

JSON Everywhere

All APIs shall produce:

```yaml
application/json
```

unless explicitly documented.

---

## Principle 4

Stable Contracts

Breaking changes require:

```yaml
new_api_version
```

---

# OpenAPI Standard

Required:

```yaml
OpenAPI 3.1
```

Repository Location:

```text
api/openapi.yaml
```

---

# Base URL

```text
/api/v1
```

Examples:

```text
/api/v1/persons

/api/v1/evidence

/api/v1/search

/api/v1/graphrag
```

---

# API Categories

The platform exposes:

```yaml
Persons

Archives

Evidence

Claims

GraphRAG

Research

Migration

FAN

GEDCOM

Reports

Administration
```

---

# Standard Response Envelope

Success Response:

```json
{
  "success": true,

  "data": {}
}
```

---

List Response:

```json
{
  "success": true,

  "data": [],

  "pagination": {}
}
```

---

Error Response:

```json
{
  "success": false,

  "error": {}
}
```

---

# Standard Error Model

```json
{
  "error": {
    "code": "INVALID_REQUEST",

    "message": "Validation failed",

    "details": []
  }
}
```

---

# HTTP Status Codes

Supported:

```yaml
200:
  Success

201:
  Created

400:
  Validation Error

401:
  Unauthorized

403:
  Forbidden

404:
  Not Found

409:
  Conflict

422:
  Business Rule Failure

429:
  Rate Limited

500:
  Internal Error
```

---

# Authentication

Required

# Implementation and Delivery Specification

Version: 3.0

Status: Mandatory

---

# Purpose

This section defines:

- Implementation roadmap
- Delivery phases
- Architecture Decision Records
- Testing strategy
- CI/CD pipelines
- Development workflow
- Build instructions
- Release management
- Acceptance criteria

This section transforms the specification into
an executable implementation plan.

A coding agent shall be able to construct the entire
platform solely from this specification.

---

# Delivery Philosophy

The platform shall be developed incrementally.

The implementation order is:

```text
Foundation

↓

Core Data Layer

↓

MCP Layer

↓

Evidence Layer

↓

GraphRAG

↓

Research Engine

↓

Reporting

↓

Production Readiness
```

---

# Guiding Principles

## Vertical Delivery

Each phase must deliver usable functionality.

Avoid building all infrastructure before delivering value.

---

## Contract First

Implement:

```text
Schemas

↓

OpenAPI

↓

Services

↓

UI
```

---

## Evidence First

Before implementing advanced AI features:

```text
Evidence

↓

Claims

↓

Graph

↓

Reasoning
```

must exist.

---

# Development Phases

## Phase 0

Repository Bootstrap

---

Objectives:

```yaml
Repository Structure

Docker Compose

Python Environment

OpenAPI Skeleton

CI/CD Bootstrap
```

Deliverables:

```yaml
Git Repository

Docker Compose

FastAPI Service

Neo4j Container

Qdrant Container

Redis Container
```

Success Criteria:

```yaml
docker compose up

works
```

---

# Phase 1

Core Domain Layer

---

Objectives:

```yaml
Entities

Schemas

Neo4j Model

Migrations

Repositories
```

Deliverables:

```yaml
Person

Source

Evidence

Claim

Place

Event
```

Success Criteria:

```yaml
Graph Loads

Migrations Execute

CRUD Works
```

---

# Phase 2

Evidence Engine

---

Objectives:

```yaml
Evidence Models

Scoring

QUAY

Conflict Resolution
```

Deliverables:

```yaml
Evidence Service

Confidence Engine

Validation Engine

Adjudicator
```

Success Criteria:

```yaml
Claims Can Be Scored
```

---

# Phase 3

GEDCOM Engine

---

Objectives:

```yaml
Import

Export

Validation

Repair
```

Deliverables:

```yaml
Importer

Exporter

Timeline Builder

Deduplicator
```

Success Criteria:

```yaml
GEDCOM Round-Trip Works
```

---

# Phase 4

MCP Layer

---

Objectives:

```yaml
Connector Framework

Normalization

Routing
```

Deliverables:

```yaml
Router

Connector SDK

Caching
```

Success Criteria:

```yaml
Unified Search API Works
```

---

# Phase 5

Archive Connectors

---

Order:

```yaml
1 FamilySearch

2 PARES

3 AGN

4 CEMLA

5 Geneteka

6 Szukaj

7 Geneanet
```

---

Success Criteria:

```yaml
Search Results Normalize

Provenance Preserved
```

---

# Phase 6

OCR Platform

---

Objectives:

```yaml
Kraken

Tesseract

Entity Extraction
```

Deliverables:

```yaml
OCR Service

Language Detection

Evidence Creation
```

---

Success Criteria:

```yaml
Scanned Record

↓

Evidence Objects
```

---

# Phase 7

FAN Engine

---

Objectives:

```yaml
Witness Analysis

Godparent Analysis

Neighbour Analysis
```

Deliverables:

```yaml
Association Graph

Cluster Detection
```

---

# Phase 8

Migration Engine

---

Objectives:

```yaml
Passenger Records

Route Discovery

Identity Correlation
```

Deliverables:

```yaml
Migration Graph

Route Builder

Migration Reports
```

---

# Phase 9

GraphRAG

---

Objectives:

```yaml
Vector Search

Graph Search

Hybrid Retrieval
```

Deliverables:

```yaml
Qdrant Integration

Context Builder

Answer Generator
```

---

Success Criteria:

```yaml
Question

↓

Evidence Based Answer
```

---

# Phase 10

Research Planner

---

Objectives:

```yaml
Task Planning

Hypothesis Tracking

Automation
```

Deliverables:

```yaml
Planner

Task Generator

Workflow Engine
```

---

# Phase 11

Reporting

---

Objectives:

```yaml
Reports

Proof Arguments

PDF Export
```

Deliverables:

```yaml
Research Reports

Migration Reports

FAN Reports

Proof Arguments
```

---

# Phase 12

Production Hardening

---

Objectives:

```yaml
Security

Monitoring

Backups

Performance
```

Deliverables:

```yaml
Observability

Audit Logging

Load Testing
```

---

# Architecture Decision Records

Directory:

```text
docs/adr/
```

---

# ADR-001

Technology Stack

Decision:

```yaml
Python 3.12

FastAPI
```

---

# ADR-002

Graph Database

Decision:

```yaml
Neo4j
```

Reason:

```yaml
Native Graph Traversal

GDS Support
```

---

# ADR-003

Vector Database

Decision:

```yaml
Qdrant
```

---

# ADR-004

Research Model

Decision:

```yaml
Evidence First
```

---

# ADR-005

Archive Access

Decision:

```yaml
MCP Connector Layer
```

---

# ADR-006

OCR

Decision:

```yaml
Kraken

Tesseract
```

---

# ADR-007

Reasoning

Decision:

```yaml
GraphRAG
```

---

# Testing Strategy

Testing Pyramid:

```text
Unit

↓

Integration

↓

E2E
```

---

# Unit Tests

Coverage Target:

```yaml
90%
```

Required For:

```yaml
Models

Services

Utilities

Validators
```

---

# Integration Tests

Coverage Target:

```yaml
85%
```

Required For:

```yaml
Neo4j

Qdrant

MCP

OCR
```

---

# End-to-End Tests

Required Workflows:

```yaml
Person Search

Archive Search

OCR

Migration Reconstruction

GEDCOM Export

Research Report
```

---

# Contract Tests

Every OpenAPI endpoint requires:

```yaml
Request Validation

Response Validation

Schema Validation
```

---

# Mock Data

Directory:

```text
tests/fixtures
```

Must Include:

```yaml
GEDCOM Samples

Passenger Lists

Parish Records

Birth Certificates
```

---

# CI/CD Pipeline

Directory:

```text
.github/workflows
```

---

# Pipeline Stages

```text
Lint

↓

Unit Tests

↓

Integration Tests

↓

Security Scan

↓

Build

↓

Docker Publish

↓

Release
```

---

# Linting

Tools:

```yaml
ruff

black

mypy
```

---

# Security Scanning

Required:

```yaml
pip-audit

trivy

secret-scanner
```

---

# Docker Build

Required Images:

```yaml
backend

worker

graphrag

frontend
```

---

# Release Process

Versioning:

```yaml
SemVer
```

Example:

```yaml
3.0.0

3.1.0

3.2.0

4.0.0
```

---

# Git Workflow

Branches:

```yaml
main

develop

feature/*
```

---

Pull Requests Required:

```yaml
true
```

---

# Coding Standards

Python:

```yaml
PEP8
```

Required:

```yaml
Type Hints

Docstrings

Unit Tests
```

---

# Documentation Requirements

Each module must contain:

```yaml
README.md

ARCHITECTURE.md

API.md

TESTS.md
```

---

# Build Instructions

Development:

```bash
docker compose up
```

---

Run Tests:

```bash
pytest
```

---

Lint:

```bash
ruff check .

black .
```

---

Build OpenAPI:

```bash
generate_openapi
```

---

# Local Development Success Criteria

A developer shall be able to:

```yaml
Clone Repository

Install Docker

Run docker compose up

Access API

Run Tests
```

in less than:

```yaml
30 minutes
```

---

# Definition of Done

A feature is complete only if:

```yaml
Code Exists

Tests Exist

Documentation Exists

OpenAPI Updated

Security Review Passed

CI Passed
```

---

# Acceptance Criteria

The complete platform shall:

1. Import GEDCOM.

2. Query archives through MCP.

3. Process OCR.

4. Build evidence graph.

5. Perform FAN analysis.

6. Perform migration analysis.

7. Generate proof arguments.

8. Generate reports.

9. Support GraphRAG.

10. Preserve provenance end-to-end.

11. Be deployable through Docker Compose.

12. Pass automated tests.

The implementation is considered successful when a researcher can begin with a person possessing only a name and approximate date, and produce a fully documented, evidence-backed genealogical report without violating provenance, auditability, or evidentiary standards.

# API and Service Contract Specification

Version: 3.0

Status: Mandatory

---

# Purpose

This section defines:

- OpenAPI Standards
- REST Endpoints
- Request Schemas
- Response Schemas
- Pagination
- Filtering
- Error Handling
- Authentication
- MCP APIs
- GraphRAG APIs
- Research APIs

All services must comply with this contract.

The OpenAPI specification is the authoritative API definition.

---

# API Design Principles

## Principle 1

Contract First

OpenAPI drives implementation.

The API specification is written before implementation.

---

## Principle 2

Versioned APIs

All APIs must be versioned.

Example:

```text
/api/v1
```

---

## Principle 3

JSON Everywhere

All APIs shall produce:

```yaml
application/json
```

unless explicitly documented.

---

## Principle 4

Stable Contracts

Breaking changes require:

```yaml
new_api_version
```

---

# OpenAPI Standard

Required:

```yaml
OpenAPI 3.1
```

Repository Location:

```text
api/openapi.yaml
```

---

# Base URL

```text
/api/v1
```

Examples:

```text
/api/v1/persons

/api/v1/evidence

/api/v1/search

/api/v1/graphrag
```

---

# API Categories

The platform exposes:

```yaml
Persons

Archives

Evidence

Claims

GraphRAG

Research

Migration

FAN

GEDCOM

Reports

Administration
```

---

# Standard Response Envelope

Success Response:

```json
{
  "success": true,

  "data": {}
}
```

---

List Response:

```json
{
  "success": true,

  "data": [],

  "pagination": {}
}
```

---

Error Response:

```json
{
  "success": false,

  "error": {}
}
```

---

# Standard Error Model

```json
{
  "error": {
    "code": "INVALID_REQUEST",

    "message": "Validation failed",

    "details": []
  }
}
```

---

# HTTP Status Codes

Supported:

```yaml
200:
  Success

201:
  Created

400:
  Validation Error

401:
  Unauthorized

403:
  Forbidden

404:
  Not Found

409:
  Conflict

422:
  Business Rule Failure

429:
  Rate Limited

500:
  Internal Error
```

---

# Authentication

Required Header:

```http
Authorization: Bearer TOKEN
```

---

# Person API

Base:

```text
/api/v1/persons
```

---

## Search Persons

```http
POST /api/v1/persons/search
```

Purpose:

Search graph and archives.

---

Input:

```json
{
  "surname": "",

  "given_name": "",

  "birth_year": 1888,

  "country": ""
}
```

---

Output:

```json
{
  "success": true,

  "data": {

    "persons": [],

    "total": 0
  }
}
```

---

## Get Person

```http
GET /api/v1/persons/{personId}
```

---

Output:

```json
{
  "person_id": "",

  "given_name": "",

  "surname": "",

  "confidence": 0
}
```

---

## Person Timeline

```http
GET /api/v1/persons/{personId}/timeline
```

---

Output:

```json
{
  "events": [

  ]
}
```

---

# Evidence API

Base:

```text
/api/v1/evidence
```

---

## Get Evidence

```http
GET /api/v1/evidence/{evidenceId}
```

---

Output:

```json
{
  "evidence_id": "",

  "evidence_type": "",

  "confidence": 0,

  "source_id": ""
}
```

---

## Search Evidence

```http
POST /api/v1/evidence/search
```

---

Input:

```json
{
  "type": "",

  "person_id": ""
}
```

---

# Source API

Base:

```text
/api/v1/sources
```

---

## Get Source

```http
GET /api/v1/sources/{sourceId}
```

---

Output:

```json
{
  "source_id": "",

  "repository": "",

  "citation": "",

  "quay": 3
}
```

---

# Archive Search API

Base:

```text
/api/v1/archives
```

---

## Search Archive

```http
POST /api/v1/archives/search
```

---

Input:

```json
{
  "repository": "pares",

  "surname": "",

  "year_from": 1800,

  "year_to": 1850
}
```

---

Output:

```json
{
  "records": [],

  "count": 0
}
```

---

# MCP API

Base:

```text
/api/v1/mcp
```

---

## Connector Discovery

```http
GET /api/v1/mcp/connectors
```

---

Output:

```json
{
  "connectors": [

    "familysearch",

    "pares",

    "agn",

    "cemla",

    "geneteka",

    "szukaj",

    "geneanet"
  ]
}
```

---

# Research API

Base:

```text
/api/v1/research
```

---

## Create Research Question

```http
POST /api/v1/research/questions
```

---

Input:

```json
{
  "question":
    "Who were the parents of Antonio Perez?"
}
```

---

Output:

```json
{
  "question_id": "",

  "status": "Created"
}
```

---

## Generate Research Plan

```http
POST /api/v1/research/plans
```

---

Output:

```json
{
  "tasks": [],

  "priority": "High"
}
```

---

## Get Research Session

```http
GET /api/v1/research/sessions/{sessionId}
```

---

# GraphRAG API

Base:

```text
/api/v1/graphrag
```

---

## Query GraphRAG

```http
POST /api/v1/graphrag/query
```

---

Input:

```json
{
  "question":
    "Who were the parents of Antonio Perez?"
}
```

---

Output:

```json
{
  "answer": "",

  "confidence": 0,

  "sources": [],

  "citations": []
}
```

---

# Explainability API

```http
POST /api/v1/graphrag/explain
```

---

Input:

```json
{
  "claim_id": ""
}
```

---

Output:

```json
{
  "reasoning_chain": [],

  "supporting_evidence": [],

  "contradictions": []
}
```

---

# FAN API

Base:

```text
/api/v1/fan
```

---

## Analyze FAN

```http
POST /api/v1/fan/analyze
```

---

Input:

```json
{
  "person_id": ""
}
```

---

Output:

```json
{
  "witnesses": [],

  "godparents": [],

  "neighbours": [],

  "clusters": []
}
```

---

# Migration API

Base:

```text
/api/v1/migration
```

---

## Reconstruct Migration

```http
POST /api/v1/migration/reconstruct
```

---

Input:

```json
{
  "person_id": ""
}
```

---

Output:

```json
{
  "route": [],

  "evidence": [],

  "confidence": 0
}
```

---

# Identity Resolution API

Base:

```text
/api/v1/identity
```

---

## Compare Persons

```http
POST /api/v1/identity/compare
```

---

Input:

```json
{
  "person_a": "",

  "person_b": ""
}
```

---

Output:

```json
{
  "confidence": 0,

  "matching_factors": [],

  "conflicts": []
}
```

---

# GEDCOM API

Base:

```text
/api/v1/gedcom
```

---

## Import GEDCOM

```http
POST /api/v1/gedcom/import
```

Multipart Upload.

---

Output:

```json
{
  "persons": 0,

  "families": 0,

  "sources": 0
}
```

---

## Export GEDCOM

```http
POST /api/v1/gedcom/export
```

---

Input:

```json
{
  "root_person": ""
}
```

---

Output:

```json
{
  "download_url": "",

  "persons": 0
}
```

---

# Report API

Base:

```text
/api/v1/reports
```

---

## Generate Report

```http
POST /api/v1/reports/generate
```

---

Input:

```json
{
  "report_type": "ResearchReport",

  "session_id": ""
}
```

---

Output:

```json
{
  "report_id": "",

  "download_url": ""
}
```

---

# Pagination

Required for list endpoints.

Request:

```http
?page=1&page_size=50
```

---

Response:

```json
{
  "pagination": {

    "page": 1,

    "page_size": 50,

    "total_pages": 100,

    "total_records": 5000
  }
}
```

---

# Filtering

Standard filters:

```yaml
repository

country

date_from

date_to

status

confidence
```

---

# Sorting

Standard options:

```yaml
created_at

confidence

date

surname
```

---

# Idempotency

Required for:

```yaml
imports

exports

report_generation
```

Header:

```http
Idempotency-Key
```

---

# Schema Validation

Every endpoint shall:

```yaml
validate_request

validate_response
```

using JSON Schema.

---

# OpenAPI Deliverables

Repository shall include:

```text
openapi.yaml

schemas/

examples/

responses/

paths/
```

---

# SDK Generation

OpenAPI must support automatic generation of:

```yaml
Python SDK

TypeScript SDK

Go SDK
```

---

# Contract Testing

All endpoints require:

```yaml
request_tests

response_tests

schema_tests
```

---

# API Success Criteria

Every endpoint must:

1. Be documented.

2. Be versioned.

3. Be authenticated.

4. Validate input.

5. Validate output.

6. Return structured errors.

7. Produce OpenAPI documentation.

8. Support automated testing.

The OpenAPI specification is the source of truth for all client and server implementations.

# Frontend and User Experience Specification

Version: 3.0

Status: Mandatory

---

# Purpose

This section defines:

- Frontend Architecture
- User Experience
- Research Workspace
- Evidence Explorer
- Graph Visualizations
- Human Review Interfaces
- Timeline Interfaces
- FAN Visualization
- Migration Visualization
- Report Workspace

The frontend is the primary interface between researchers and the evidence graph.

The UI shall prioritize:

- Explainability
- Traceability
- Efficiency
- Research Productivity

---

# Design Principles

## Evidence First

The UI shall expose:

```yaml
Evidence

↓

Claims

↓

Conclusions
```

Users must never see conclusions without evidence.

---

## Provenance Visible

Every claim displayed in the UI must expose:

```yaml
Source

Citation

Repository

Confidence
```

---

## Human Review Friendly

The UI shall support:

```yaml
Research

Review

Approval

Investigation
```

without requiring technical knowledge.

---

## Explainability

The UI shall always answer:

```yaml
Why?

Based on what?

How confident?
```

---

# Frontend Technology

Recommended:

```yaml
Framework:
  Next.js

Language:
  TypeScript

UI:
  Tailwind

State:
  Zustand

Data:
  React Query
```

---

# Application Layout

```text
Header

↓

Navigation

↓

Workspace

↓

Inspector

↓

Evidence Panel
```

---

# Primary Navigation

Required Areas:

```yaml
Dashboard

Research

Persons

Archives

Graph

Evidence

Migration

FAN

Reports

Administration
```

---

# Dashboard

Purpose:

Provide research overview.

---

# Dashboard Widgets

Required:

```yaml
Active Investigations

Recent Evidence

Pending Reviews

Archive Activity

Research Statistics

Graph Statistics
```

---

# Dashboard Metrics

Examples:

```yaml
Persons

Claims

Evidence

Sources

Reports

Hypotheses
```

---

# Research Workspace

Purpose:

Primary research environment.

---

# Workspace Layout

```text
Research Question

↓

Tasks

↓

Evidence

↓

Analysis

↓

Conclusions
```

---

# Workspace Panels

Required:

```yaml
Question Panel

Task Panel

Evidence Panel

Timeline Panel

Notes Panel
```

---

# Research Question View

Display:

```yaml
Question

Status

Priority

Progress

Confidence
```

---

# Task View

Display:

```yaml
Task Type

Status

Priority

Assigned Workflow

Expected Outcome
```

---

# Person Workspace

Purpose:

Central view for an individual.

---

# Person Layout

```text
Profile

↓

Timeline

↓

Relationships

↓

Evidence

↓

Sources
```

---

# Person Summary

Required Fields:

```yaml
Name

Birth

Death

Confidence

Source Count
```

---

# Person Relationships

Display:

```yaml
Parents

Spouses

Children

Associates
```

Each item must display:

```yaml
Confidence

Evidence Count
```

---

# Timeline Interface

Purpose:

Visualize life events.

---

# Timeline Events

Supported:

```yaml
Birth

Baptism

Marriage

Residence

Immigration

Military

Naturalization

Death

Burial
```

---

# Timeline Controls

Required:

```yaml
Zoom

Filter

Source Filter

Confidence Filter
```

---

# Evidence Explorer

Purpose:

Browse all evidence.

---

# Evidence Grid

Columns:

```yaml
Type

Person

Repository

Confidence

Date

Source
```

---

# Evidence Detail View

Must display:

```yaml
Evidence

Source

Citation

Confidence

Extracted Text

Associated Claims
```

---

# Source Viewer

Purpose:

Inspect records.

---

# Source Components

Required:

```yaml
Metadata

Image

Transcription

Entities

Evidence
```

---

# Image Viewer

Capabilities:

```yaml
Zoom

Pan

Rotation

Region Highlighting
```

---

# OCR Overlay

Optional:

Display:

```yaml
Detected Regions

Recognized Text

Confidence
```

---

# Citation Panel

Display:

```yaml
Repository

Collection

Reference

URL

Record Identifier
```

---

# Claim Explorer

Purpose:

Review conclusions.

---

# Claim Display

Required:

```yaml
Claim

Status

Confidence

Evidence Count
```

---

# Claim Statuses

```yaml
Proven

HighlyLikely

Probable

Possible

Speculative

Rejected
```

---

# Provenance View

Purpose:

Show evidence chain.

---

# Provenance Path

Visual:

```text
Archive

↓

Source

↓

Evidence

↓

Claim

↓

Person
```

---

# Graph Explorer

Purpose:

Visualize Neo4j relationships.

---

# Graph Nodes

Supported:

```yaml
Person

Claim

Evidence

Source

Place

Migration

Associate
```

---

# Graph Controls

Required:

```yaml
Expand

Collapse

Search

Filter

Highlight Path
```

---

# Path Explorer

Purpose:

Explain relationships.

Example:

```text
Antonio Perez

↓

Claim

↓

Birth Record

↓

Archive
```

---

# Graph Algorithms View

Supported:

```yaml
Communities

Clusters

Migration Networks

FAN Networks
```

---

# FAN Workspace

Purpose:

Analyze associates.

---

# FAN Components

Required:

```yaml
Witnesses

Godparents

Neighbours

Travel Companions
```

---

# FAN Network Visualization

Display:

```yaml
Nodes

Edges

Clusters

Confidence
```

---

# Cluster View

Display:

```yaml
Cluster ID

Members

Evidence Count

Confidence
```

---

# Migration Workspace

Purpose:

Analyze migration.

---

# Migration View

Display:

```yaml
Origin

Transit

Destination
```

---

# Route Visualization

Preferred:

```yaml
Interactive Map
```

Fallback:

```yaml
Timeline
```

---

# Route Information

Required:

```yaml
Place

Date

Evidence

Confidence
```

---

# Geographic View

Display:

```yaml
Migration Corridors

Settlement Clusters

Origin Locations

Travel Routes
```

---

# Identity Resolution Workspace

Purpose:

Review duplicate candidates.

---

# Candidate Display

Required:

```yaml
Person A

Person B

Score

Matching Factors
```

---

# Review Actions

Supported:

```yaml
Approve

Reject

Investigate
```

---

# Merge Assistant

Purpose:

Human-guided merge process.

---

# Must Display

```yaml
Supporting Factors

Contradictions

Evidence

Confidence
```

---

# Human Review Queue

Purpose:

Review uncertain findings.

---

# Queue Categories

```yaml
OCR Review

Merge Review

Conflict Review

Hypothesis Review
```

---

# Review Dashboard

Metrics:

```yaml
Pending

Approved

Rejected

Escalated
```

---

# Conflict Resolution Workspace

Purpose:

Resolve contradictory evidence.

---

# Conflict Display

Required:

```yaml
Evidence A

Evidence B

Supporting Sources

Confidence Scores
```

---

# Resolution Actions

Supported:

```yaml
Accept

Reject

Leave Unresolved
```

---

# Report Workspace

Purpose:

Generate and manage deliverables.

---

# Supported Reports

```yaml
Research

Proof Argument

Migration

FAN

Timeline
```

---

# Report Generation Wizard

Inputs:

```yaml
Scope

Persons

Date Range

Output Format
```

---

# Export Formats

Supported:

```yaml
PDF

Markdown

HTML

JSON
```

---

# Search Interface

Global Search:

Supports:

```yaml
Persons

Places

Sources

Claims

Evidence

Reports
```

---

# Search Filters

Required:

```yaml
Repository

Country

Confidence

Date Range

Record Type
```

---

# Accessibility

Requirements:

```yaml
WCAG 2.1 AA
```

---

# Accessibility Features

Required:

```yaml
Keyboard Navigation

High Contrast

Screen Reader Support

Scalable Text
```

---

# Responsive Design

Supported Devices:

```yaml
Desktop

Tablet

Mobile
```

Desktop remains primary experience.

---

# Dark Mode

Required:

```yaml
true
```

---

# Internationalization

Languages:

```yaml
English

Spanish

French

Polish
```

---

# User Preferences

Persist:

```yaml
Theme

Language

Layout

Default Filters
```

---

# Activity Feed

Purpose:

Track research activity.

---

# Feed Items

```yaml
Evidence Added

Claim Created

Report Generated

GEDCOM Imported

Review Completed
```

---

# Notifications

Supported:

```yaml
Research Complete

Review Required

Import Complete

Export Complete

Conflict Detected
```

---

# Performance Targets

Dashboard:

```yaml
< 2 seconds
```

---

Person Profile:

```yaml
< 1 second
```

---

Graph Explorer:

```yaml
< 3 seconds
```

---

Report Generation UI:

```yaml
< 2 seconds
```

---

# Success Criteria

A genealogist using the platform shall be able to:

1. Search for a person.

2. Inspect evidence.

3. View sources.

4. Explore relationships.

5. Understand provenance.

6. Review hypotheses.

7. Resolve conflicts.

8. Analyze migration.

9. Analyze FAN networks.

10. Generate professional reports.

Every visible conclusion must be explainable.

Every visible claim must expose evidence.

Every visible evidence item must expose provenance.

The UI shall make genealogical reasoning transparent rather than hidden.

# Multi-Agent Architecture Specification

Version: 3.0

Status: Mandatory

---

# Purpose

This section defines:

- Agent Architecture
- Agent Responsibilities
- Agent Communication
- Agent Orchestration
- Research Collaboration
- Autonomous Investigation Loops
- MCP Tool Usage
- Human Oversight Requirements

The system is designed as a coordinated multi-agent platform.

No single agent should perform all responsibilities.

Genealogical quality improves when specialised agents collaborate.

---

# Design Principles

## Specialization

Each agent shall have a narrowly defined responsibility.

Avoid general-purpose agents performing all tasks.

---

## Evidence First

All agents operate on evidence.

Not assumptions.

Not memory.

Not unsupported trees.

---

## Explainability

Every agent action must be traceable.

Every recommendation must be reproducible.

---

## Human Oversight

Agents may recommend.

Agents may analyze.

Agents may prioritize.

Agents may not silently change historical conclusions.

---

# Agent Hierarchy

```text
Research Coordinator

↓

Research Planner

↓

Specialist Agents

  ├── Archive Agents
  ├── OCR Agents
  ├── Evidence Agents
  ├── FAN Agents
  ├── Migration Agents
  ├── Identity Agents
  ├── GEDCOM Agents
  └── Reporting Agents
```

---

# Agent Types

The platform shall implement:

```yaml
ResearchCoordinator

ResearchPlanner

ArchiveResearchAgent

OCRAgent

EntityExtractionAgent

EvidenceAgent

IdentityResolutionAgent

FANAgent

MigrationAgent

GraphRAGAgent

ProofArgumentAgent

GEDCOMAgent

ReportingAgent

ReviewAgent
```

---

# Research Coordinator

Purpose:

Overall orchestration.

Responsibilities:

```yaml
Receive Research Requests

Coordinate Agents

Track Progress

Monitor Results

Escalate Reviews
```

---

# Coordinator Rules

May:

```yaml
Create Tasks

Schedule Work

Assign Agents
```

May Not:

```yaml
Create Evidence

Create Conclusions

Modify Sources
```

---

# Research Planner Agent

Purpose:

Convert research questions into plans.

Input:

```text
Who were the parents of Antonio Perez?
```

Output:

```yaml
Search FamilySearch

Search Parish Records

Perform FAN Analysis

Evaluate Evidence
```

---

# Planner Responsibilities

```yaml
Task Creation

Task Prioritization

Gap Detection

Research Expansion
```

---

# Archive Research Agent

Purpose:

Interact with MCP connectors.

Responsibilities:

```yaml
Archive Search

Record Retrieval

Metadata Collection

Provenance Capture
```

---

# Archive Agent Inputs

```yaml
Person

Place

Date Range

Repository
```

---

# Archive Agent Outputs

```yaml
Sources

Records

Citations

Metadata
```

---

# Supported Archive Agents

```yaml
FamilySearchAgent

PARESAgent

AGNAgent

CEMLAAgent

GenetekaAgent

SzukajAgent

GeneanetAgent
```

---

# OCR Agent

Purpose:

Convert images into text.

Responsibilities:

```yaml
OCR

Language Detection

Confidence Scoring

Transcription
```

---

# OCR Agent Outputs

```yaml
Raw Text

Normalized Text

Confidence

Language
```

---

# Entity Extraction Agent

Purpose:

Convert text to structured entities.

Extract:

```yaml
People

Places

Dates

Relationships

Occupations

Witnesses
```

---

# Entity Output

```yaml
Evidence Objects

Entities

Relationships
```

---

# Evidence Agent

Purpose:

Validate evidence.

Responsibilities:

```yaml
Source Ranking

Evidence Scoring

Confidence Calculation

Conflict Detection
```

---

# Evidence Agent Rules

Shall:

```yaml
Score Evidence

Rank Evidence

Compare Evidence
```

Shall Not:

```yaml
Invent Evidence
```

---

# Identity Resolution Agent

Purpose:

Determine if records refer to same person.

Responsibilities:

```yaml
Compare Persons

Compare Families

Compare Locations

Compare Timelines
```

---

# Identity Agent Outputs

```yaml
Strong Match

Likely Match

Possible Match

Rejected Match
```

---

# FAN Agent

Purpose:

Analyze social networks.

Responsibilities:

```yaml
Witness Analysis

Godparent Analysis

Neighbour Analysis

Travel Group Analysis
```

---

# FAN Outputs

```yaml
Clusters

Associates

Community Structures

Hypotheses
```

---

# Migration Agent

Purpose:

Reconstruct migration routes.

Responsibilities:

```yaml
Passenger Search

Route Building

Settlement Analysis

Migration Correlation
```

---

# Migration Outputs

```yaml
Migration Timeline

Migration Route

Cluster Analysis
```

---

# GraphRAG Agent

Purpose:

Reason over graph and vectors.

Responsibilities:

```yaml
Hybrid Retrieval

Context Construction

Question Answering

Citation Generation
```

---

# GraphRAG Restrictions

Must:

```yaml
Use Evidence

Use Sources

Use Claims
```

Must Not:

```yaml
Answer Without Evidence
```

---

# Proof Argument Agent

Purpose:

Generate genealogical proof arguments.

Responsibilities:

```yaml
Analyze Evidence

Resolve Contradictions

Build Written Argument

Assess Confidence
```

---

# Proof Argument Structure

```yaml
Question

Evidence

Analysis

Resolution

Conclusion
```

---

# GEDCOM Agent

Purpose:

Maintain interoperability.

Responsibilities:

```yaml
Import

Export

Repair

Validation
```

---

# Reporting Agent

Purpose:

Generate deliverables.

Outputs:

```yaml
Research Reports

Migration Reports

FAN Reports

Proof Arguments
```

---

# Review Agent

Purpose:

Human-review assistance.

Responsibilities:

```yaml
Flag Risks

Flag Conflicts

Surface Ambiguity

Request Approval
```

---

# Human-in-the-Loop Controls

Mandatory review required for:

```yaml
Identity Merge

Relationship Approval

Major Conflict

Low Confidence OCR

Speculative Parentage
```

---

# Agent Communication Model

Protocol:

```yaml
Structured JSON Messages
```

---

# Agent Envelope

```json
{
  "agent": "",
  "task_id": "",
  "correlation_id": "",
  "payload": {},
  "timestamp": ""
}
```

---

# Shared Working Memory

Location:

```text
Neo4j

Qdrant

Research Session Store
```

---

# Memory Types

```yaml
Evidence Memory

Task Memory

Research Memory

Session Memory
```

---

# Long-Term Memory

Stored In:

```yaml
Neo4j

Reports

Evidence
```

---

# Temporary Working Memory

Stored In:

```yaml
Research Session Context
```

---

# MCP Tool Usage

Agents interact with archives only through MCP.

Never directly.

---

# Allowed MCP Tools

```yaml
search_person

search_record

get_source

get_metadata

search_family

search_migration
```

---

# Agent Execution Modes

Supported:

```yaml
Manual

Assisted

Autonomous
```

---

# Manual Mode

Human executes and approves.

---

# Assisted Mode

Agent recommends.

Human approves.

---

# Autonomous Mode

Agent executes workflows automatically.

Restrictions still apply.

---

# Research Loop

Default Loop:

```text
Question

↓

Planning

↓

Archive Search

↓

OCR

↓

Entity Extraction

↓

Evidence Scoring

↓

Hypothesis Generation

↓

Investigation

↓

Report
```

---

# Recursive Ancestor Discovery

```text
Target Person

↓

Find Parents

↓

Find Grandparents

↓

Repeat

↓

Stop At Dead End
```

---

# Recursive Descendant Discovery

```text
Target Person

↓

Find Children

↓

Find Grandchildren

↓

Continue
```

---

# Evidence Collection Loop

```text
Hypothesis

↓

Search Sources

↓

Find Evidence

↓

Evaluate

↓

Accept

or

Reject
```

---

# Contradiction Resolution Loop

```text
Conflict

↓

Collect Sources

↓

Compare

↓

Rank Evidence

↓

Generate Recommendation
```

---

# Dead-End Recovery

When no evidence found:

```yaml
Expand Geography

Expand Date Range

Use Name Variants

Perform FAN Analysis

Perform Migration Analysis
```

---

# Research Completion Conditions

Complete when:

```yaml
No Open Tasks

Evidence Evaluated

Report Generated
```

OR

```yaml
Research Exhausted
```

---

# Agent Explainability

Every agent action must record:

```yaml
Agent

Reason

Inputs

Outputs

Confidence

Sources
```

---

# Agent Audit Log

Structure:

```json
{
  "agent": "",

  "action": "",

  "reason": "",

  "result": ""
}
```

---

# Failure Handling

Agent failures shall:

```yaml
Be Logged

Be Recoverable

Be Retryable
```

---

# Retry Strategy

Default:

```yaml
Attempts:
  3
```

---

# Escalation Strategy

After repeated failures:

```yaml
Human Review

Manual Research

Alternative Workflow
```

---

# Performance Targets

Research Plan:

```yaml
< 2 seconds
```

---

Agent Task Creation:

```yaml
< 1 second
```

---

Parallel Archive Searches:

```yaml
< 15 seconds
```

---

Proof Argument Generation:

```yaml
< 30 seconds
```

---

# Success Criteria

Given:

```text
Antonio Perez
Born c.1888
Spain
```

The agent ecosystem shall:

1. Generate a research plan.

2. Search archives.

3. Process records.

4. Extract entities.

5. Score evidence.

6. Resolve identities.

7. Analyze FAN relationships.

8. Analyze migration.

9. Build proof arguments.

10. Generate reports.

11. Preserve provenance.

12. Explain every action.

No agent shall create genealogical conclusions without evidence.

All autonomous activity must remain auditable, explainable and reproducible.

# Genetic Genealogy and DNA Evidence Specification

Version: 3.0

Status: Optional Core Module

Priority: Recommended For Professional Edition

---

# Purpose

This section defines:

- DNA Evidence Models
- Match Analysis
- Segment Analysis
- Triangulation
- Cluster Detection
- Documentary Corroboration
- DNA-Based Hypothesis Generation
- DNA Privacy Controls
- Graph Integration

The DNA subsystem complements traditional genealogy.

DNA evidence strengthens hypotheses.

DNA evidence alone rarely proves genealogy.

The platform shall treat:

```text
DNA Evidence

+

Documentary Evidence

=

Genealogical Conclusion
```

as the preferred workflow.

---

# Design Principles

## Documentary First

The platform shall prioritize:

```text
Historical Documents
```

over:

```text
DNA Alone
```

DNA is supporting evidence.

Not primary proof.

---

## Explainability

Every DNA conclusion must explain:

```yaml
Why The Match Exists

Shared DNA

Confidence

Supporting Documents
```

---

## Privacy First

DNA is sensitive personal information.

Additional protections are mandatory.

---

# Supported DNA Platforms

The architecture must support imports from:

```yaml
GEDmatch

FamilyTreeDNA

MyHeritage

AncestryDNA

23andMe
```

---

# Connector Strategy

Future DNA integrations should use:

```yaml
MCP DNA Connectors
```

Examples:

```yaml
mcp-myheritage

mcp-ftdna

mcp-gedmatch
```

---

# DNA Data Categories

Supported:

```yaml
DNA Match

Segment Match

Shared Matches

Triangulation Group

Cluster

Ethnicity Estimate

Haplogroup
```

---

# DNA Match Model

Definition:

```cypher
(:DNAMatch {
    id,
    match_name,
    shared_cm,
    shared_segments,
    confidence,
    provider
})
```

---

# Match Properties

Required:

```yaml
Provider

TotalCM

LongestSegment

SegmentCount

Confidence
```

---

# Shared cM Values

Stored:

```yaml
total_cm

largest_segment

segment_count
```

---

# DNA Match Relationships

```cypher
(Person)
  -[:MATCHED_DNA]->
(DNAMatch)
```

---

# DNA Segment Model

Definition:

```cypher
(:DNASegment {
    id,
    chromosome,
    start_position,
    end_position,
    segment_cm
})
```

---

# Segment Relationship

```cypher
(DNAMatch)
  -[:HAS_SEGMENT]->
(DNASegment)
```

---

# Shared Match Model

Definition:

```cypher
(:SharedMatch)
```

Represents:

```text
Person A matches

Person B

and

Person C
```

---

# Shared Match Relationship

```cypher
(DNAMatch)

↓

SharedMatch

↓

DNAMatch
```

---

# Cluster Model

Definition:

```cypher
(:DNACluster {
    id,
    cluster_name,
    confidence
})
```

---

# Cluster Membership

```cypher
(DNAMatch)
  -[:MEMBER_OF]->
(DNACluster)
```

---

# Cluster Purpose

Identify groups that likely descend from:

```yaml
Common Ancestors
```

---

# Clustering Algorithms

Recommended:

```yaml
Leeds Method

Hierarchical Clustering

Community Detection

Louvain Clustering
```

---

# Leeds Method

Purpose:

Create family groups from shared matches.

---

# Inputs

```yaml
DNA Matches

Shared Matches
```

---

# Outputs

```yaml
Maternal Cluster

Paternal Cluster

Unknown Cluster
```

---

# Triangulation

Purpose:

Increase confidence in common ancestry.

---

# Definition

Triangulation exists when:

```text
Person A

matches

Person B

and

Person C

on the same segment

and

Person B matches Person C
```

---

# Triangulation Relationship

```cypher
(:TriangulationGroup)
```

---

# Group Membership

```cypher
(DNAMatch)
   -[:IN_GROUP]->
(TriangulationGroup)
```

---

# Triangulation Evidence Weight

Default:

```yaml
weak:
  10

moderate:
  25

strong:
  50
```

---

# Triangulation Limitation

Triangulation:

```yaml
supports:
  yes

proves:
  no
```

Documentary evidence remains required.

---

# Shared cM Interpretation

Purpose:

Estimate relationships.

---

# Relationship Categories

Examples:

```yaml
ParentChild

Sibling

HalfSibling

FirstCousin

SecondCousin

ThirdCousin
```

---

# Internal Model

```yaml
relationship_estimate

minimum_cm

maximum_cm

confidence
```

---

# Ethnicity Model

Definition:

```cypher
(:EthnicityEstimate)
```

---

# Ethnicity Fields

```yaml
Population

Percentage

Provider
```

---

# Rules

Ethnicity estimates:

```yaml
informative:
  true

genealogical_proof:
  false
```

---

# Haplogroup Model

Supported:

```yaml
YDNA

mtDNA
```

---

# Haplogroup Node

```cypher
(:Haplogroup {
    id,
    type,
    group_name
})
```

---

# Research Applications

Supported:

```yaml
Surname Studies

Deep Ancestry

Migration Analysis
```

---

# Documentary Corroboration

DNA findings must be connected to:

```yaml
Sources

Evidence

Claims
```

---

# DNA Claim Model

Definition:

```cypher
(:DNAClaim {
    id,
    claim_type,
    confidence
})
```

---

# Example Claim

```text
Antonio Perez and
Jose Perez likely share
a common ancestor.
```

---

# DNA Confidence Model

Inputs:

```yaml
SharedCM

SegmentCount

Triangulation

ClusterMembership

DocumentaryEvidence
```

---

# Confidence Formula

Recommended:

```yaml
SharedCM:
  25

Triangulation:
  25

ClusterSupport:
  20

DocumentaryEvidence:
  30
```

---

# DNA + Documentary Workflow

Preferred Workflow:

```text
DNA Match

↓

Cluster

↓

Triangulation

↓

Identify Candidate Ancestor

↓

Search Archives

↓

Find Documents

↓

Corroborate

↓

Conclusion
```

---

# FAN Integration

DNA clusters may be compared to:

```yaml
Witness Networks

Godparent Networks

Migration Groups

Neighbour Clusters
```

---

# Migration Integration

DNA may strengthen:

```yaml
Origin Hypotheses

Migration Corridors

Settlement Analysis
```

---

# GraphRAG Integration

GraphRAG must be able to retrieve:

```yaml
DNA Matches

Clusters

Triangulation Groups

Haplogroups

DNA Claims
```

when permitted.

---

# Research Planner Integration

Trigger DNA workflows when:

```yaml
Unknown Parentage

Brick Wall

Unknown Origin

Identity Conflict
```

---

# Privacy Requirements

DNA data classification:

```yaml
Sensitive
```

---

# Access Restrictions

Allowed Roles:

```yaml
Administrator

Researcher

DNAResearcher
```

---

# Consent Requirements

Required:

```yaml
Explicit Consent
```

before DNA import.

---

# DNA Export Controls

Exports must indicate:

```yaml
Provider

Import Date

Consent Status
```

---

# Auditing

Log:

```yaml
DNA Imports

DNA Exports

DNA Analysis

DNA Match Reviews
```

---

# Human Review

Required For:

```yaml
Parent Child Conclusions

Unknown Parentage Resolution

Adoption Hypotheses

Close Match Interpretation
```

---

# Performance Targets

Cluster Analysis:

```yaml
10000 Matches

< 60 seconds
```

---

Triangulation Analysis:

```yaml
< 30 seconds
```

---

DNA Report Generation:

```yaml
< 15 seconds
```

---

# Success Criteria

Given:

```text
DNA Matches

+

Documentary Records
```

The platform shall:

1. Import DNA data.

2. Build clusters.

3. Detect triangulation groups.

4. Identify research opportunities.

5. Link DNA evidence to documentary evidence.

6. Generate hypotheses.

7. Preserve consent and privacy.

8. Explain all conclusions.

DNA evidence may strengthen genealogical conclusions.

DNA evidence alone shall not 

# Data Ingestion and Processing Architecture

Version: 3.0

Status: Mandatory

---

# Purpose

This section defines:

- ETL Architecture
- Data Ingestion Pipelines
- Record Processing
- Evidence Creation
- Neo4j Loading
- Vectorization
- Qdrant Collections
- Background Jobs
- Event Processing
- Data Validation

The platform must transform raw archival records into:

```text
Evidence

↓

Claims

↓

Knowledge Graph

↓

GraphRAG
```

while preserving provenance.

---

# Core Principle

Nothing enters the graph directly.

Every data item must pass through:

```text
Acquisition

↓

Normalization

↓

Validation

↓

Evidence Generation

↓

Graph Ingestion
```

---

# Data Sources

Supported Inputs:

```yaml
Archives

MCP Connectors

GEDCOM Files

Images

Scanned PDFs

DNA Data

Manual Entry

API Imports
```

---

# High Level Architecture

```text
Source

↓

Ingestion

↓

Normalization

↓

Validation

↓

Evidence Extraction

↓

Graph Loader

↓

Neo4j

↓

Embedding Pipeline

↓

Qdrant

↓

GraphRAG
```

---

# Ingestion Categories

Supported:

```yaml
RecordIngestion

ImageIngestion

GEDCOMIngestion

DNAIngestion

BulkImport

ManualEntry
```

---

# Ingestion Service

Directory:

```text
workers/ingestion
```

Responsibilities:

```yaml
Receive Data

Validate Data

Schedule Jobs

Store Provenance
```

---

# Source Registration

Every imported item receives:

```json
{
  "source_id": "",

  "source_type": "",

  "repository": "",

  "retrieved_at": "",

  "ingestion_id": ""
}
```

---

# Ingestion Identifier

Format:

```text
ING-UUIDv7
```

Example:

```text
ING-018f8be7-4f4f
```

---

# Pipeline Stages

## Stage 1

Acquisition

---

Input:

```yaml
Record

Image

GEDCOM

DNA File
```

Output:

```yaml
Raw Object
```

---

## Stage 2

Normalization

---

Purpose:

Convert formats into canonical schemas.

---

Examples:

```yaml
Archive Metadata

OCR Output

GEDCOM Records
```

become:

```yaml
Persons

Sources

Evidence

Events
```

---

## Stage 3

Validation

---

Checks:

```yaml
Schema Validation

Source Validation

Date Validation

Language Validation
```

---

## Stage 4

Evidence Extraction

---

Purpose:

Generate Evidence objects.

---

Output:

```yaml
Evidence

Source

Claim Candidates
```

---

## Stage 5

Graph Load

---

Purpose:

Insert into Neo4j.

---

Output:

```yaml
Nodes

Relationships
```

---

## Stage 6

Embedding Generation

---

Purpose:

Generate vector representations.

---

Output:

```yaml
Embeddings

Chunks
```

---

## Stage 7

Qdrant Storage

---

Purpose:

Support GraphRAG.

---

Output:

```yaml
Indexed Chunks
```

---

# Canonical Data Model

Every pipeline emits:

```json
{
  "persons": [],

  "places": [],

  "events": [],

  "sources": [],

  "evidence": []
}
```

---

# Record Normalization

All repositories map to:

```yaml
Person

Place

Event

Source

Evidence
```

---

# Provenance Requirements

Mandatory:

```yaml
Repository

Collection

Connector

Record Identifier

Retrieval Timestamp

Source URL
```

---

# Data Validation Rules

Reject:

```yaml
Missing Source

Invalid Schema

Corrupt Record
```

---

Warn:

```yaml
Missing Date

Unknown Place

Low OCR Confidence
```

---

# Neo4j Loading Service

Directory:

```text
graph/loaders
```

Responsibilities:

```yaml
Node Creation

Relationship Creation

Deduplication

Index Updates
```

---

# Node Creation Order

Required:

```text
Archive

↓

Source

↓

Evidence

↓

Claim

↓

Person
```

---

# Relationship Creation Order

Required:

```text
Source

↓

Evidence

↓

Claim

↓

Person
```

---

# Graph Integrity Rules

Never create:

```yaml
ClaimWithoutEvidence

EvidenceWithoutSource

DanglingReferences
```

---

# Batch Loading

Default Batch Size:

```yaml
1000 records
```

Configurable.

---

# Duplicate Detection

Performed Before Insert.

---

# Duplicate Signals

```yaml
Person Identifier

Source Identifier

Record Identifier

Citation
```

---

# Merge Strategy

Sources:

```yaml
never_merge
```

---

Persons:

```yaml
manual_review
```

unless:

```yaml
confidence>=95
```

and policy allows.

---

# Embedding Generation Service

Directory:

```text
graphrag/embeddings
```

Purpose:

Create semantic vectors.

---

# Objects Embedded

```yaml
Source

Evidence

Chunk

Report

Proof Argument
```

---

# Embedding Pipeline

```text
Source

↓

Chunking

↓

Embedding

↓

Qdrant
```

---

# Chunk Creation

Default Size:

```yaml
500 words
```

---

Maximum:

```yaml
1000 words
```

---

Overlap:

```yaml
100 words
```

---

# Chunk Metadata

Required:

```json
{
  "chunk_id": "",

  "source_id": "",

  "repository": "",

  "language": "",

  "record_type": ""
}
```

---

# Embedding Models

Default:

```yaml
bge-m3
```

Alternatives:

```yaml
e5-large

nomic-embed

gte-large
```

---

# Qdrant Collections

Mandatory Collections:

```yaml
sources

evidence

reports

research_notes
```

---

# Collection Schema

Required Metadata:

```yaml
chunk_id

source_id

repository

record_type

language

confidence
```

---

# Qdrant Retrieval Strategy

Hybrid Retrieval:

```yaml
Vector Search

+

Graph Search
```

Required.

---

# Background Workers

Directory:

```text
workers/
```

Services:

```yaml
OCR Worker

Embedding Worker

Import Worker

Report Worker

Graph Worker

Cleanup Worker
```

---

# Job Queue

Technology:

```yaml
Redis
```

Recommended Frameworks:

```yaml
RQ

Celery

Dramatiq
```

---

# OCR Job Flow

```text
Image

↓

OCR Queue

↓

Worker

↓

Evidence
```

---

# Import Job Flow

```text
GEDCOM

↓

Import Queue

↓

Validation

↓

Graph
```

---

# Embedding Job Flow

```text
Source

↓

Chunk

↓

Embedding

↓

Qdrant
```

---

# Research Job Flow

```text
Research Question

↓

Planner

↓

Tasks

↓

Evidence Collection

↓

Report
```

---

# Retry Policy

Default:

```yaml
Attempts:
  3
```

---

Backoff:

```yaml
Exponential
```

---

# Dead Letter Queue

Required:

```yaml
true
```

---

Stores:

```yaml
Failed Imports

Failed OCR

Failed Embeddings
```

---

# Monitoring Metrics

Collected:

```yaml
Records Imported

Evidence Created

Nodes Created

Chunks Generated

Embeddings Created

Queue Depth

Failures
```

---

# Data Quality Metrics

Required:

```yaml
Source Completeness

OCR Confidence

Duplicate Rate

Evidence Density

Claim Coverage
```

---

# ETL Audit Trail

Every operation logs:

```json
{
  "pipeline": "",

  "stage": "",

  "source_id": "",

  "timestamp": "",

  "result": ""
}
```

---

# Reprocessing

Must support:

```yaml
Single Record

Entire Source

Entire Collection

Entire Repository
```

---

# Idempotency

Required For:

```yaml
Imports

Graph Loading

Embeddings

Reports
```

Re-running a job must not create duplicates.

---

# Data Retention

Retain:

```yaml
Raw Data

Normalized Data

Evidence

Graph Records

Embeddings
```

---

# Storage Strategy

Neo4j:

```yaml
Structured Knowledge
```

---

Qdrant:

```yaml
Vectors
```

---

Object Storage:

```yaml
Images

PDFs

Exports
```

---

# Performance Targets

Record Import:

```yaml
10000 Records

< 5 Minutes
```

---

Embedding Generation:

```yaml
10000 Chunks

< 10 Minutes
```

---

Neo4j Load:

```yaml
100000 Nodes

< 15 Minutes
```

---

Search Availability:

```yaml
Near Real-Time
```

---

# Success Criteria

Given:

```text
Archive Record

GEDCOM File

OCR Image
```

The platform shall:

1. Ingest data.

2. Normalize structure.

3. Validate integrity.

4. Generate evidence.

5. Load Neo4j.

6. Create embeddings.

7. Populate Qdrant.

8. Preserve provenance.

9. Maintain audit logs.

10. Support GraphRAG retrieval.

Every derived fact must remain traceable to its original source throughout the entire pipeline.

# Final System Requirements and Master Implementation Contract

Version: 3.0

Status: Mandatory

Priority: Critical

---

# Purpose

This section serves as the final implementation contract.

It consolidates:

- Functional Requirements
- Non-Functional Requirements
- Acceptance Criteria
- Build Order
- Repository Deliverables
- Quality Requirements
- Release Criteria
- Definition of Success

A coding agent shall use this section as the final validation checklist before declaring the system complete.

---

# System Vision

Hermes Genealogy Pro v3 is an evidence-driven genealogy platform.

The system combines:

```yaml
Archives

Evidence

Neo4j

GraphRAG

OCR

GEDCOM

FAN Analysis

Migration Analysis

DNA Analysis

Research Automation
```

into a single research environment.

The platform shall allow a researcher to move from:

```text
Unknown Ancestor

↓

Evidence Collection

↓

Analysis

↓

Proof Argument

↓

Documented Conclusion
```

while preserving provenance.

---

# Primary Goal

The platform exists to answer:

```text
What evidence supports this genealogical conclusion?
```

and

```text
How can I verify it?
```

for every claim.

---

# Core Design Principles

The entire platform shall satisfy:

```yaml
Evidence First

Provenance Everywhere

Explainability

Auditability

Reproducibility

Human Review

Open Standards

Interoperability
```

---

# Functional Requirements

The platform shall support:

## Archive Research

```yaml
FamilySearch

PARES

AGN

CEMLA

Geneteka

Szukaj

Geneanet
```

---

## Data Collection

```yaml
Archive Records

GEDCOM

Images

Scanned PDFs

DNA Data

Manual Research
```

---

## OCR

```yaml
Handwriting Recognition

Language Detection

Entity Extraction

Confidence Scoring
```

---

## Evidence Processing

```yaml
Evidence Creation

Evidence Scoring

Conflict Analysis

Claim Validation
```

---

## Neo4j Graph

```yaml
Persons

Sources

Evidence

Claims

Places

Events

Migration

Associates
```

---

## GraphRAG

```yaml
Graph Search

Vector Search

Hybrid Retrieval

Evidence Answers

Citation Chains
```

---

## FAN Analysis

```yaml
Witnesses

Godparents

Neighbours

Travel Companions
```

---

## Migration Analysis

```yaml
Passenger Lists

Settlement Research

Migration Corridors

Route Reconstruction
```

---

## Reporting

```yaml
Research Reports

Proof Arguments

Migration Reports

Timeline Reports

FAN Reports
```

---

## GEDCOM

```yaml
Import

Export

Validation

Repair

Deduplication
```

---

# Non-Functional Requirements

---

## Reliability

Target:

```yaml
99.5%
```

---

## Performance

Person Search:

```yaml
< 2 seconds
```

---

Graph Query:

```yaml
< 2 seconds
```

---

Research Planning:

```yaml
< 2 seconds
```

---

Evidence Query:

```yaml
< 1 second
```

---

Report Generation:

```yaml
< 30 seconds
```

---

## Scalability

Minimum Targets:

```yaml
100000 Persons

1000000 Evidence Records

1000000 Sources

10000000 Relationships
```

---

## Security

Required:

```yaml
Authentication

Authorization

Audit Logging

Encryption

Backup Strategy
```

---

# Repository Deliverables

The completed repository must contain:

```text
backend/

api/

graph/

graphrag/

mcp/

ocr/

evidence/

migration/

fan-club/

gedcom/

reports/

workers/

frontend/

tests/

docker/

config/

docs/

.github/
```

---

# Required Documentation

```text
SPEC.md

ARCHITECTURE.md

README.md

CHANGELOG.md

CONTRIBUTING.md
```

---

# ADR Requirements

Required:

```text
ADR-001 Technology Stack

ADR-002 Neo4j

ADR-003 Qdrant

ADR-004 MCP

ADR-005 GraphRAG

ADR-006 OCR

ADR-007 Evidence Model
```

---

# OpenAPI Deliverables

Repository must include:

```text
openapi.yaml

schemas/

examples/

responses/

paths/
```

---

# Neo4j Deliverables

Required:

```text
Migrations

Indexes

Constraints

Graph Queries

Examples
```

---

# MCP Deliverables

Required Connectors:

```yaml
FamilySearch

PARES

AGN

CEMLA

Geneteka

Szukaj

Geneanet
```

---

Every connector must provide:

```yaml
Search

Metadata

Evidence Objects

Provenance
```

---

# GraphRAG Deliverables

Required:

```yaml
Qdrant Integration

Embedding Pipeline

Chunking Pipeline

Evidence Retrieval

Citation Generation

Explainability
```

---

# OCR Deliverables

Required:

```yaml
Kraken

Tesseract

Language Detection

Entity Extraction
```

---

# Research Deliverables

Required:

```yaml
Planner

Task Generator

Session Tracking

Autonomous Workflow
```

---

# Report Deliverables

Required:

```yaml
Markdown

HTML

PDF

JSON
```

---

# Build Order

Mandatory implementation sequence:

---

Phase 0

```yaml
Repository Bootstrap
```

---

Phase 1

```yaml
Domain Model

Neo4j
```

---

Phase 2

```yaml
Evidence Engine
```

---

Phase 3

```yaml
GEDCOM
```

---

Phase 4

```yaml
MCP Framework
```

---

Phase 5

```yaml
Archive Connectors
```

---

Phase 6

```yaml
OCR
```

---

Phase 7

```yaml
FAN
```

---

Phase 8

```yaml
Migration
```

---

Phase 9

```yaml
GraphRAG
```

---

Phase 10

```yaml
Research Planner
```

---

Phase 11

```yaml
Reporting
```

---

Phase 12

```yaml
Production Hardening
```

---

# Quality Gates

Every module must pass:

```yaml
Unit Tests

Integration Tests

Contract Tests

Security Scans
```

---

# Minimum Coverage

```yaml
Models:
  90

Services:
  90

API:
  90

Evidence:
  90

MCP:
  85

OCR:
  80
```

---

# CI/CD Requirements

Required pipelines:

```yaml
Lint

Test

Security

Build

Release
```

Builds must fail when:

```yaml
Tests Fail

Schemas Invalid

Critical Vulnerabilities Found
```

---

# Human Review Requirements

Mandatory reviews:

```yaml
Identity Merges

Low Confidence OCR

Major Contradictions

DNA Parentage

Relationship Resolution
```

---

# Production Readiness Checklist

Required:

```yaml
Backup Tested

Monitoring Enabled

Logging Enabled

Audit Enabled

Security Scan Passed

Documentation Complete
```

---

# Research Success Criteria

Given:

```text
Person Name

Approximate Birth Year

Country
```

The platform shall:

1. Search Archives.

2. Retrieve Records.

3. Extract Entities.

4. Build Evidence.

5. Resolve Identities.

6. Construct Timelines.

7. Analyze FAN Networks.

8. Analyze Migration Paths.

9. Generate Hypotheses.

10. Evaluate Evidence.

11. Produce Conclusions.

12. Generate Reports.

13. Export GEDCOM.

14. Preserve Provenance.

---

# Explainability Requirements

Every conclusion must provide:

```yaml
Source

Evidence

Claim

Citation

Confidence

Reasoning
```

---

# Provenance Requirements

Every fact must be traceable:

```text
Archive

↓

Source

↓

Evidence

↓

Claim

↓

Conclusion
```

---

# Forbidden Behaviors

The system shall never:

```yaml
Invent Evidence

Invent Sources

Invent Citations

Delete Provenance

Auto Merge People

Hide Contradictions
```

---

# Definition of Complete

The implementation shall be considered complete when:

```yaml
All Sections Implemented

All APIs Operational

All Migrations Operational

All Connectors Operational

All Reports Functional

GraphRAG Operational

Documentation Complete

Tests Passing

Security Review Passed
```

---

# Definition of Success

Hermes Genealogy Pro v3 is successful when:

A researcher can begin with:

```text
Name

Approximate Date

Approximate Location
```

and produce:

```text
Evidence-Based Family Reconstruction
```

with:

```yaml
Source Citations

Proof Argument

Research Report

Timeline

Migration Analysis

FAN Analysis

GEDCOM Export
```

while maintaining:

```yaml
Provenance

Explainability

Auditability

Reproducibility
```

for every conclusion contained within the system.

---

# End of Specification

Sections:

```yaml
01 Product Vision

02 Repository Architecture

03 Neo4j Domain Model

04 MCP Connector Layer

05 Evidence Engine

06 GraphRAG

07 OCR and Paleography

08 GEDCOM

09 FAN Analysis

10 Migration and Identity

11 Research Planner

12 Reports and Deliverables

13 Security and Governance

14 APIs and Contracts

15 Implementation Roadmap

16 Frontend and UX

17 Multi-Agent Orchestration

18 DNA Genealogy

19 ETL and Ingestion

20 Final Requirements
```

This specification constitutes the authoritative implementation contract for Hermes Genealogy Pro v3.

