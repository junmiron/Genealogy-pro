"""The curated Qwen/Gemma vision model catalog and fit rules.

Only GGUF entries from the Qwen and Gemma families are listed. Each pins its repository,
revision, exact byte sizes and LFS SHA-256 checksums, licence and the vision projector. File
metadata was read from the Hugging Face tree API on 2026-12-18 against the revisions below.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

GIB: Final[int] = 1024**3
FIT_MARGIN_BYTES: Final[int] = GIB
SMALLEST_GPU_TIER_BYTES: Final[int] = 6 * GIB

QWEN_LICENSE_NAME: Final[str] = "Apache License 2.0"
QWEN_LICENSE_URL: Final[str] = "https://www.apache.org/licenses/LICENSE-2.0"
GEMMA_LICENSE_NAME: Final[str] = "Gemma Terms of Use"
GEMMA_LICENSE_URL: Final[str] = "https://ai.google.dev/gemma/terms"


class CatalogError(LookupError):
    """A model id outside the Qwen/Gemma catalog was requested."""


@dataclass(frozen=True, slots=True)
class CatalogFile:
    """One downloadable file with its pinned size and SHA-256."""

    name: str
    role: str  # "weights" | "mmproj"
    size_bytes: int
    sha256: str


@dataclass(frozen=True, slots=True)
class ModelEntry:
    """A pinned vision-capable Qwen/Gemma GGUF model."""

    id: str
    family: str
    display_name: str
    repo: str
    revision: str
    files: tuple[CatalogFile, ...]
    license_name: str
    license_url: str
    context: int
    rank: int
    kv_bytes_per_token: int
    cpu_opt_in: bool = False

    @property
    def weights_bytes(self) -> int:
        return sum(item.size_bytes for item in self.files if item.role == "weights")

    @property
    def projector_bytes(self) -> int:
        return sum(item.size_bytes for item in self.files if item.role == "mmproj")

    @property
    def total_bytes(self) -> int:
        return sum(item.size_bytes for item in self.files)

    def download_url(self, item: CatalogFile) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{item.name}"

    def required_vram_bytes(self, context: int | None = None) -> int:
        tokens = self.context if context is None else context
        return (
            self.weights_bytes
            + self.projector_bytes
            + tokens * self.kv_bytes_per_token
            + FIT_MARGIN_BYTES
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "family": self.family,
            "display_name": self.display_name,
            "repo": self.repo,
            "revision": self.revision,
            "license": self.license_name,
            "license_url": self.license_url,
            "context": self.context,
            "total_bytes": self.total_bytes,
            "files": [
                {"name": item.name, "role": item.role, "size_bytes": item.size_bytes}
                for item in self.files
            ],
        }


CATALOG: Final[dict[str, ModelEntry]] = {
    entry.id: entry
    for entry in (
        ModelEntry(
            id="gemma-3-4b-it",
            family="gemma",
            display_name="Gemma 3 4B IT",
            repo="ggml-org/gemma-3-4b-it-GGUF",
            revision="d0976223747697cb51e056d85c532013931fe52e",
            files=(
                CatalogFile(
                    "gemma-3-4b-it-Q4_K_M.gguf",
                    "weights",
                    2489757856,
                    "882e8d2db44dc554fb0ea5077cb7e4bc49e7342a1f0da57901c0802ea21a0863",
                ),
                CatalogFile(
                    "mmproj-model-f16.gguf",
                    "mmproj",
                    851251104,
                    "8c0fb064b019a6972856aaae2c7e4792858af3ca4561be2dbf649123ba6c40cb",
                ),
            ),
            license_name=GEMMA_LICENSE_NAME,
            license_url=GEMMA_LICENSE_URL,
            context=8192,
            rank=10,
            kv_bytes_per_token=140_000,
            cpu_opt_in=True,
        ),
        ModelEntry(
            id="qwen3-vl-4b-instruct",
            family="qwen",
            display_name="Qwen3-VL 4B Instruct",
            repo="unsloth/Qwen3-VL-4B-Instruct-GGUF",
            revision="00c00da0690c4b14b5539b02c4ea5d7c9102b35e",
            files=(
                CatalogFile(
                    "Qwen3-VL-4B-Instruct-Q4_K_M.gguf",
                    "weights",
                    2497282336,
                    "d4dcd426bfba75752a312b266b80fec8136fbaca13c62d93b7ac41fa67f0492b",
                ),
                CatalogFile(
                    "mmproj-F16.gguf",
                    "mmproj",
                    836180640,
                    "1b9f4e92f0fbda14d7d7b58baed86039b8a980fe503d9d6a9393f25c0028f1fc",
                ),
            ),
            license_name=QWEN_LICENSE_NAME,
            license_url=QWEN_LICENSE_URL,
            context=8192,
            rank=9,
            kv_bytes_per_token=150_000,
        ),
        ModelEntry(
            id="qwen3-vl-8b-instruct",
            family="qwen",
            display_name="Qwen3-VL 8B Instruct",
            repo="unsloth/Qwen3-VL-8B-Instruct-GGUF",
            revision="b93a7ee713758252c555be4210c00540df954dc2",
            files=(
                CatalogFile(
                    "Qwen3-VL-8B-Instruct-Q4_K_M.gguf",
                    "weights",
                    5027785568,
                    "108e7ff92b78eefd3db4741885104acba514255c11b617d3c7b197a5f46efe89",
                ),
                CatalogFile(
                    "mmproj-F16.gguf",
                    "mmproj",
                    1159030336,
                    "d406d03ebabefdef86a2c86bf0c1b65f9e046f7a81c218f25de4931b46a07fc4",
                ),
            ),
            license_name=QWEN_LICENSE_NAME,
            license_url=QWEN_LICENSE_URL,
            context=8192,
            rank=20,
            kv_bytes_per_token=180_000,
        ),
        ModelEntry(
            id="gemma-3-12b-it",
            family="gemma",
            display_name="Gemma 3 12B IT",
            repo="ggml-org/gemma-3-12b-it-GGUF",
            revision="ec0cbabd8dbff316f659876a50202295c3c4a314",
            files=(
                CatalogFile(
                    "gemma-3-12b-it-Q4_K_M.gguf",
                    "weights",
                    7300574976,
                    "7bb69bff3f48a7b642355d64a90e481182a7794707b3133890646b1efa778ff5",
                ),
                CatalogFile(
                    "mmproj-model-f16.gguf",
                    "mmproj",
                    854200224,
                    "30c02d056410848227001830866e0a269fcc28aaf8ca971bded494003de9f5a5",
                ),
            ),
            license_name=GEMMA_LICENSE_NAME,
            license_url=GEMMA_LICENSE_URL,
            context=16384,
            rank=30,
            kv_bytes_per_token=196_608,
        ),
        ModelEntry(
            id="gemma-3-27b-it",
            family="gemma",
            display_name="Gemma 3 27B IT",
            repo="ggml-org/gemma-3-27b-it-GGUF",
            revision="f94c25afed0072339c5fa3b705a7b4222afe5f62",
            files=(
                CatalogFile(
                    "gemma-3-27b-it-Q4_K_M.gguf",
                    "weights",
                    16546404736,
                    "edc9aff4d811a285b9157618130b08688b0768d94ee5355b02dc0cb713012e15",
                ),
                CatalogFile(
                    "mmproj-model-f16.gguf",
                    "mmproj",
                    857739168,
                    "54cb61c842fe49ac3c89bc1a614a2778163eb49f3dec2b90ff688b4c0392cb48",
                ),
            ),
            license_name=GEMMA_LICENSE_NAME,
            license_url=GEMMA_LICENSE_URL,
            context=16384,
            rank=45,
            kv_bytes_per_token=300_000,
        ),
        ModelEntry(
            id="qwen3-vl-30b-a3b-instruct",
            family="qwen",
            display_name="Qwen3-VL 30B-A3B Instruct",
            repo="unsloth/Qwen3-VL-30B-A3B-Instruct-GGUF",
            revision="0af19e7479857aa7f3246466a4ad16c7e7299639",
            files=(
                CatalogFile(
                    "Qwen3-VL-30B-A3B-Instruct-Q4_K_M.gguf",
                    "weights",
                    18556688096,
                    "7ea0a652b4bda1c1911a93a79a7cd98b92011dfea078e87328285294b2b4ab44",
                ),
                CatalogFile(
                    "mmproj-F16.gguf",
                    "mmproj",
                    1083500224,
                    "9f248089357599a08a23af40cb5ce0030de14a2e119b7ef57f66cb339bd20819",
                ),
            ),
            license_name=QWEN_LICENSE_NAME,
            license_url=QWEN_LICENSE_URL,
            context=16384,
            rank=50,
            kv_bytes_per_token=170_000,
        ),
        ModelEntry(
            id="qwen3-vl-32b-instruct",
            family="qwen",
            display_name="Qwen3-VL 32B Instruct",
            repo="unsloth/Qwen3-VL-32B-Instruct-GGUF",
            revision="b9262a359f54dead8e2609f6146e2fc3398fd0d9",
            files=(
                CatalogFile(
                    "Qwen3-VL-32B-Instruct-Q4_K_M.gguf",
                    "weights",
                    19762151200,
                    "92d605566f8661b296251c535ed028ecf81c32e14e06948a3d8bef829e96a804",
                ),
                CatalogFile(
                    "mmproj-F16.gguf",
                    "mmproj",
                    1196795552,
                    "dde7e407cf72e601455976c2d0daa960d16ee34ba3f0c78718c881d8cd8c1052",
                ),
            ),
            license_name=QWEN_LICENSE_NAME,
            license_url=QWEN_LICENSE_URL,
            context=16384,
            rank=40,
            kv_bytes_per_token=500_000,
        ),
    )
}


@dataclass(frozen=True, slots=True)
class Recommendation:
    """What the wizard recommends for one detected amount of dedicated VRAM."""

    default: ModelEntry | None
    alternatives: tuple[ModelEntry, ...]
    cpu_opt_in: ModelEntry | None
    reason: str | None = None
    context: int = 8192
    cpu_opt_in_context: int = 4096

    def to_dict(self) -> dict[str, object]:
        return {
            "default": self.default.id if self.default is not None else None,
            "alternatives": [entry.id for entry in self.alternatives],
            "cpu_opt_in": self.cpu_opt_in.id if self.cpu_opt_in is not None else None,
            "context": self.context,
            "cpu_opt_in_context": self.cpu_opt_in_context,
            "reason": self.reason,
        }


def get_entry(entry_id: str) -> ModelEntry:
    """Return one catalog entry or refuse an id outside the Qwen/Gemma list."""
    entry = CATALOG.get(entry_id)
    if entry is None:
        valid = ", ".join(sorted(CATALOG))
        raise CatalogError(f"unknown model {entry_id!r}; choose one of: {valid}")
    return entry


def fits(entry: ModelEntry, usable_vram_bytes: int, context: int | None = None) -> bool:
    """Whether weights, projector, KV cache at the entry's context and a 1 GiB margin fit."""
    if usable_vram_bytes <= 0:
        return False
    return entry.required_vram_bytes(context) <= usable_vram_bytes


