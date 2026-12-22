"""Hardware detection for managed local AI.

NVIDIA cards report dedicated VRAM and driver capability through ``nvidia-smi`` (found on PATH or
in its standard install locations). Other machines are checked for a discrete display adapter,
then the installed engine's ``--list-devices`` output is read and shared-memory integrated-GPU
figures are discarded. Detection never raises: no usable GPU is a normal CPU result.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

CommandRunner = Callable[..., "subprocess.CompletedProcess[str]"]

GIB: Final[int] = 1024**3
#: A Vulkan device reporting more memory than this on Windows is shared-memory, not a discrete card.
SHARED_MEMORY_SUSPICION_BYTES: Final[int] = 48 * GIB
#: Default Linux DRM class directory used to discover non-NVIDIA discrete GPUs.
DEFAULT_DRM_ROOT: Final[Path] = Path("/sys/class/drm")
_LINUX_VENDORS: Final[dict[str, str]] = {
    "0x10de": "NVIDIA",
    "0x1002": "AMD Radeon",
    "0x8086": "Intel Graphics",
}

_INTEGRATED_MARKERS: Final[tuple[str, ...]] = (
    "radeon(tm) graphics",
    "radeon graphics",
    "intel(r) uhd",
    "intel(r) iris",
    "intel(r) hd",
    "microsoft basic display",
    "microsoft basic render",
)

_DEVICE_LINE = re.compile(r"^\s*([A-Za-z]+)(\d+):\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)")
_CUDA_VERSION = re.compile(r"CUDA Version:\s*(\d+)(?:\.(\d+))?")


@dataclass(frozen=True, slots=True)
class GpuInfo:
    """One detected GPU with its dedicated memory only."""

    name: str
    vendor: str
    dedicated_vram_bytes: int
    free_vram_bytes: int | None = None
    driver_version: str | None = None
    cuda_major: int | None = None
    cuda_minor: int | None = None
    source: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "vendor": self.vendor,
            "dedicated_vram_bytes": self.dedicated_vram_bytes,
            "free_vram_bytes": self.free_vram_bytes,
            "driver_version": self.driver_version,
            "cuda_major": self.cuda_major,
            "source": self.source,
        }


@dataclass(frozen=True, slots=True)
class Hardware:
    """The usable inference hardware and total system memory."""

    gpus: tuple[GpuInfo, ...] = field(default_factory=tuple)
    ram_bytes: int = 0
    note: str | None = None

    @property
    def usable_gpu(self) -> GpuInfo | None:
        for gpu in self.gpus:
            if gpu.dedicated_vram_bytes > 0:
                return gpu
        return None

    @property
    def usable_vram_bytes(self) -> int:
        gpu = self.usable_gpu
        return gpu.dedicated_vram_bytes if gpu is not None else 0

    def to_dict(self) -> dict[str, object]:
        gpu = self.usable_gpu
        return {
            "gpus": [item.to_dict() for item in self.gpus],
            "ram_bytes": self.ram_bytes,
            "usable_vram_bytes": self.usable_vram_bytes,
            "usable_gpu": gpu.to_dict() if gpu is not None else None,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class DeviceLine:
    """One device reported by the engine's ``--list-devices`` output."""

    api: str
    index: int
    name: str
    memory_bytes: int
    free_bytes: int
    shared: bool


def is_integrated_name(name: str) -> bool:
    lowered = name.lower()
    return any(marker in lowered for marker in _INTEGRATED_MARKERS)


def vendor_from_name(name: str) -> str:
    lowered = name.lower()
    if "nvidia" in lowered or "geforce" in lowered or "rtx" in lowered or "gtx" in lowered:
        return "nvidia"
    if "amd" in lowered or "radeon" in lowered:
        return "amd"
    if "intel" in lowered:
        return "intel"
    return "other"


def parse_nvidia_smi_devices(text: str) -> tuple[GpuInfo, ...]:
    """Parse ``nvidia-smi --query-gpu=name,memory.total,memory.free,driver_version`` output."""
    gpus: list[GpuInfo] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 4:
            continue
        try:
            total_mib = int(parts[1])
            free_mib = int(parts[2])
        except ValueError:
            continue
        if total_mib <= 0:
            continue
        gpus.append(
            GpuInfo(
                name=parts[0],
                vendor="nvidia",
                dedicated_vram_bytes=total_mib * 1024 * 1024,
                free_vram_bytes=free_mib * 1024 * 1024,
                driver_version=parts[3] or None,
                source="nvidia-smi",
            )
        )
    return tuple(gpus)


def parse_cuda_version(text: str) -> tuple[int, int] | None:
    """Read the driver's supported CUDA version from the ``nvidia-smi`` header."""
    match = _CUDA_VERSION.search(text)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2) or 0)


