"""Hardware detection: nvidia-smi first, device listing second, shared iGPU memory ignored."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Any

from genealogy_pro.ai.local_runtime.hardware import (
    Hardware,
    detect_hardware,
    find_nvidia_smi,
    parse_cuda_version,
    parse_display_adapters,
    parse_list_devices,
    parse_nvidia_smi_devices,
)

NVIDIA_QUERY = "NVIDIA GeForce RTX 5090, 32579, 30991, 617.14\n"
NVIDIA_HEADER = "| NVIDIA-SMI 617.14  Driver Version: 617.14  CUDA Version: 13.0 |\n"
VULKAN_LISTING = (
    "Vulkan0: NVIDIA GeForce RTX 5090 (32187 MiB, 31419 MiB free)\n"
    "Vulkan1: AMD Radeon(TM) Graphics (104784 MiB, 99545 MiB free)\n"
)
AMD_LISTING = (
    "Vulkan0: AMD Radeon RX 7900 XTX (24576 MiB, 23000 MiB free)\n"
    "Vulkan1: AMD Radeon(TM) Graphics (104784 MiB, 99545 MiB free)\n"
)
AMD_ADAPTERS = (
    '[{"Name":"AMD Radeon RX 7900 XTX","AdapterCompatibility":"Advanced Micro Devices"}]\n'
)


@dataclass
class _Result:
    stdout: str
    returncode: int = 0


def _runner(responses: dict[str, _Result | Exception]) -> Any:
    def run(argv: list[str], **_kwargs: Any) -> _Result:
        joined = " ".join(argv)
        for marker, response in responses.items():
            if marker in joined:
                if isinstance(response, Exception):
                    raise response
                return response
        return _Result("", 1)

    return run


def test_nvidia_query_parses_vram_and_cuda_capability() -> None:
    gpus = parse_nvidia_smi_devices(NVIDIA_QUERY)
    assert len(gpus) == 1
    assert gpus[0].name == "NVIDIA GeForce RTX 5090"
    assert gpus[0].dedicated_vram_bytes == 32579 * 1024 * 1024
    assert gpus[0].free_vram_bytes == 30991 * 1024 * 1024
    assert gpus[0].driver_version == "617.14"
    assert parse_cuda_version(NVIDIA_HEADER) == (13, 0)


def test_nvidia_path_is_found_without_path_entry() -> None:
    found = find_nvidia_smi(
        which=lambda _name: None,
        platform_name="win32",
        exists=lambda candidate: candidate.endswith("System32\\nvidia-smi.exe"),
    )
    assert found == r"C:\Windows\System32\nvidia-smi.exe"


def test_nvidia_card_is_used_and_the_igpu_is_not_counted() -> None:
    runner = _runner(
        {
            "--query-gpu": _Result(NVIDIA_QUERY),
            "nvidia-smi": _Result(NVIDIA_HEADER),
        }
    )
    result = detect_hardware(
        runner=runner,
        which=lambda _name: "nvidia-smi",
        platform_name="win32",
    )
    assert result.usable_gpu is not None
    assert result.usable_gpu.vendor == "nvidia"
    assert result.usable_gpu.cuda_major == 13
    assert result.usable_vram_bytes == 32579 * 1024 * 1024
    assert len(result.gpus) == 1


def test_vulkan_listing_flags_integrated_shared_memory_devices() -> None:
    devices = parse_list_devices(VULKAN_LISTING)
    assert [device.api for device in devices] == ["Vulkan", "Vulkan"]
    assert devices[0].name == "NVIDIA GeForce RTX 5090"
    assert devices[0].shared is False
    assert devices[1].name == "AMD Radeon(TM) Graphics"
    assert devices[1].shared is True


def test_non_nvidia_discrete_gpu_is_probed_through_the_engine_listing() -> None:
    ad_result = _Result(AMD_ADAPTERS)
    runner = _runner({"Win32_VideoController": ad_result})
    calls: list[bool] = []

    def listing() -> str | None:
        calls.append(True)
        return AMD_LISTING

    result = detect_hardware(
        runner=runner,
        which=lambda _name: None,
        platform_name="win32",
        exists=lambda _candidate: False,
        vulkan_listing=listing,
    )
    assert calls == [True]
    assert result.usable_gpu is not None
    assert result.usable_gpu.name == "AMD Radeon RX 7900 XTX"
    assert result.usable_gpu.vendor == "amd"
    assert result.usable_gpu.dedicated_vram_bytes == 24576 * 1024 * 1024
    assert result.usable_gpu.source == "engine-list-devices:vulkan"


def test_integrated_adapter_only_is_a_cpu_state() -> None:
    adapters = '[{"Name":"AMD Radeon(TM) Graphics","AdapterCompatibility":"AMD"}]\n'
    runner = _runner({"Win32_VideoController": _Result(adapters)})
    called = False

    def listing() -> str | None:
        nonlocal called
        called = True
        return AMD_LISTING

    result = detect_hardware(
        runner=runner,
        which=lambda _name: None,
        platform_name="win32",
        exists=lambda _candidate: False,
        vulkan_listing=listing,
    )
    assert isinstance(result, Hardware)
    assert result.gpus == ()
    assert result.usable_vram_bytes == 0
    assert called is False


def test_detection_never_raises_when_probes_fail() -> None:
    def exploding(argv: list[str], **_kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(argv, 1.0)

    result = detect_hardware(
        runner=exploding,
        which=lambda _name: "nvidia-smi",
        platform_name="win32",
        exists=lambda _candidate: False,
    )
    assert result.usable_vram_bytes == 0
    assert parse_display_adapters("not json") == ()
    assert detect_hardware(vulkan_listing=lambda: "boom") is not None