def recommend(usable_vram_bytes: int) -> Recommendation:
    """Pick at most one default and fitting alternatives for the detected VRAM."""
    cpu_opt_in = CATALOG["gemma-3-4b-it"]
    if usable_vram_bytes < SMALLEST_GPU_TIER_BYTES:
        return Recommendation(
            default=None,
            alternatives=(),
            cpu_opt_in=cpu_opt_in,
            reason="no default model fits below 6 GB of dedicated VRAM or without a usable GPU",
            context=4096,
        )
    # Keep each VRAM band in its advertised class even when a larger entry's raw fit
    # arithmetic would squeeze under the next boundary (D7: 12-<24 GB stays at 12B).
    if usable_vram_bytes < 9 * GIB:
        max_rank = 10
    elif usable_vram_bytes < 12 * GIB:
        max_rank = 20
    elif usable_vram_bytes < 24 * GIB:
        max_rank = 30
    else:
        max_rank = None
    ranked = sorted(CATALOG.values(), key=lambda entry: entry.rank, reverse=True)
    eligible = tuple(
        entry
        for entry in ranked
        if (max_rank is None or entry.rank <= max_rank) and fits(entry, usable_vram_bytes)
    )
    if not eligible:
        return Recommendation(
            default=None,
            alternatives=(),
            cpu_opt_in=cpu_opt_in,
            reason="no catalog model fits the detected dedicated VRAM",
            context=4096,
        )
    return Recommendation(
        default=eligible[0],
        alternatives=eligible[1:],
        cpu_opt_in=None,
        context=eligible[0].context,
    )
