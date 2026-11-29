"""ARCHIVED: metrics of a set of visits (old concept note `overview/concepts/Visit Mappings.md`, "Sets of
visits", "Metrics").

Archived 2026-11-29 (`archive/README.md`): the current concept defines the properties of visit sets
(disjoint, hl-disjoint, covering; `visits.properties.set_properties`), but no set metrics.
Notation: N counts, p shares; superscript = counted entity (ν visits, r relations, hu handling units).
"""

import polars as pl

from ...derivation import columns as c
from ...visits import columns as v
from ...visits.context import Frame
from ...visits.properties import IS_CONTAINED, IS_DISJOINT, IS_OVERLAPPING, pair_flags, set_properties, visit_pairs
from ...visits.sequence import OTHER, OVERLAPS, RELATION


def relation_counts(visit_relations: Frame) -> Frame:
    """Per relation (hu, position): in how many visits it lies, and whether it is non-conforming in one.

    Args:
        visit_relations: Visit relations (`maximal.visit_relations`) of a visit set.

    Returns:
        Frame: hu, position, n_visits, is_nonconforming (r ∈ R_nc(ν) for some ν).
    """
    return visit_relations.group_by(c.HU, v.POSITION).agg(
        pl.len().cast(pl.Int64).alias("n_visits"),
        (~pl.col(v.AT_LOCATION)).any().alias("is_nonconforming"),
    )


def overlapping_relations(visit_relations: Frame, pairs: Frame) -> Frame:
    """The relations shared by two overlapping visits, RL_∥(V).

    Args:
        visit_relations: Visit relations of the visit set.
        pairs: Output of `visit_pairs`.

    Returns:
        Frame: hu, position (unique).
    """
    overlapping = pairs.filter(pl.col(RELATION) == OVERLAPS).select(
        v.VISIT_ID, pl.col(OTHER + v.VISIT_ID)
    )
    vr = visit_relations.select(v.VISIT_ID, c.HU, v.POSITION)
    return (
        overlapping.join(vr, on=v.VISIT_ID)
        .join(
            vr.rename({v.VISIT_ID: OTHER + v.VISIT_ID}),
            on=[OTHER + v.VISIT_ID, c.HU, v.POSITION],
        )
        .select(c.HU, v.POSITION)
        .unique()
    )


#: Columns of `set_metrics`.
SET_METRIC_COLUMNS = [
    "n_visits",
    "n_relations",
    "n_covered",
    "p_cov",
    "n_interrupted",
    "p_int",
    "n_contained",
    "n_overlapping",
    "n_hus",
    "n_disjoint_hus",
    "p_dis",
    "n_in_several_visits",
    "p_several",
    "n_nonconforming",
    "p_nc",
    "n_overlapping_relations",
    "p_overlap",
]


def _share(numerator: str, denominator: str) -> pl.Expr:
    """numerator / denominator, null if the denominator is 0."""
    return pl.when(pl.col(denominator) > 0).then(
        pl.col(numerator) / pl.col(denominator)
    )


