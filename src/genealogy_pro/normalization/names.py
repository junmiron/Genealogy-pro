"""Name normalisation and variant comparison (SPEC.md §4, Task 0.4).

Two rules shape this module.

**A name is a claim about its own evidence.** GEDCOM delimits the surname part as in
``José /Fouron Bar/``, and many records use ``Surname, Given``; both state where the given names
stop. A bare string from a transcription states nothing of the sort, so it is parsed by convention
and marked as such (:attr:`PersonalName.structured`). Downstream code can then show an inferred
split instead of passing it off as something the record said — inventing a boundary here would
silently rewrite an ancestor.

**Comparison never resolves ambiguity by fiat.** Galician and Spanish records carry two surnames
(paternal then maternal) and routinely drop one, recast spellings under Castilian or Argentine
pressure, or swap the order. So similarity is computed per component, order-insensitively, and a
component missing on one side counts as *unknown* rather than as disagreement — otherwise every
partial parish entry would look like a conflict.

Thresholds deliberately do not live here: SPEC §5 makes `evidence/policy.py` (Task 1.2) the only
home for decision thresholds, and this module reports scores. Nicknames ("Pepe" for "José") are
language data rather than orthography, so they arrive with region packs (Task 1.8) through the
equivalence parameter — no built-in guesswork.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from genealogy_pro.normalization.text import canonical_token

__all__ = [
    "COMPONENT_WEIGHTS",
    "DEFAULT_VARIANT_RULES",
    "MIN_PAIR_SIMILARITY",
    "NameComparison",
    "NameForm",
    "PersonalName",
    "UnknownVariantRuleError",
    "VariantRule",
    "apply_rules",
    "compare_names",
    "jaro",
    "jaro_winkler",
    "parse_name",
    "phonetic_key",
    "register_variant_rule",
    "rule_for",
    "unregister_variant_rule",
    "variant_rule_ids",
]


class NameForm(StrEnum):
    """How the record itself separated given names from surnames."""

    GEDCOM_SLASH = "gedcom_slash"
    """``José /Fouron Bar/`` — GEDCOM's own delimiter, and what MyHeritage writes on every name."""

    COMMA_INVERTED = "comma_inverted"
    """``Fouron Bar, José`` — surnames first, then a comma, then the given names."""

    FREE_ORDER = "free_order"
    """Nothing delimited them. Any split is a convention, so `structured` is False."""


#: Words that introduce a surname and belong to it: "de la Vega" is one surname, not three.
_PARTICLES = frozenset(
    {
        "de",
        "del",
        "di",
        "dei",
        "degli",
        "da",
        "das",
        "dos",
        "della",
        "lo",
        "la",
        "los",
        "las",
        "el",
        "von",
        "van",
        "der",
        "den",
    }
)

#: Connectives written *between* two surnames. Spanish "y" and its variant "e"; Galician also uses
#: "e". They separate surnames rather than joining a compound one, so they are dropped after
#: splitting.
_CONNECTIVES = frozenset({"y", "e", "u"})


@dataclass(frozen=True, slots=True)
class PersonalName:
    """A name as recorded, split into the parts genealogy reasons about.

    `raw` is always the untouched text: accents and letters such as ``ñ`` or ``ł`` are evidence
    about origin and must stay visible (SPEC §10). The tuples exist only for matching.
    """

    raw: str
    given: tuple[str, ...] = ()
    surnames: tuple[str, ...] = ()
    form: NameForm = NameForm.FREE_ORDER

    @property
    def structured(self) -> bool:
        """True when the record delimited the parts; False when we split by convention."""
        return self.form is not NameForm.FREE_ORDER


