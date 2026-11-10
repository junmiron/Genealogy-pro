"""`gpro pack ...`: which region a database reads, and what that region declares (SPEC §7).

SPEC §7 says a region is data, not code: record kinds, month spellings, jurisdiction keywords. The
loader validates a pack and the normalisation vocabularies are built to be extended by one, but
until this command existed nothing chose a pack at runtime — so "adding Poland means adding a pack"
was a claim nobody could demonstrate.

Three verbs, all local and offline:

* ``pack list`` — every pack on disk, with what each one actually declares.
* ``pack show <id>`` — one pack, field by field.
* ``pack set <id>`` / ``pack clear`` — bind a pack to a database, or drop it.

Setting a pack changes how dates and place strings *read*. It never changes a score, a status or a
decision: the confidence policy is the same table whatever pack is active (SPEC §5), and pack
record-type tiers are reported here rather than fed into scoring, because overriding a policy value
is a decision the researcher has to make on purpose (SPEC §12).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from genealogy_pro.app.exit_codes import EXIT_FAILURE, EXIT_OK
from genealogy_pro.packs.loader import Pack, PackValidationError
from genealogy_pro.packs.registry import PackNotFoundError, load_pack_by_id, pack_ids, packs_dir
from genealogy_pro.storage.engine import EngineError, connect
from genealogy_pro.storage.pack_binding import active_pack, clear_active_pack, set_active_pack


def _open_or_refuse(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists():
        print(
            f"gpro pack: no database at {db_path}; run `gpro db init` first",
            file=sys.stderr,
        )
        return None
    try:
        return connect(db_path)
    except (EngineError, sqlite3.Error) as exc:
        print(f"gpro pack: cannot open {db_path}: {exc}", file=sys.stderr)
        return None


def _declared(pack: Pack) -> str:
    """What a pack supplies, in the order the engine consumes it."""
    months = sum(len(spellings) for spellings in pack.months.values())
    levels = len(pack.place_keywords) + len(pack.place_abbreviations)
    return (
        f"languages {', '.join(pack.languages) or 'none'} | "
        f"record types {len(pack.record_types)} | "
        f"month spellings {months} | "
        f"place keywords {levels} | "
        f"name variant rules {len(pack.name_variant_rules)} | "
        f"hypocorism groups {len(pack.hypocorisms)} | "
        f"place catalog entries {len(pack.catalog)}"
    )


def handle_pack_list(args: argparse.Namespace) -> int:
    """List every pack on disk and say which one this database is using."""
    root = packs_dir(Path(args.packs_dir) if args.packs_dir else None)
    ids = pack_ids(root)
    if not ids:
        print(f"no packs found under {root}", file=sys.stderr)
        return EXIT_FAILURE

    print(f"packs available ({len(ids)}) under {root}:")
    for pack_id in ids:
        try:
            pack = load_pack_by_id(pack_id, root)
        except PackValidationError as exc:
            # A pack that fails validation is named and refused, never half-applied.
            print(f"  {pack_id}: invalid pack — {exc}", file=sys.stderr)
            continue
        print(f"  {pack.id}  {_declared(pack)}")

    if args.db:
        conn = _open_or_refuse(Path(str(args.db)))
        if conn is None:
            return EXIT_FAILURE
        try:
            current = active_pack(conn, root=root)
        except (PackNotFoundError, PackValidationError, sqlite3.Error) as exc:
            print(f"gpro pack: {exc}", file=sys.stderr)
            return EXIT_FAILURE
        finally:
            conn.close()
        if current is None:
            print("this database: no pack set — shipped defaults apply")
        else:
            print(f"this database: {current.id} ({_declared(current)})")
    return EXIT_OK


def handle_pack_show(args: argparse.Namespace) -> int:
    """Print one pack's declarations exactly as the loader validated them."""
    root = packs_dir(Path(args.packs_dir) if args.packs_dir else None)
    try:
        pack = load_pack_by_id(args.pack_id, root)
    except (PackNotFoundError, PackValidationError) as exc:
        print(f"gpro pack show: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    print(f"pack {pack.id} (schema {pack.schema_version})")
    print(f"  languages: {', '.join(pack.languages)}")
    print("  record types:")
    for record in pack.record_types:
        span = ""
        if record.from_year or record.to_year:
            span = f" {record.from_year or '?'} to {record.to_year or 'present'}"
        print(f"    {record.id}: tier {record.tier.value}{span}")
    if pack.months:
        months = ", ".join(
            f"{number}: {', '.join(spellings)}" for number, spellings in sorted(pack.months.items())
        )
        print(f"  months: {months}")
    if pack.place_keywords or pack.place_abbreviations:
        print(f"  place keywords: {', '.join(f'{k}={v}' for k, v in pack.place_keywords.items())}")
        abbreviations = ", ".join(
            f"{key}={value}" for key, value in pack.place_abbreviations.items()
        )
        print(f"  place abbreviations: {abbreviations}")
    if pack.name_variant_rules:
        print(f"  name variant rules: {', '.join(pack.name_variant_rules)}")
    if pack.hypocorisms:
        groups = "; ".join("/".join(group) for group in pack.hypocorisms)
        print(f"  hypocorisms: {groups}")
    if pack.corridors:
        print(f"  emigration corridors: {', '.join(pack.corridors)}")
    print(f"  naming: surname order {', '.join(pack.naming.surname_order) or 'unstated'}")
    print("  record-type tiers above are declarations only; scoring policy is unchanged by a pack.")
    return EXIT_OK


def handle_pack_clear(args: argparse.Namespace) -> int:
    """Drop a database's pack, so its dates and place strings read with the shipped defaults."""
    conn = _open_or_refuse(Path(str(args.db)))
    if conn is None:
        return EXIT_FAILURE
    try:
        clear_active_pack(conn)
    except sqlite3.Error as exc:
        print(f"gpro pack clear: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()
    print(f"pack cleared for {args.db}: shipped defaults apply")
    return EXIT_OK


def handle_pack_set(args: argparse.Namespace) -> int:
    """Bind a pack to a database, or report plainly why it cannot be bound."""
    conn = _open_or_refuse(Path(str(args.db)))
    if conn is None:
        return EXIT_FAILURE
    root = packs_dir(Path(args.packs_dir) if args.packs_dir else None)
    try:
        pack = set_active_pack(conn, args.pack_id, root=root)
    except (PackNotFoundError, PackValidationError, sqlite3.Error) as exc:
        print(f"gpro pack set: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    finally:
        conn.close()

    print(f"pack {pack.id} set for {args.db}")
    print(f"  {_declared(pack)}")
    print("  effect: dates and place strings in this database read with this pack's vocabulary")
    print(
        "  note: record-type tiers are declarations. Setting a pack does not change the "
        "confidence policy or any score (SPEC §12)."
    )
    return EXIT_OK
