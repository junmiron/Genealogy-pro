"""Open Register Packs loader and multi-country research aggregator (Phase 2).

Loads declarative country packs (Argentina, España, Italia, Estados Unidos) containing
official open registers (civil registries, ship manifests, immigration archives,
censuses, and historic newspapers) and combines them with user-added custom sources.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final
from urllib.parse import quote_plus

import yaml

from genealogy_pro.providers.access import derive_access
from genealogy_pro.providers.custom import CustomSourceStore

DEFAULT_PACKS_DIR = Path(__file__).resolve().parents[3] / "packs"

#: Packs whose sources have all been audited. A pack joins once every source in it carries an
#: access profile (design.md, "Audit order").
AUDITED_PACKS: Final[frozenset[str]] = frozenset({"ar", "es", "es-ES.galicia"})


@dataclass(frozen=True, slots=True)
class OpenRegisterSource:
    """One declared open register repository from a country pack or custom source."""

    id: str
    name: str
    country: str
    category: str
    base_url: str
    search_url_template: str
    description: str
    tier: int
    record_types: tuple[str, ...]
    is_custom: bool = False
    #: The profile the pack recorded, if any, and what it derives to. The method is never
    #: declared by the pack: it comes from `providers.access.derive_access`.
    access: dict[str, Any] | None = None
    access_method: str = "manual"
    access_reason: str = "no access profile: this source has never been audited"

    def format_search_url(
        self, *, surname: str = "", given_name: str = "", year: int | None = None
    ) -> str:
        url = self.search_url_template
        url = url.replace("{surname}", quote_plus(surname))
        url = url.replace("{given_name}", quote_plus(given_name))
        return url.replace("{year}", str(year) if year is not None else "")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CountryPacksCatalog:
    """Aggregates all open register sources across country packs and user additions."""

    def __init__(self, packs_dir: Path = DEFAULT_PACKS_DIR) -> None:
        self._packs_dir = packs_dir

    def load_pack_sources(self) -> list[OpenRegisterSource]:
        """Read all pack.yaml files and parse their open_registers declarations."""
        sources: list[OpenRegisterSource] = []
        if not self._packs_dir.exists():
            return sources

        for yaml_path in sorted(self._packs_dir.rglob("pack.yaml")):
            try:
                content = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
                if not isinstance(content, dict):
                    continue
                country_code = str(content.get("id", "")).split("-")[0].upper()
                registers = content.get("open_registers", [])
                if isinstance(registers, list):
                    for reg in registers:
                        if isinstance(reg, dict) and "id" in reg and "search_url_template" in reg:
                            types = tuple(str(t) for t in reg.get("record_types", []))
                            raw_access = reg.get("access")
                            access = dict(raw_access) if isinstance(raw_access, dict) else None
                            decision = derive_access(access, today=date.today())
                            sources.append(
                                OpenRegisterSource(
                                    id=f"{country_code.lower()}-{reg['id']}",
                                    name=str(reg.get("name", reg["id"])),
                                    country=country_code,
                                    category=str(reg.get("category", "general")),
                                    base_url=str(reg.get("base_url", "")),
                                    search_url_template=str(reg["search_url_template"]),
                                    description=str(reg.get("description", "")),
                                    tier=int(reg.get("tier", 1)),
                                    record_types=types,
                                    is_custom=False,
                                    access=access,
                                    access_method=decision.method,
                                    access_reason=decision.reason,
                                )
                            )
            except Exception:
                # Malformed pack should not crash the catalog
                continue
        return sources

    def get_all_sources(
        self, custom_store: CustomSourceStore | None = None
    ) -> list[OpenRegisterSource]:
        """Return all pack sources combined with user-defined custom sources."""
        sources = self.load_pack_sources()
        if custom_store:
            for c in custom_store.list_sources():
                decision = derive_access(None, today=date.today())
                sources.append(
                    OpenRegisterSource(
                        id=c.id,
                        name=c.name,
                        country=c.country.upper() if c.country else "GLOBAL",
                        category="custom",
                        base_url=c.base_url,
                        search_url_template=c.search_url_template or c.base_url,
                        description=c.description,
                        tier=c.tier,
                        record_types=c.record_types,
                        is_custom=True,
                        access=None,
                        access_method=decision.method,
                        access_reason=decision.reason,
                    )
                )
        return sources

    def search_sources(  # noqa: PLR0913
        self,
        *,
        surname: str = "",
        given_name: str = "",
        country: str | None = None,
        category: str | None = None,
        year: int | None = None,
        custom_store: CustomSourceStore | None = None,
    ) -> list[dict[str, Any]]:
        """Generate formatted search links for all relevant registers."""
        results: list[dict[str, Any]] = []
        for src in self.get_all_sources(custom_store):
            if country and src.country != country.upper() and src.country != "GLOBAL":
                continue
            if category and src.category != category:
                continue
            url = src.format_search_url(surname=surname, given_name=given_name, year=year)
            d = src.to_dict()
            d["search_url"] = url
            results.append(d)
        return results


def audited_packs_missing_profiles(
    packs_dir: Path = DEFAULT_PACKS_DIR,
) -> dict[str, tuple[str, ...]]:
    """For each audited pack, the sources that carry no access profile.

    An empty tuple means the pack is complete; a pack listed as audited but absent from the
    result is a stale entry, and the caller's check should name it.
    """
    missing: dict[str, tuple[str, ...]] = {}
    for yaml_path in sorted(packs_dir.rglob("pack.yaml")):
        content = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        if not isinstance(content, dict) or str(content.get("id", "")) not in AUDITED_PACKS:
            continue
        registers = content.get("open_registers") or []
        gaps = tuple(
            str(register.get("id"))
            for register in registers
            if isinstance(register, dict) and not register.get("access")
        )
        missing[str(content["id"])] = gaps
    return missing
