"""One recipe per source. A source without a recipe stays manual."""

from __future__ import annotations

from typing import Final

from genealogy_pro.providers.recipes import cemla
from genealogy_pro.providers.recipes.base import (
    Challenge,
    ChallengeKind,
    Page,
    PageKind,
    Recipe,
    SearchQuery,
)

#: Every source with a recipe, keyed by the recipe's own source id. The key is the last segment
#: of a catalog id, so `ar-cemla` and `cemla` both open CEMLA's page.
RECIPES: Final[dict[str, Recipe]] = {cemla.SOURCE_ID: cemla.RECIPE}


def recipe_for(source_id: str) -> Recipe | None:
    """The recipe a catalog source id opens, or none when the source stays manual."""
    return RECIPES.get(source_id.rsplit("-", 1)[-1].lower())


__all__ = [
    "RECIPES",
    "Challenge",
    "ChallengeKind",
    "Page",
    "PageKind",
    "Recipe",
    "SearchQuery",
    "recipe_for",
]