def parse_display_adapters(text: str) -> tuple[tuple[str, str], ...]:
    """Parse the PowerShell JSON list of display adapters into (name, vendor) pairs."""
    try:
        raw = json.loads(text)
    except ValueError:
        return ()
    entries = raw if isinstance(raw, list) else [raw]
    adapters: list[tuple[str, str]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("Name")
        if not isinstance(name, str) or not name.strip():
            continue
        vendor_raw = entry.get("AdapterCompatibility")
        vendor = vendor_from_name(
            name if not isinstance(vendor_raw, str) else f"{name} {vendor_raw}"
        )
        adapters.append((name.strip(), vendor))
    return tuple(adapters)


def parse_list_devices(text: str) -> tuple[DeviceLine, ...]:
    """Parse ``llama-server --list-devices`` lines and flag likely shared-memory devices."""
    devices: list[DeviceLine] = []
    for raw_line in text.splitlines():
        match = _DEVICE_LINE.match(raw_line)
        if match is None:
            continue
        api = match.group(1)
        name = match.group(3).strip()
        memory = int(match.group(4)) * 1024 * 1024
        free = int(match.group(5)) * 1024 * 1024
        shared = _is_shared_device(api, name, memory)
        devices.append(
            DeviceLine(
                api=api,
                index=int(match.group(2)),
                name=name,
                memory_bytes=memory,
                free_bytes=free,
                shared=shared,
            )
        )
    return tuple(devices)


def _is_shared_device(api: str, name: str, memory_bytes: int) -> bool:
    if api.lower() == "cuda":
        return False
    if is_integrated_name(name):
        return True
    return memory_bytes > SHARED_MEMORY_SUSPICION_BYTES


def _run(
    runner: CommandRunner, argv: list[str], timeout: float = 8.0
) -> subprocess.CompletedProcess[str] | None:
    try:
        return runner(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def find_nvidia_smi(
    which: Callable[[str], str | None] = shutil.which,
    platform_name: str = sys.platform,
    exists: Callable[[str], bool] | None = None,
) -> str | None:
    """Find ``nvidia-smi`` on PATH, then in the driver's standard install locations."""
    found = which("nvidia-smi")
    if found:
        return found
    if platform_name != "win32":
        return None
    checker = exists if exists is not None else (lambda candidate: Path(candidate).is_file())
    for candidate in (
        r"C:\Windows\System32\nvidia-smi.exe",
        r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",
    ):
        if checker(candidate):
            return candidate
    return None


def _query_nvidia(
    runner: CommandRunner,
    which: Callable[[str], str | None],
    platform_name: str,
    exists: Callable[[str], bool] | None,
) -> tuple[GpuInfo, ...]:
    executable = find_nvidia_smi(which, platform_name, exists)
    if executable is None:
        return ()
    result = _run(
        runner,
        [
            executable,
            "--query-gpu=name,memory.total,memory.free,driver_version",
            "--format=csv,noheader,nounits",
        ],
        timeout=5.0,
    )
    if result is None or result.returncode != 0:
        return ()
    gpus = list(parse_nvidia_smi_devices(result.stdout or ""))
    if not gpus:
        return ()
    header = _run(runner, [executable], timeout=5.0)
    cuda = parse_cuda_version(header.stdout or "") if header is not None else None
    if cuda is not None:
        major, minor = cuda
        gpus = [
            GpuInfo(
                name=gpu.name,
                vendor=gpu.vendor,
                dedicated_vram_bytes=gpu.dedicated_vram_bytes,
                free_vram_bytes=gpu.free_vram_bytes,
                driver_version=gpu.driver_version,
                cuda_major=major,
                cuda_minor=minor,
                source=gpu.source,
            )
            for gpu in gpus
        ]
    return tuple(gpus)


def _read_sysfs_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def linux_sysfs_gpus(sysfs_root: Path = DEFAULT_DRM_ROOT) -> tuple[GpuInfo, ...]:
    """Read discrete GPUs with a readable VRAM size from Linux ``/sys/class/drm``.

    Cards whose driver exposes no ``mem_info_vram_total`` are skipped rather than guessed, so
    detection degrades to a CPU state instead of reporting a wrong VRAM figure.
    """
    try:
        entries = sorted(sysfs_root.iterdir(), key=lambda item: item.name)
    except OSError:
        return ()
    gpus: list[GpuInfo] = []
    for card in entries:
        if re.fullmatch(r"card\d+", card.name) is None:
            continue
        device = card / "device"
        raw_vendor = _read_sysfs_text(device / "vendor")
        if raw_vendor is None:
            continue
        vendor_label = _LINUX_VENDORS.get(raw_vendor.lower())
        if vendor_label is None:
            continue
        raw_total = _read_sysfs_text(device / "mem_info_vram_total")
        if raw_total is None:
            continue
        try:
            total = int(raw_total)
        except ValueError:
            continue
        if total <= 0:
            continue
        gpus.append(
            GpuInfo(
                name=f"{vendor_label} (Linux sysfs)",
                vendor=vendor_from_name(vendor_label),
                dedicated_vram_bytes=total,
                source="sysfs",
            )
        )
    return tuple(gpus)


def _display_adapters(runner: CommandRunner, platform_name: str) -> tuple[tuple[str, str], ...]:
    if platform_name != "win32":
        return ()
    command = (
        "Get-CimInstance Win32_VideoController | "
        "Select-Object Name,AdapterCompatibility,AdapterRAM | ConvertTo-Json -Compress"
    )
    result = _run(
        runner,
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
        timeout=8.0,
    )
    if result is None or result.returncode != 0:
        return ()
    return parse_display_adapters(result.stdout or "")


def _default_vulkan_listing(runner: CommandRunner, platform_name: str) -> Callable[[], str | None]:
    _ = platform_name

    def listing() -> str | None:
        try:
            from genealogy_pro.ai.local_runtime import runtime  # noqa: PLC0415 - cycle
        except Exception:
            return None
        executable = runtime.installed_vulkan_executable()
        if executable is None:
            return None
        result = _run(runner, [str(executable), "--list-devices"], timeout=8.0)
        if result is None or result.returncode != 0:
            return None
        return result.stdout or ""

    return listing


def total_ram_bytes(platform_name: str = sys.platform) -> int:
    """Total physical RAM, or 0 when it cannot be read."""
    try:
        if platform_name == "win32":
            import ctypes  # noqa: PLC0415 - Windows-only ctypes probe
            from ctypes import wintypes  # noqa: PLC0415 - Windows-only ctypes probe

            class _MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", wintypes.DWORD),
                    ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = _MemoryStatus()
            status.dwLength = ctypes.sizeof(_MemoryStatus)
            win_dll = getattr(ctypes, "WinDLL", None)
            if win_dll is None:  # pragma: no cover - Windows-only branch
                return 0
            kernel32 = win_dll("kernel32", use_last_error=True)
            if kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullTotalPhys)
            return 0
        sysconf = getattr(os, "sysconf")  # noqa: B009 - absent from Windows typeshed
        page_size = int(sysconf("SC_PAGE_SIZE"))
        pages = int(sysconf("SC_PHYS_PAGES"))
        return page_size * pages if page_size > 0 and pages > 0 else 0
    except Exception:
        return 0


def detect_hardware(  # noqa: PLR0913 - injectable platform probes
    *,
    runner: CommandRunner = subprocess.run,
    which: Callable[[str], str | None] = shutil.which,
    platform_name: str = sys.platform,
    exists: Callable[[str], bool] | None = None,
    vulkan_listing: Callable[[], str | None] | None = None,
    sysfs_root: Path = DEFAULT_DRM_ROOT,
) -> Hardware:
    """Detect GPUs, dedicated VRAM and RAM. Never raises."""
    try:
        ram = total_ram_bytes(platform_name)
        nvidia = _query_nvidia(runner, which, platform_name, exists)
        if nvidia:
            # NVIDIA is authoritative: iGPU shared memory is never added to its figures.
            return Hardware(gpus=nvidia, ram_bytes=ram)
        if platform_name.startswith("linux"):
            linux_gpus = linux_sysfs_gpus(sysfs_root)
            if linux_gpus:
                return Hardware(gpus=linux_gpus, ram_bytes=ram)
        adapters = _display_adapters(runner, platform_name)
        has_discrete_candidate = any(
            not is_integrated_name(name) and "basic" not in name.lower()
            for name, _vendor in adapters
        )
        if not has_discrete_candidate:
            return Hardware(gpus=(), ram_bytes=ram)
        listing = (
            vulkan_listing()
            if vulkan_listing is not None
            else _default_vulkan_listing(runner, platform_name)()
        )
        if not listing:
            return Hardware(
                gpus=(),
                ram_bytes=ram,
                note="a display adapter is present but its GPU memory could not be determined",
            )
        gpus: list[GpuInfo] = []
        for device in parse_list_devices(listing):
            if device.shared or device.memory_bytes <= 0:
                continue
            if device.api.lower() not in {"vulkan", "cuda"}:
                continue
            gpus.append(
                GpuInfo(
                    name=device.name,
                    vendor=vendor_from_name(device.name),
                    dedicated_vram_bytes=device.memory_bytes,
                    free_vram_bytes=device.free_bytes,
                    source=f"engine-list-devices:{device.api.lower()}",
                )
            )
        return Hardware(gpus=tuple(gpus), ram_bytes=ram)
    except Exception:
        return Hardware()