def parse_name(raw: str | None) -> PersonalName:
    """Split a recorded name into given names and surnames, keeping what the record claimed.

    Surname grouping treats a leading particle as part of the surname it introduces and starts a new
    surname at each further core word or connective, so ``Otero de la Vega`` is two surnames and
    ``del Río Barreiro`` is two — not four.
    """
    text = (raw or "").strip()
    if not text:
        return PersonalName(raw=text)

    slash = _split_slash_form(text)
    if slash is not None:
        given_part, surname_part = slash
        return PersonalName(
            raw=text,
            given=tuple(_tokenise(given_part)),
            surnames=_group_surnames(surname_part),
            form=NameForm.GEDCOM_SLASH,
        )

    comma = _split_comma_form(text)
    if comma is not None:
        surname_part, given_part = comma
        return PersonalName(
            raw=text,
            given=tuple(_tokenise(given_part)),
            surnames=_group_surnames(surname_part),
            form=NameForm.COMMA_INVERTED,
        )

    tokens = _tokenise(text)
    if not tokens:
        return PersonalName(raw=text)
    # Convention, stated as convention: first token is the given name, the rest are surnames.
    return PersonalName(
        raw=text,
        given=tuple(tokens[:1]),
        surnames=_group_surnames(" ".join(tokens[1:])),
        form=NameForm.FREE_ORDER,
    )


# --------------------------------------------------------------------------- similarity primitives


