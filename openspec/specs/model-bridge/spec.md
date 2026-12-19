# Spec Delta

## Purpose

Talks to whichever local model server is running, behind one provider-neutral client, and keeps the model on the proposing side of the line: capability probing, bounded requests, citation checks, and a read-only door to the database.

## Requirements

### Requirement: One provider-neutral client behind a registry

The system SHALL serve every AI call through a single OpenAI-compatible client resolved from a backend registry. No module outside the registry MUST branch on a provider name, each backend MUST read only its own address setting, and an unknown backend name MUST fail as a typo naming the valid choices.

#### Scenario: An unknown backend names the valid choices

- **WHEN** a caller selects a backend id that is not registered
- **THEN** the request fails with the registered ids in the message

#### Scenario: A backend reads only its own address

- **WHEN** the Strata backend is resolved
- **THEN** its address comes from the Strata setting and the LM Studio setting is never consulted

### Requirement: Preflight reports what the loaded server can actually do

The system SHALL probe the selected server and report reachability, the loaded model, its context length, whether vision is available and whether embeddings work. An unreachable server MUST be reported as a state rather than raised as an error, a capability-blind server MUST NOT be described as vision-capable, and the probe MUST NOT write to the database.

#### Scenario: A server with no model loaded is reported as off

- **WHEN** preflight reaches a server that has no model loaded
- **THEN** the report says the AI layer is off and names the reason

#### Scenario: Preflight leaves the database untouched

- **WHEN** preflight runs against a workspace database
- **THEN** no row is written and no table changes

### Requirement: The AI layer cannot write conclusions

The system SHALL give the AI layer only read-only database access, so model output cannot become a claim, a status or a person without passing the human review queue.

#### Scenario: A model answer cannot become a claim directly

- **WHEN** AI output is produced for a document
- **THEN** it lands outside the conclusion tables, awaiting review, and any attempt to write through the AI layer's connection fails inside the database

### Requirement: No fabricated citations

The system SHALL validate generated text against the identifiers and values supplied in its input package, and MUST refuse output that names a record, person, place or date the package never contained.

#### Scenario: A draft citing an unknown document is refused

- **WHEN** a draft names a document that the evidence package did not supply
- **THEN** the draft is refused rather than shown

#### Scenario: A conclusion is not called proven by the model

- **WHEN** a draft describes an unproven conclusion as proven
- **THEN** the draft is refused

### Requirement: One request in flight, cancellable, bounded

The system SHALL allow one chat request per loaded model slot and MUST abandon a cancelled run without producing a result. A run cancelled before the request MUST NOT reach the model.

#### Scenario: A run cancelled before the request never reaches the model

- **WHEN** a draft is cancelled before the transport is called
- **THEN** the model is never asked

#### Scenario: A half-finished answer is discarded

- **WHEN** a run is cancelled while the model is answering
- **THEN** no draft is returned

### Requirement: Token budgeting truncates explicitly

The system SHALL size every request to the loaded model's context and MUST truncate by an explicit priority order that returns the list of omitted evidence instead of dropping it silently. The conclusion under argument MUST NOT be the first item dropped.

#### Scenario: A small window names what it dropped

- **WHEN** the evidence package exceeds the model's window
- **THEN** the answer carries the list of omitted evidence and the conclusion itself survives

### Requirement: Deterministic where possible, AI-optional always

The system SHALL run extraction and drafting at temperature zero and MUST record the prompt and model id with each result, so a conclusion can be reproduced or re-run after a model change. Every AI feature MUST have a deterministic surface that works with the model server off.

#### Scenario: Drafting at any other temperature is refused

- **WHEN** a draft is requested with a non-zero temperature
- **THEN** the request is refused

#### Scenario: The app works with the bridge off

- **WHEN** the model server is unreachable
- **THEN** every deterministic surface still runs and the AI surfaces state what is off

### Requirement: Preflight falls back to context reported by the model listing

Preflight SHALL use a positive integer context length stated by the `/v1/models` entry (`meta.n_ctx` wins over `context_length`) when `/api/engine` does not report one. A context length from `/api/engine` SHALL take precedence over the listing only when the answer states `engine.running` as the boolean `true`. When no source states a length, the report SHALL keep the context unknown and say so.

#### Scenario: Listing supplies the context the engine endpoint does not report

