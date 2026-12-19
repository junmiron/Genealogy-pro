"""Windows DPAPI protection for the cloud API key.

The key is encrypted with ``CryptProtectData`` (current-user scope, app entropy) and kept in
``secrets.bin`` outside the workspace database. The plaintext exists only in memory. Any failure
to decrypt (another Windows user, corruption, non-Windows host) reports the key as missing so the
user is asked to enter it again instead of the app guessing.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

#: Extra entropy bound to this app's key storage.
APP_ENTROPY: bytes = b"GenealogyPro.desktop.cloud-key.v1"
_UI_FORBIDDEN = 0x1


class CredentialError(RuntimeError):
    """Credential protection is unavailable or failed."""


if sys.platform == "win32":  # pragma: no cover - exercised on Windows only
    import ctypes
    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p
    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL

    def _make_blob(data: bytes) -> tuple[Any, _DataBlob]:
        buffer = ctypes.create_string_buffer(data, len(data))
        blob = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
        return buffer, blob

    def _raw_protect(data: bytes) -> bytes:
        _keep_data, in_blob = _make_blob(data)
        _keep_entropy, entropy_blob = _make_blob(APP_ENTROPY)
        out_blob = _DataBlob()
        ok = _crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "Genealogy Pro cloud API key",
            ctypes.byref(entropy_blob),
            None,
            None,
            _UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise CredentialError(f"CryptProtectData failed (error {ctypes.get_last_error()})")
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(out_blob.pbData, ctypes.c_void_p))

    def _raw_unprotect(data: bytes) -> bytes:
        _keep_data, in_blob = _make_blob(data)
        _keep_entropy, entropy_blob = _make_blob(APP_ENTROPY)
        out_blob = _DataBlob()
        ok = _crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(entropy_blob),
            None,
            None,
            _UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise CredentialError(f"CryptUnprotectData failed (error {ctypes.get_last_error()})")
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(out_blob.pbData, ctypes.c_void_p))

else:

    def _raw_protect(data: bytes) -> bytes:
        _ = data
        raise CredentialError("Windows DPAPI is required to store the cloud API key")

    def _raw_unprotect(data: bytes) -> bytes:
        _ = data
        raise CredentialError("Windows DPAPI is required to read the cloud API key")


def protect_secret(secret: str) -> bytes:
    """Encrypt a secret for the current Windows user."""
    if not secret:
        raise CredentialError("refusing to store an empty secret")
    return _raw_protect(secret.encode("utf-8"))


def unprotect_secret(blob: bytes) -> str | None:
    """Decrypt a blob, or return ``None`` when it is unreadable for this user."""
    try:
        plain = _raw_unprotect(blob)
        return plain.decode("utf-8")
    except (CredentialError, UnicodeDecodeError, OSError):
        return None


def save_secret(path: Path, secret: str) -> None:
    """Write a protected secret atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(protect_secret(secret))
    temp.replace(path)


def load_secret(path: Path) -> str | None:
    """Read a protected secret; missing, empty or corrupt blobs are reported as absent."""
    try:
        blob = path.read_bytes()
    except OSError:
        return None
    if not blob:
        return None
    return unprotect_secret(blob)


def clear_secret(path: Path) -> None:
    path.unlink(missing_ok=True)


def has_secret(path: Path) -> bool:
    return load_secret(path) is not None