def jaro(left: str, right: str) -> float:
    """Jaro (1989) similarity in ``0.0—1.0``, computed on the folded forms.

    Chosen because it tolerates the two errors clerks actually made — a dropped letter and a
    transposition — without rewarding two long names that merely share a prefix.
    """
    a, b = canonical_token(left), canonical_token(right)
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0

    window = max(max(len(a), len(b)) // 2 - 1, 0)
    a_flags = [False] * len(a)
    b_flags = [False] * len(b)

    matches = 0
    for index, char in enumerate(a):
        start = max(0, index - window)
        end = min(len(b), index + window + 1)
        for other in range(start, end):
            if not b_flags[other] and b[other] == char:
                a_flags[index] = True
                b_flags[other] = True
                matches += 1
                break
    if matches == 0:
        return 0.0

    transpositions = 0
    cursor = 0
    for index, flagged in enumerate(a_flags):
        if not flagged:
            continue
        while not b_flags[cursor]:
            cursor += 1
        if a[index] != b[cursor]:
            transpositions += 1
        cursor += 1

    matched = float(matches)
    return (matched / len(a) + matched / len(b) + (matched - transpositions / 2) / matched) / 3.0


def jaro_winkler(left: str, right: str, scaling: float = 0.1) -> float:
    """Jaro plus Winkler's prefix bonus, capped at four characters as the algorithm specifies.

    The cap matters for surnames: without it any two names beginning ``Cast-`` would look close.
    """
    base = jaro(left, right)
    a, b = canonical_token(left), canonical_token(right)
    prefix = 0
    for char_a, char_b in zip(a[:4], b[:4], strict=False):
        if char_a != char_b:
            break
        prefix += 1
    return min(1.0, base + prefix * scaling * (1.0 - base))


#: Letter pairs that trade places in Galician/Spanish records, folded onto one symbol each. The
#: mapping is deliberately coarse — it decides which pairs are worth a closer look, never whether
#: two people are the same person.
_PHONETIC_DIGRAPHS = {"ph": "f", "ch": "c", "ll": "i", "rr": "r", "qu": "k", "gu": "g"}

#: Letters whose Iberian reading is fixed whatever follows them. Anything absent keeps itself.
_PHONETIC_LETTERS = {"b": "b", "v": "b", "z": "s", "x": "x", "j": "x", "y": "i", "w": "u"}

#: Vowels that soften a preceding ``c``/``g``. Accented forms cannot appear here: the input is
#: already folded.
_FRONT_VOWELS = frozenset("ei")


def phonetic_key(text: str) -> str:
    """A spelling-insensitive skeleton for Iberian names, used to surface candidates.

    Folds the trades the records actually make: ``b``/``v``, ``z``, ``c`` before a front vowel,
    ``ll``/``y``, silent ``h``, and the ``x``/``j``/``g`` sibilant zone of Galician orthography.
    It is *not* Soundex — Soundex encodes English consonants and turns Spanish surnames into noise.

    Available on its own for candidate blocking, and as the opt-in `iberian_phonetics` rule:
    folding by sound is a claim about one language area, so nothing here applies unless a pack
    asks for it.
    """
    folded = canonical_token(text)
    out: list[str] = []
    index = 0
    while index < len(folded):
        pair = folded[index : index + 2]
        following = folded[index + 2 : index + 3]
        if pair in _PHONETIC_DIGRAPHS:
            symbol = _PHONETIC_DIGRAPHS[pair]
            # "g" before a front vowel is the sibilant (Gesta/Xesta); elsewhere it is hard.
            if symbol == "g" and following in _FRONT_VOWELS:
                symbol = "x"
            out.append(symbol)
            index += 2
            continue
        char = folded[index]
        if not char.isalpha():
            index += 1
            continue
        if char == "h":
            # Silent, unless it was part of "ch" above. Dropping it keeps Herrera and Errera
            # together.
            index += 1
            continue
        nxt = folded[index + 1 : index + 2]
        if char == "c":
            out.append("s" if nxt in _FRONT_VOWELS else "k")
        elif char == "g":
            # Galician and Castilian read g differently before e/i — the sibilant zone again.
            out.append("x" if nxt in _FRONT_VOWELS else "g")
        else:
            out.append(_PHONETIC_LETTERS.get(char, char))
        index += 1
    return "".join(out)


# --------------------------------------------------------------------------- variant rule registry


class UnknownVariantRuleError(KeyError):
    """A pack asked for a rule nobody registered — usually a typo in `name_variant_rules`."""


#: When a rule runs. The engine, not the pack, decides order (see :func:`apply_rules`): letter
#: trades have to land before sound folding, because folding reads digraphs such as ``qu`` that an
#: earlier vowel trade would have destroyed.
PHASE_LETTER_TRADE = 10
PHASE_SOUND_FOLDING = 20


@dataclass(frozen=True, slots=True)
class VariantRule:
    """One named spelling normalisation a region pack can ask for.

    Rules run on already case-and-accent-folded text (folding is universal, see
    :mod:`genealogy_pro.normalization.text`); a rule only ever handles the letter trade its name
    describes. Each must be idempotent — results are cached per comparison key.
    """

    id: str
    apply: Callable[[str], str]
    description: str
    phase: int = PHASE_LETTER_TRADE


def _x_j_g_swap(text: str) -> str:
    """Fold the sibilant zone of Iberian orthography onto ``j``: Xesta / Gesta / Jesta."""
    out: list[str] = []
    for index, char in enumerate(text):
        following = text[index + 1 : index + 2]
        if char in {"x", "j"} or (char == "g" and following in _FRONT_VOWELS):
            out.append("j")
        else:
            out.append(char)
    return "".join(out)


def _u_o_confusion(text: str) -> str:
    """Fold ``u`` onto ``o``, the classic confusion in handwriting and in VLM transcription alike.

    The ``u`` of ``qu`` is left alone: there it carries no vowel sound at all (it only exists to
    keep the ``k`` sound before ``e``/``i``), so folding it would rewrite a digraph rather than a
    vowel — which showed up as "Quintela" refusing to match "Kintela".
    """
    return "".join(
        char if char != "u" or (index > 0 and text[index - 1] == "q") else "o"
        for index, char in enumerate(text)
    )


def _ll_y_swap(text: str) -> str:
    """Fold ``ll`` onto ``y``: the sounds merged, so Caballero and Cabayero compare equal."""
    return text.replace("ll", "y")


def _b_v_swap(text: str) -> str:
    """Fold ``v`` onto ``b``; Galician and Castilian spelling disagree on which to write."""
    return text.replace("v", "b")


_BUILTIN_RULES: tuple[VariantRule, ...] = (
    VariantRule(
        id="x_j_g_swap",
        apply=_x_j_g_swap,
        description="Galician x, Castilian j and g before e/i: one sound written three ways",
    ),
    VariantRule(
        id="u_o_confusion",
        apply=_u_o_confusion,
        description="u and o are confused in handwriting and in transcription",
    ),
    VariantRule(id="ll_y_swap", apply=_ll_y_swap, description="ll and y merged in speech"),
    VariantRule(
        id="b_v_swap",
        apply=_b_v_swap,
        description="Galician and Castilian spelling pick different letters",
    ),
    # Sound-based folding is region-specific and therefore opt-in: mapping z onto s is right for
    # Galician/Spanish and wrong for Polish, so the engine must not assume it for every pack
    # (SPEC §7).
    VariantRule(
        id="iberian_phonetics",
        apply=phonetic_key,
        description="fold Iberian spelling trades onto one skeleton; a pack opts in explicitly",
        phase=PHASE_SOUND_FOLDING,
    ),
)

_REGISTRY: dict[str, VariantRule] = {rule.id: rule for rule in _BUILTIN_RULES}

#: No rules without a pack. Region orthography is data (SPEC §7), so the engine assumes nothing.
DEFAULT_VARIANT_RULES: tuple[str, ...] = ()


def register_variant_rule(rule: VariantRule) -> None:
    """Add a rule contributed by a region pack (Task 1.8).

    Refuses to shadow an existing id: two rules claiming one name would make scores depend on load
    order, which breaks reproducibility (SPEC §1).
    """
    if rule.id in _REGISTRY:
        raise ValueError(f"variant rule {rule.id!r} is already registered")
    _REGISTRY[rule.id] = rule


def unregister_variant_rule(rule_id: str) -> None:
    """Remove a pack's rule when its pack is unloaded."""
    _REGISTRY.pop(rule_id, None)


def variant_rule_ids() -> tuple[str, ...]:
    """Registered ids, sorted so reports and golden files never shuffle."""
    return tuple(sorted(_REGISTRY))


def rule_for(rule_id: str) -> VariantRule:
    rule = _REGISTRY.get(rule_id)
    if rule is None:
        raise UnknownVariantRuleError(
            f"unknown name variant rule {rule_id!r}; "
            f"registered rules: {', '.join(variant_rule_ids())}"
        )
    return rule


def apply_rules(text: str, rule_ids: Sequence[str]) -> str:
    """Fold a name for matching by running the requested rules.

    Order comes from each rule's phase and id, **not** from the order the pack listed them in. Two
    packs naming the same rules in different orders therefore produce identical scores — otherwise a
    cosmetic edit to `pack.yaml` would silently move confidence numbers, breaking reproducibility
    (SPEC §1). Ties break on id for the same reason.
    """
    folded = canonical_token(text)
    ordered = sorted(
        {rule_for(rule_id) for rule_id in rule_ids}, key=lambda rule: (rule.phase, rule.id)
    )
    for rule in ordered:
        folded = rule.apply(folded)
    return folded


# --------------------------------------------------------------------------- comparing names


@dataclass(frozen=True, slots=True)
class NameComparison:
    """How similar two recorded names are, with the reasons attached.

    A component score of ``None`` means that part could not be compared at all — one side simply did
    not record it. That is *unknown*, not disagreement; collapsing the two would turn a thin parish
    entry into a contradiction (SPEC §4 allows conflicting evidence, it does not allow invented).
    """

    score: float
    given_score: float | None
    surname_score: float | None
    rules_applied: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


#: Surnames carry more signal than given names in this corpus: given names repeat down the
#: generations (a grandson is named for his grandfather), while the pair of surnames is what
#: separates one family from another. Weights are declared once here; SPEC §5 keeps ownership of
#: every *decision* threshold.
COMPONENT_WEIGHTS: Mapping[str, float] = MappingProxyType({"given": 0.45, "surname": 0.55})

#: Below this, two spellings are different words rather than two writings of one word. It is a
#: property of the metric, not a merge decision: it asks "same word?", never "same person?" — and a
#: false yes only ever surfaces another candidate for a human to review, because nothing merges on
#: its own.
#: Measured with Jaro-Winkler on folded forms: unrelated surnames sit at 0.70 (Fouron / Otero) while
#: attested variants sit at 0.85 and up (Felipe / Phelipe 0.849, Xesta / Gesta 0.867, Viqueira /
#: Biqueira 0.917). The floor is set between those two groups.
MIN_PAIR_SIMILARITY = 0.82


def compare_names(
    left: PersonalName | str,
    right: PersonalName | str,
    *,
    rules: Sequence[str] = DEFAULT_VARIANT_RULES,
    equivalences: Sequence[Collection[str]] = (),
) -> NameComparison:
    """Score two recorded names, component by component and order-insensitively.

    Each side is split into given names and surnames; the components are matched as *sets* (so a
    clerk writing the two surnames in reverse order loses nothing), and only the components both
    sides actually state take part in the score. A component present on one side only is reported,
    never scored as disagreement.
    """
    a = left if isinstance(left, PersonalName) else parse_name(left)
    b = right if isinstance(right, PersonalName) else parse_name(right)

    notes: list[str] = []
    for side, name in (("left", a), ("right", b)):
        if not name.structured and (name.given or name.surnames):
            notes.append(f"{side} name carries no delimiter; its given/surname split is inferred")

    groups = _fold_equivalence_groups(equivalences)
    given = _component_score(a.given, b.given, rules=rules, groups=groups)
    surnames = _component_score(_surname_cores(a), _surname_cores(b), rules=rules, groups=groups)

    if given is None and surnames is None:
        return NameComparison(
            score=0.0,
            given_score=None,
            surname_score=None,
            rules_applied=tuple(rules),
            notes=(*notes, "nothing comparable: neither name states a usable part"),
        )

    weighted = 0.0
    total_weight = 0.0
    for label, component in (("given", given), ("surname", surnames)):
        if component is None:
            notes.append(
                f"{label} name absent on one side — excluded as unknown, not scored as conflict"
            )
            continue
        weight = COMPONENT_WEIGHTS[label]
        weighted += weight * component.score
        total_weight += weight
        for via in sorted(component.via - {"letters"}):
            notes.append(f"{label} match rests on {via}, not identical spelling")

    return NameComparison(
        score=round(weighted / total_weight, 6),
        given_score=None if given is None else round(given.score, 6),
        surname_score=None if surnames is None else round(surnames.score, 6),
        rules_applied=tuple(rules),
        notes=tuple(notes),
    )


@dataclass(frozen=True, slots=True)
class _ComponentResult:
    score: float
    via: frozenset[str]


def _component_score(
    left_tokens: Collection[str],
    right_tokens: Collection[str],
    *,
    rules: Sequence[str],
    groups: tuple[frozenset[str], ...],
) -> _ComponentResult | None:
    """Match two sets of name parts one-to-one and divide by the smaller set.

    Dividing by the *smaller* side is what keeps a partial record from being punished: a document
    that names only the paternal surname is thin evidence, not counter-evidence. The pairing is
    greedy over a value-ordered candidate list, so it cannot depend on which side came first or on
    dict order.
    """
    a = tuple(apply_rules(token, rules) for token in left_tokens if canonical_token(token))
    b = tuple(apply_rules(token, rules) for token in right_tokens if canonical_token(token))
    if not a or not b:
        return None

    candidates: list[tuple[float, str, str, int, int, frozenset[str]]] = []
    for i, first in enumerate(a):
        for j, second in enumerate(b):
            similarity, via = _token_similarity(first, second, groups)
            low, high = sorted((first, second))
            candidates.append((-similarity, low, high, i, j, via))
    candidates.sort(key=lambda row: row[:5])

    used_left: set[int] = set()
    used_right: set[int] = set()
    total = 0.0
    via_all: set[str] = set()
    for negative_similarity, _, _, i, j, via in candidates:
        if -negative_similarity <= 0.0:
            break  # every remaining pair scores nothing; matching them would only dilute the result
        if i in used_left or j in used_right:
            continue
        used_left.add(i)
        used_right.add(j)
        total += -negative_similarity
        via_all |= via

    return _ComponentResult(
        score=min(1.0, total / min(len(a), len(b))),
        via=frozenset(via_all) if via_all else frozenset({"nothing"}),
    )


def _token_similarity(
    first: str, second: str, groups: tuple[frozenset[str], ...]
) -> tuple[float, frozenset[str]]:
    """Similarity of two single name parts plus how it was reached, for the provenance inspector.

    Both strings arrive already folded by whatever rules the caller's pack declared, so comparing
    them by sound here would mean the engine had assumed those rules for every region. It has not:
    a pack that wants them says so with `iberian_phonetics`.
    """
    if first == second:
        return 1.0, frozenset({"letters"})
    if any(first in group and second in group for group in groups):
        return 1.0, frozenset({"equivalence"})
    similarity = jaro_winkler(first, second)
    if similarity < MIN_PAIR_SIMILARITY:
        return 0.0, frozenset()
    return similarity, frozenset({"letters"})


def _fold_equivalence_groups(equivalences: Sequence[Collection[str]]) -> tuple[frozenset[str], ...]:
    """Fold pack-supplied interchangeable names (hypocorisms, saint names) into lookup sets.

    Nothing is built in: whether "Pepe" stands for "José" is a fact about Spanish, so it arrives
    with the pack that claims it (Task 1.8) and is recorded as that pack's assertion.
    """
    return tuple(
        frozenset(canonical_token(member) for member in group if canonical_token(member))
        for group in equivalences
    )


def _surname_cores(name: PersonalName) -> tuple[str, ...]:
    """Surnames without their leading particles, so "de la Vega" can match a clerk's "Vega".

    The particle is dropped for *matching* only; `raw` still shows what the record wrote.
    """
    cores: list[str] = []
    for surname in name.surnames:
        tokens = [token for token in surname.split() if canonical_token(token) not in _PARTICLES]
        cores.append(" ".join(tokens) or surname)
    return tuple(cores)


def _split_slash_form(text: str) -> tuple[str, str] | None:
    """Return ``(given, surnames)`` when exactly one balanced ``/…/`` pair delimits the surname."""
    if text.count("/") != 2:
        return None
    before, inside, after = text.split("/", 2)
    if after.strip():
        return None
    return before.strip(), inside.strip()


def _split_comma_form(text: str) -> tuple[str, str] | None:
    """Return ``(surnames, given)`` when one comma separates ``Surname, Given``."""
    if text.count(",") != 1 or "/" in text:
        return None
    first, second = (part.strip() for part in text.split(",", 1))
    if not first or not second:
        return None
    return first, second


def _tokenise(part: str) -> list[str]:
    """Words of a name part, with stray slashes removed but the original spelling kept."""
    return [token for token in part.replace("/", " ").split() if token]


def _group_surnames(part: str) -> tuple[str, ...]:
    """Group tokens into surnames so particles stay attached to the surname they introduce.

    A group carries its particles plus at most one core word, which is what makes ``del Río`` one
    surname while the next capitalised word opens a second one.
    """
    groups: list[list[str]] = []
    has_core = False  # whether the group being built already holds the surname word itself

    for token in _tokenise(part):
        folded = canonical_token(token)
        if folded in _CONNECTIVES:
            # A connective belongs to neither surname; it only says another one follows.
            groups.append([])
            has_core = False
        elif folded in _PARTICLES and (has_core or not groups):
            groups.append([token])  # this particle opens the next surname
            has_core = False
        elif folded in _PARTICLES:
            # A second particle of the same surname: "de la Vega" is still one surname.
            groups[-1].append(token)
        elif not groups or has_core:
            groups.append([token])
            has_core = True
        else:
            groups[-1].append(token)
            has_core = True

    return tuple(" ".join(group) for group in groups if group)
