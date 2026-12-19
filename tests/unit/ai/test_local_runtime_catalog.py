"""Qwen/Gemma catalog, pinned metadata, fit rule and hardware tiers."""

from __future__ import annotations

import re

import pytest

from genealogy_pro.ai.local_runtime.catalog import (
    CATALOG,
    CatalogError,
    fits,
    get_entry,
    recommend,
)

GIB = 1024**3


def test_catalog_contains_only_pinned_qwen_and_gemma_vision_models() -> None:
    assert CATALOG
    for entry in CATALOG.values():
        assert entry.family in {"qwen", "gemma"}
        roles = {item.role for item in entry.files}
        assert roles == {"weights", "mmproj"}
        assert entry.license_name and entry.license_url.startswith("https://")
        assert entry.repo and len(entry.revision) == 40
        assert entry.context >= 4096
        for item in entry.files:
            assert item.size_bytes > 0
            assert re.fullmatch(r"[0-9a-f]{64}", item.sha256)
            url = entry.download_url(item)
            assert (
                url == f"https://huggingface.co/{entry.repo}/resolve/{entry.revision}/{item.name}"
            )


def test_six_gb_tier_defaults_to_gemma_4b_with_qwen_4b_alternative() -> None:
    rec = recommend(6 * GIB)
    assert rec.default is not None and rec.default.id == "gemma-3-4b-it"
    assert [entry.id for entry in rec.alternatives] == ["qwen3-vl-4b-instruct"]
    assert rec.cpu_opt_in is None


def test_nine_gb_tier_defaults_to_qwen_8b_and_not_the_12b() -> None:
    rec = recommend(9 * GIB)
    assert rec.default is not None and rec.default.id == "qwen3-vl-8b-instruct"
    assert "gemma-3-12b-it" not in [entry.id for entry in rec.alternatives]
    assert "gemma-3-4b-it" in [entry.id for entry in rec.alternatives]


def test_twelve_gb_tier_defaults_to_gemma_12b() -> None:
    rec = recommend(12 * GIB)
    assert rec.default is not None and rec.default.id == "gemma-3-12b-it"
    ids = [entry.id for entry in rec.alternatives]
    assert "qwen3-vl-8b-instruct" in ids
    assert "gemma-3-27b-it" not in ids


def test_between_twelve_and_twenty_four_gb_stays_in_the_12b_tier() -> None:
    rec = recommend(23 * GIB)
    assert rec.default is not None and rec.default.id == "gemma-3-12b-it"
    ids = [entry.id for entry in rec.alternatives]
    assert "qwen3-vl-8b-instruct" in ids
    assert "qwen3-vl-30b-a3b-instruct" not in ids
    assert "gemma-3-27b-it" not in ids
    assert rec.context == 16384


def test_twenty_four_gb_tier_defaults_to_qwen_30b_a3b_with_27b_alternative() -> None:
    rec = recommend(24 * GIB)
    assert rec.default is not None and rec.default.id == "qwen3-vl-30b-a3b-instruct"
    ids = [entry.id for entry in rec.alternatives]
    assert "gemma-3-27b-it" in ids
    assert "qwen3-vl-32b-instruct" not in ids
    assert "qwen3-vl-32b-instruct" in [entry.id for entry in recommend(32 * GIB).alternatives]


def test_below_smallest_tier_or_no_gpu_offers_no_default() -> None:
    for vram in (0, 2 * GIB, 6 * GIB - 1):
        rec = recommend(vram)
        assert rec.default is None
        assert rec.alternatives == ()
        assert rec.cpu_opt_in is not None and rec.cpu_opt_in.id == "gemma-3-4b-it"
        assert rec.reason


def test_fit_rule_requires_the_margin_and_context_budget() -> None:
    entry = get_entry("gemma-3-4b-it")
    required = entry.required_vram_bytes()
    assert required > entry.total_bytes  # KV cache + 1 GiB margin
    assert fits(entry, required) is True
    assert fits(entry, required - 1) is False
    assert fits(entry, 0) is False


def test_model_outside_catalog_is_refused() -> None:
    with pytest.raises(CatalogError) as error:
        get_entry("llama-3-70b")
    assert "gemma-3-4b-it" in str(error.value)
    assert "qwen3-vl-8b-instruct" in str(error.value)
