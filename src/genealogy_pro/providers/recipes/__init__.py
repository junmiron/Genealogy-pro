"""One recipe per source. A source without a recipe stays manual."""

from genealogy_pro.providers.recipes.base import (
    Challenge,
    ChallengeKind,
    Page,
    PageKind,
    Recipe,
    SearchQuery,
)

__all__ = ["Challenge", "ChallengeKind", "Page", "PageKind", "Recipe", "SearchQuery"]
