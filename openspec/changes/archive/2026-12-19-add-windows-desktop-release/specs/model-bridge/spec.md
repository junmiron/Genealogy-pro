# Spec Delta

## ADDED Requirements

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
