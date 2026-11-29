"""Archived flag (2026-11-29): the former F5 "movement disagreement", replaced by F5a and F5b (G-AS3).

The former F5 was computed per event: (a) located non-movement events e ∈ dom(uloc) \\ M at which some
handling unit's before_{loc^k} is neither ⊥ nor uloc(e), and (b) movements at which every handling unit was
already at the target. G-AS3 (`overview/concepts/General Concepts and Notations.md`) defines (a) per
hu-event relation for every non-movement event, comparing ploc^k with loc^k: `derivation.flags.f5a_*`;
(b) is unchanged as `derivation.flags.f5b_*`.
Kept and tested (`tests/archive/test_archive_flags.py`), but not computed by `derivation.pipeline` and not
shown on any page.

To bring it back: move the function to `derivation/flags.py`, add it to `derivation.pipeline.Flags` and
`compute_flags`, and add a badge in `overview/flag_badges.py`.
"""

import polars as pl

from ..derivation import columns as c
from ..derivation.flags import at_target


def f5_movement_disagreement(relations: pl.DataFrame, level: int) -> pl.DataFrame:
    """F5: events whose movement classification disagrees with the locations.

    (a) location change without movement: e ∈ dom(uloc) \\ M where some handling unit's
        before_{loc^k} is neither ⊥ nor uloc(e);
    (b) movement without location change: e ∈ M where every handling unit has ploc^k = uloc(e).

    Args:
        relations: Relations frame with columns event, is_movement, uloc, before^k, ploc^k.
        level: Selected level k.

    Returns:
        pl.DataFrame: Columns event, kind ("a" or "b"), sorted by event.
    """
    before = pl.col(c.before(level))
    kind_a = (
        relations.filter(pl.col(c.ULOC).is_not_null() & ~pl.col(c.IS_MOVEMENT))
        .group_by(c.EVENT)
        .agg((before.is_not_null() & (before != pl.col(c.ULOC))).fill_null(False).any().alias("flag"))
        .filter("flag")
        .select(c.EVENT, pl.lit("a").alias("kind"))
    )
    kind_b = (
        relations.filter(pl.col(c.IS_MOVEMENT))
        .group_by(c.EVENT)
        .agg(at_target(level).all().alias("flag"))
        .filter("flag")
        .select(c.EVENT, pl.lit("b").alias("kind"))
    )
    return pl.concat([kind_a, kind_b]).sort(c.EVENT)