def set_metrics(
    visits: Frame,
    visit_relations: Frame,
    relations: Frame,
    by_hu: bool = False,
) -> pl.DataFrame:
    """The metrics of a set of visits (concept note, "Sets of visits", "Metrics").

    | metric | column | definition |
    |---|---|---|
    | N^ν | n_visits | number of visits |
    | p^r_cov | n_covered / n_relations, p_cov | relations in some visit / all relations E2HU |
    | N^ν_int, p^ν_int | n_interrupted, p_int | interrupted visits, / N^ν |
    | N^ν_con | n_contained | visits contained in another visit |
    | N^ν_ov | n_overlapping | visits overlapping another visit |
    | N^hu_dis, p^hu_dis | n_disjoint_hus / n_hus, p_dis | handling units whose visits are disjoint, / all hus of the relations |
    | N^r_>1, p^r_>1 | n_in_several_visits, p_several | relations in more than one visit, / all relations |
    | N^r_nc, p^r_nc | n_nonconforming, p_nc | relations non-conforming in at least one visit, / all relations |
    | p^r_∥ | n_overlapping_relations, p_overlap | relations shared by two overlapping visits, / all relations |

    Args:
        visits: The visit set (visit_id, hu, first_position, last_position, n_relations, n_at_location).
        visit_relations: Its visit relations (`maximal.visit_relations`).
        relations: All relations E2HU (hu, position).
        by_hu: False = one row for the whole set; True = one row per handling unit.

    Returns:
        pl.DataFrame: `SET_METRIC_COLUMNS` (with hu first if `by_hu`).
    """
    lazy = [
        f.lazy()
        for f in (
            visits,
            visit_relations,
            relations.select(c.HU, pl.col(v.POSITION).cast(pl.Int64)),
        )
    ]
    visits, visit_relations, rel = lazy
    pairs = visit_pairs(visits)
    flags = pair_flags(visits, pairs)
    by = [c.HU] if by_hu else []
    per_visit = visits.select(c.HU, v.VISIT_ID, v.N_RELATIONS, v.N_AT_LOCATION).join(
        flags, on=v.VISIT_ID
    )
    counts = relation_counts(visit_relations)
    overlap = overlapping_relations(visit_relations, pairs).with_columns(
        pl.lit(True).alias("_ov")
    )
    per_relation = (
        rel.join(counts, on=[c.HU, v.POSITION], how="left")
        .join(overlap, on=[c.HU, v.POSITION], how="left")
        .with_columns(
            pl.col("n_visits").fill_null(0),
            pl.col("is_nonconforming").fill_null(False),
            pl.col("_ov").fill_null(False),
        )
    )
    disjoint = set_properties(visits, visit_relations, rel, pairs).select(
        c.HU, IS_DISJOINT
    )

    def grouped(frame: pl.LazyFrame, aggs: list[pl.Expr]) -> pl.LazyFrame:
        return frame.group_by(by).agg(aggs) if by else frame.select(aggs)

    v_part = grouped(
        per_visit,
        [
            pl.len().cast(pl.Int64).alias("n_visits"),
            (pl.col(v.N_RELATIONS) > pl.col(v.N_AT_LOCATION))
            .sum()
            .cast(pl.Int64)
            .alias("n_interrupted"),
            pl.col(IS_CONTAINED).sum().cast(pl.Int64).alias("n_contained"),
            pl.col(IS_OVERLAPPING).sum().cast(pl.Int64).alias("n_overlapping"),
        ],
    )
    r_part = grouped(
        per_relation,
        [
            pl.len().cast(pl.Int64).alias("n_relations"),
            (pl.col("n_visits") > 0).sum().cast(pl.Int64).alias("n_covered"),
            (pl.col("n_visits") > 1).sum().cast(pl.Int64).alias("n_in_several_visits"),
            pl.col("is_nonconforming").sum().cast(pl.Int64).alias("n_nonconforming"),
            pl.col("_ov").sum().cast(pl.Int64).alias("n_overlapping_relations"),
        ],
    )
    d_part = grouped(
        disjoint,
        [
            pl.len().cast(pl.Int64).alias("n_hus"),
            pl.col(IS_DISJOINT)
            .fill_null(False)
            .sum()
            .cast(pl.Int64)
            .alias("n_disjoint_hus"),
        ],
    )
    if by:
        out = r_part.join(v_part, on=by, how="left").join(d_part, on=by, how="left")
    else:
        out = pl.concat([r_part, v_part, d_part], how="horizontal")
    out = out.with_columns(
        pl.col("n_visits", "n_interrupted", "n_contained", "n_overlapping").fill_null(0)
    ).with_columns(
        _share("n_covered", "n_relations").alias("p_cov"),
        _share("n_interrupted", "n_visits").alias("p_int"),
        _share("n_disjoint_hus", "n_hus").alias("p_dis"),
        _share("n_in_several_visits", "n_relations").alias("p_several"),
        _share("n_nonconforming", "n_relations").alias("p_nc"),
        _share("n_overlapping_relations", "n_relations").alias("p_overlap"),
    )
    return (
        out.select(*by, *SET_METRIC_COLUMNS).sort(by).collect()
        if by
        else out.select(SET_METRIC_COLUMNS).collect()
    )
