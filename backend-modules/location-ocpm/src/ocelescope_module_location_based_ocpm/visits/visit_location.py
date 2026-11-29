"""Visit mapping vl_V (`overview/concepts/Visits/Visit mapping.md`, "Visit Mapping": a disjoint and covering
mapping set describes a visit-based location function).

For a disjoint and covering set of visits V (a mapping set), every relation r lies in exactly one visit, so
vl_V(r) = hl of that visit is a location function E2HU -> HL ∪ {⊥}:
- vl_V(r) = \\hat{hl}(r) iff r is conforming in its visit;
- a ⊥ relation inside an excursion gets the visit's hl; the relations of a ⊥ visit get ⊥.
The maximal visits V_max are in general neither (e.g. (e8, b1) lies in m2 (A) and m4 (T)), so `visit_location`
refuses them.

The agreement under vl_V and its metrics (p^e_agr, N^e_agr,lost, N^e_agr,gain) are archived
(`archive/visits/visit_agreement.py`).
"""

import polars as pl

from ..derivation import columns as c
from . import columns as v
from .sequence import expand_intervals

#: Column of vl_V in the relations.
VISIT_LOCATION = "vl"


def visit_location(
    relations: pl.DataFrame,
    visits: pl.DataFrame,
    name: str = VISIT_LOCATION,
) -> pl.DataFrame:
    """The visit mapping vl_V: every relation gets the high-level location of the unique visit containing it.

    Args:
        relations: The relations with hu and position (further columns are kept).
        visits: A disjoint and covering set of visits with hu, high_level, first_position, last_position
            (e.g. `MappingAnalysis.mapping`, or `properties.with_positions` of a hand-written set).
        name: Name of the new column.

    Returns:
        pl.DataFrame: `relations` with the column `name` (null = ⊥, for the relations of ⊥ visits), in the
        order of `relations`.

    Raises:
        ValueError: If a relation lies in several visits (V not disjoint, e.g. V_max) or in none (V not
            covering); the message names up to five such relations.
    """
    expanded = expand_intervals(
        visits.select(c.HU, v.HIGH_LEVEL, v.FIRST_POSITION, v.LAST_POSITION)
    ).select(c.HU, v.POSITION, pl.col(v.HIGH_LEVEL).alias(name))
    counts = expanded.group_by(c.HU, v.POSITION).len()
    several = counts.filter(pl.col("len") > 1)
    if several.height:
        raise ValueError(
            "vl_V needs a disjoint set of visits; relations in several visits (hu, position): "
            f"{several.sort(c.HU, v.POSITION).head(5).select(c.HU, v.POSITION).rows()}"
        )
    out = relations.join(
        expanded, on=[c.HU, v.POSITION], how="left", maintain_order="left"
    )
    covered = relations.join(counts, on=[c.HU, v.POSITION], how="anti")
    if covered.height:
        raise ValueError(
            "vl_V needs a covering set of visits; relations in no visit (hu, event): "
            f"{covered.head(5).select(c.HU, c.EVENT).rows()}"
        )
    return out
