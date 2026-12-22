# Spec Delta

## MODIFIED Requirements

### Requirement: Cloud credentials are protected at rest

The cloud API key SHALL be stored outside the workspace database using the platform's per-user protection: encrypted with Windows DPAPI on Windows, and on Linux in a file readable only by the current user (mode `0600`) under the per-user app folder. On Windows it MUST NOT be written in plain text to any file the app creates or to the workspace database; on Linux it MUST NOT appear in `settings.json`, logs, API responses or the workspace database.

#### Scenario: Key is not stored in plain text

- **WHEN** the key is saved on Windows and the settings files are inspected as text
- **THEN** the plain key appears in none of them and the database does not contain it

#### Scenario: Key is usable after restart

- **WHEN** the app restarts as the same user
- **THEN** the saved key is read for the cloud backend without asking again

#### Scenario: Linux key file is readable only by its owner

- **WHEN** the key is saved on Linux
- **THEN** `secrets.bin` exists under the per-user app folder with mode `0600`, and settings, logs and the database do not contain the key

### Requirement: Hardware detection reports usable GPU memory

Before recommending a model the system SHALL detect usable inference hardware: NVIDIA total and free VRAM from the driver (`nvidia-smi`) when present, otherwise on Windows the engine's device listing and on Linux the `/sys/class/drm` VRAM attributes for AMD or Intel cards, plus system RAM. It MUST NOT report integrated-GPU shared memory as dedicated VRAM and MUST NOT treat a machine without a usable GPU as an error.

#### Scenario: Discrete NVIDIA GPU with an iGPU present

- **WHEN** the machine has an NVIDIA card and an integrated GPU
- **THEN** the detected usable VRAM is the NVIDIA card's reported memory and the integrated GPU's shared figure is ignored

#### Scenario: No usable GPU

- **WHEN** no discrete GPU or driver is found
- **THEN** detection succeeds with no GPU memory and a CPU-capable state

#### Scenario: Driver absent from PATH

- **WHEN** `nvidia-smi` is not on `PATH` but the driver is installed in its standard location
- **THEN** detection still finds the NVIDIA card's VRAM

#### Scenario: Linux AMD card reports sysfs VRAM

- **WHEN** a Linux machine has no `nvidia-smi` and an AMD card exposes `mem_info_vram_total`
- **THEN** detection reports that card's VRAM as usable memory

### Requirement: The managed runtime is a pinned, verified engine build

The managed local engine SHALL be a pinned llama.cpp release verified by SHA-256, installing only the backend the detected hardware can use: CUDA for supported NVIDIA GPUs, Vulkan for other supported discrete GPUs, or CPU when no GPU is usable. Each platform SHALL use pinned archives for the same release (Windows zip archives and Linux `tar.gz` archives) and MUST NOT download a runtime for another backend automatically.

#### Scenario: NVIDIA GPU selects the CUDA build

- **WHEN** hardware detection finds a supported NVIDIA GPU and driver
- **THEN** only the CUDA engine build is downloaded and verified

#### Scenario: Other GPU selects the Vulkan build

- **WHEN** hardware detection finds a supported non-NVIDIA GPU
- **THEN** only the Vulkan engine build is downloaded and verified

#### Scenario: No GPU selects the CPU build

- **WHEN** no usable GPU is detected
- **THEN** the CPU engine build is downloaded and verified

#### Scenario: Linux extracts the server, CLI and shared libraries

- **WHEN** a Linux runtime archive is extracted
- **THEN** the runtime folder contains executable `llama-server` and `llama-cli` binaries and the required `lib*.so*` libraries, and the installed executable lookup finds `llama-server`

#### Scenario: Unverified runtime is not run

- **WHEN** the engine archive or binary fails SHA-256 verification
- **THEN** it is not executed and the failure is reported