- **WHEN** `/api/engine` is unreachable and the `/v1/models` entry reports `context_length: 262144`
- **THEN** preflight reports that model with context length 262144 and the token budget is sized from 262144 tokens

#### Scenario: Listing meta reports the context through n_ctx

- **WHEN** `/api/engine` is unreachable and the `/v1/models` entry reports `meta: {"n_ctx": 131072}` with no `context_length`
- **THEN** preflight reports the model with context length 131072

#### Scenario: Engine context wins over the listing

- **WHEN** `/api/engine` reports `engine.running: true` and `ctx.length` 32768, and the `/v1/models` entry reports `context_length: 262144`
- **THEN** preflight reports the model with context length 32768

#### Scenario: Neither source states a context length

- **WHEN** `/api/engine` is unreachable and the `/v1/models` entry has no context field
- **THEN** preflight reports context length unknown and keeps the note naming `/api/engine`

### Requirement: A refused extraction is retried once with the refusal as feedback

When an extraction answer is refused because a value is absent from its citation package, the system SHALL retry the extraction once, telling the model which values were refused and that every value must be one contiguous span copied verbatim from the transcript. The retry MUST NOT weaken the check: a value absent from the package MUST still be refused, and a second refusal MUST be reported as a refusal with nothing queued.

#### Scenario: The retry corrects the answer

- **WHEN** the first extraction names a person the package does not contain and the retry quotes only contiguous spans
- **THEN** the retry's record is accepted

#### Scenario: A second refusal still refuses the page

- **WHEN** the retry also names a value the package does not contain
- **THEN** the page is refused and nothing is queued

### Requirement: A context length is a stated positive integer

The system SHALL read a context length only from a positive integer that is not a boolean, from any backend or endpoint, and MUST report no context when the server states anything else. String settings documented by one endpoint (such as the engine's `128K`) MAY still be parsed by that endpoint.

#### Scenario: A boolean is not a context length

- **WHEN** a model listing or the engine config states `true` for a context field
- **THEN** preflight reports no context from that field

### Requirement: A pending engine context is not trusted over the listing

When `/api/engine` states a context length but does not state `engine.running` as the boolean `true`, the length is a pending setting that may exceed the loaded window. Preflight SHALL then use the listing's `meta.n_ctx` when stated; otherwise the smaller of the engine value and the listing's `context_length` when both are stated; otherwise the engine value alone, with a note that it is unconfirmed.

#### Scenario: A pending engine value larger than the listing is not used

- **WHEN** `/api/engine` reports `engine.running: false` and `ctx.length` 131072, and the `/v1/models` entry reports `context_length: 32768`
- **THEN** preflight reports the model with context length 32768

#### Scenario: A pending engine value smaller than the listing is kept

- **WHEN** `/api/engine` reports `engine.running: false` and `ctx.length` 32768, and the `/v1/models` entry reports `context_length: 262144`
- **THEN** preflight reports the model with context length 32768

#### Scenario: The listing's runtime window beats a pending engine value

- **WHEN** `/api/engine` reports `engine.running: false` and `ctx.length` 131072, and the `/v1/models` entry reports `meta: {"n_ctx": 65536}`
- **THEN** preflight reports the model with context length 65536

#### Scenario: Only a pending engine value is stated

- **WHEN** `/api/engine` reports `engine.running: false` and `ctx.length` 131072, and the `/v1/models` entry states no context
- **THEN** preflight reports the model with context length 131072 and the note says the value is unconfirmed

#### Scenario: An engine answer without a running flag is not confirmed

- **WHEN** `/api/engine` reports `ctx.length` 131072 with no `engine.running` and the `/v1/models` entry reports `context_length: 32768`
- **THEN** preflight reports the model with context length 32768

### Requirement: A generic OpenAI-compatible server is a registered backend

The system SHALL register a backend for any OpenAI-compatible server that reads the model listing, demonstrates vision with the probe image and probes embeddings, without requiring a vendor-specific endpoint. Its address MUST come from its own setting.

#### Scenario: A gateway without a native engine endpoint is usable

- **WHEN** the `openai` backend points at a server that serves `/v1/models`, chat and embeddings but no `/api/engine`
- **THEN** preflight reports the listed model with the context the listing states and the capabilities the server demonstrated

### Requirement: A cloud backend is registered for a user-configured provider

The system SHALL register a `cloud` backend that reads its base URL, model and API key from per-user settings, sends the key only as a bearer authorization header to that configured host, and MUST NOT return the key from any API, reveal it after entry or write it to logs or error text. A non-loopback URL MUST use HTTPS.

#### Scenario: Cloud provider serves AI calls

- **WHEN** the user configures a cloud base URL, model and key and requests a draft
- **THEN** the request goes to that host with the model and a bearer header

#### Scenario: The key is never echoed

- **WHEN** the status endpoint, logs or an error report the cloud backend
- **THEN** the API key does not appear in the response, log line or message

#### Scenario: Remote plain HTTP is rejected

- **WHEN** the cloud base URL is `http://` on a non-loopback host
- **THEN** saving or using it fails with a message naming HTTPS

#### Scenario: An unreachable cloud provider is off, not an error

- **WHEN** the cloud host does not answer preflight
- **THEN** preflight reports AI off with the reason and deterministic surfaces still run

### Requirement: Cloud credentials are protected at rest

The cloud API key SHALL be stored encrypted with the operating system's per-user protection (Windows DPAPI) outside the workspace database, and MUST NOT be written in plain text to any file the app creates or to the workspace database.

#### Scenario: Key is not stored in plain text

- **WHEN** the key is saved and the settings files are inspected as text
- **THEN** the plain key appears in none of them and the database does not contain it

#### Scenario: Key is usable after restart

- **WHEN** the app restarts as the same Windows user
- **THEN** the saved key is decrypted for the cloud backend without asking again

### Requirement: Hardware detection reports usable GPU memory

Before recommending a model the system SHALL detect usable inference hardware: NVIDIA total and free VRAM from the driver (`nvidia-smi`) when present, otherwise the engine's device listing, and system RAM. It MUST NOT report integrated-GPU shared memory as dedicated VRAM and MUST NOT treat a machine without a usable GPU as an error.

#### Scenario: Discrete NVIDIA GPU with an iGPU present

- **WHEN** the machine has an NVIDIA card and an integrated GPU
- **THEN** the detected usable VRAM is the NVIDIA card's reported memory and the integrated GPU's shared figure is ignored

#### Scenario: No usable GPU

- **WHEN** no discrete GPU or driver is found
- **THEN** detection succeeds with no GPU memory and a CPU-capable state

#### Scenario: Driver absent from PATH

- **WHEN** `nvidia-smi` is not on `PATH` but the driver is installed in its standard location
- **THEN** detection still finds the NVIDIA card's VRAM

### Requirement: The model catalog contains only Qwen and Gemma vision models

The catalog SHALL list only Qwen and Gemma vision-capable GGUF entries, each pinning repository, revision, file names, exact byte sizes and SHA-256 checksums, its licence and download size including the vision projector. It MUST NOT offer a model outside those families, and each entry MUST state its licence before download.

#### Scenario: Catalog entries are pinned

- **WHEN** the catalog is read
- **THEN** every entry names its Qwen or Gemma family, repository, revision, files, sizes, SHA-256 and licence

#### Scenario: Non-listed model is refused

- **WHEN** a download is requested for a repo or model id that is not a catalog entry
- **THEN** the request is refused and nothing is downloaded

### Requirement: A hardware tier recommends a fitting model

The wizard SHALL recommend at most one default model and optional alternatives from the catalog for the detected usable VRAM, choosing an entry whose weights, projector and bounded context fit with headroom. Below the smallest tier, or with no usable GPU, it MUST NOT recommend a default download and MAY list a CPU-capable model only as an explicit opt-in.

#### Scenario: A 6 GB card gets the 4B tier

- **WHEN** usable VRAM is about 6 GB
- **THEN** the recommended default is a 4B-class Gemma or Qwen vision model sized to fit

#### Scenario: A 12 GB card gets the 12B class

- **WHEN** usable VRAM is about 12 GB
- **THEN** a 12B-class Gemma or an 8B-class Qwen is recommended and a 27B-class model is not offered as fitting

#### Scenario: A 24 GB or larger card gets the large tier

- **WHEN** usable VRAM is 24 GB or more
- **THEN** the 27B/30B-A3B class is the default and the larger 32B class is an explicit alternative only when it fits

#### Scenario: Below the smallest tier no default is offered

- **WHEN** usable VRAM is below the smallest tier or no GPU is usable
- **THEN** no model is recommended by default and a CPU option requires explicit selection

### Requirement: Downloads require consent, verify checksums and resume

A model or runtime download SHALL start only after the user confirms the entry, its total size and its licence. Transfers SHALL stage to a partial file in the per-user cache, resume interrupted transfers when the source supports ranges, be cancellable, verify the SHA-256 of every file before use, and MUST NOT replace or delete a previously usable model or runtime when a download or verification fails.

#### Scenario: Successful download becomes ready

- **WHEN** the user confirms a model and the files complete with matching SHA-256
- **THEN** the entry is marked ready with its local files and the partial files are gone

#### Scenario: Checksum mismatch is discarded

- **WHEN** a downloaded file's SHA-256 does not match the catalog
- **THEN** the file is discarded, the failure names the file, and no model is marked ready

#### Scenario: Interrupted download resumes

- **WHEN** a transfer is interrupted and the user resumes
- **THEN** it continues from the bytes already staged rather than restarting

#### Scenario: Cancel stops the transfer

- **WHEN** the user cancels a running download
- **THEN** the transfer stops promptly and no new model is marked ready

### Requirement: The managed runtime is a pinned, verified engine build

The managed local engine SHALL be a pinned llama.cpp release verified by SHA-256, installing only the backend the detected hardware can use: CUDA for supported NVIDIA GPUs, Vulkan for other supported discrete GPUs, or CPU when no GPU is usable. Downloading a runtime for another backend is not automatic.

#### Scenario: NVIDIA GPU selects the CUDA build

- **WHEN** hardware detection finds a supported NVIDIA GPU and driver
- **THEN** only the CUDA engine build is downloaded and verified

#### Scenario: Other GPU selects the Vulkan build

- **WHEN** hardware detection finds a supported non-NVIDIA GPU
- **THEN** only the Vulkan engine build is downloaded and verified

#### Scenario: No GPU selects the CPU build

- **WHEN** no usable GPU is detected
- **THEN** the CPU engine build is downloaded and verified

#### Scenario: Unverified runtime is not run

- **WHEN** the engine archive or binary fails SHA-256 verification
- **THEN** it is not executed and the failure is reported

### Requirement: The app supervises one local model server

The app SHALL run the managed engine as one `llama-server` child process bound to `127.0.0.1`, passing a per-launch API key, the selected model and its vision projector, a context size within the tier's budget, and a device selection for the installed build. It MUST NOT listen on a non-loopback address, MUST report the runtime as a registered local backend to preflight, and MUST stop the child when the app exits.

#### Scenario: Local AI starts from the wizard

- **WHEN** the user confirms the recommended model and the download finishes
- **THEN** the server starts on loopback with the chosen model and projector, and preflight reports the model and its context

#### Scenario: Vision is available locally

- **WHEN** preflight probes the managed server
- **THEN** it reports the loaded model with the context it states and vision capability confirmed by the probe image

#### Scenario: Server requires the launch key

- **WHEN** a request is made to the managed server without the per-launch key
- **THEN** the server refuses it

#### Scenario: Closing the app stops the server

- **WHEN** the desktop app exits
- **THEN** the `llama-server` child process is terminated and its port is released

#### Scenario: A leftover process is not reused blindly

- **WHEN** the app starts while an unknown process holds the intended port or uses an unrecognized launch key
- **THEN** the app does not treat it as its managed server and chooses another loopback port

### Requirement: Runtime failures are visible and never disable the workspace

A managed runtime or model that fails to install, start, load or answer (including running out of memory) SHALL be reported with a plain reason and a recovery action, MUST leave deterministic workspace surfaces available, and MUST NOT silently switch to a different model or provider.

#### Scenario: Model does not fit and fails to load

- **WHEN** the server exits reporting out-of-memory during load
- **THEN** the app reports the failure with guidance to pick a smaller model and the workspace stays usable

#### Scenario: A failed start is not retried forever

- **WHEN** the managed server exits on startup
- **THEN** the app retries at most once and then reports the last error as a state

### Requirement: Local runtime state is observable without writing conclusions

The system SHALL expose the managed runtime's state (not installed, downloading with progress, starting, ready with model and context, stopped, failed with reason) through the API and settings screen, and MUST NOT write model output or runtime events into the workspace database.

#### Scenario: Download progress is readable

- **WHEN** a model download is in progress
- **THEN** status reports the entry, bytes received, total bytes and state

#### Scenario: Status reads do not touch the database

- **WHEN** the setup screen polls runtime state
- **THEN** no workspace table changes
