"""Properties of visits and of sets of visits, for ANY set of visits (concept note
`overview/concepts/Visit Mappings.md`, "Properties", "Sets of visits" and "identifying shifts").

Every function takes a visits table with at least visit_id, hu, high_level, first_position, last_position
(e.g. the maximal visits, the visits of a mapping set, or a hand-written table, see `with_positions`) and,
where needed, its visit relations (`maximal.visit_relations`, with `shifts.add_stops`). The same functions
are used for V_max and for mapping sets (and by the archived `archive.visit_mapping.metrics`).

Per visit (`visit_properties`):
- trivial: |σ| = 1;
- interrupted: R(ν) ≠ R_hl(ν);
- kind: "⊥ visit" (hl = ⊥), "stay" (has a stop), "vehicle visit" (L_¬v(ν) = ∅) or "transferring visit"
  (no stop, L_¬v(ν) ≠ ∅); `kind_of` is the same rule for one visit in Python (used by the global strategies);
- counts: relations not at hl, relations on a vehicle, processing relations at hl, excursions;
- contained (ν ⊑ ν' for another ν'), contains (another visit is contained in ν), overlapping (ν ∥ ν'),
  relative to the visit set itself (`visit_pairs`).

Per handling unit (`set_properties`): disjoint, hl-disjoint, covering. The set metrics (N^ν, p^r_cov, ...)
are archived in `archive/visits/set_metrics.py`.
"""

from collections.abc import Collection

import polars as pl

from ..derivation import columns as c
from . import columns as v
from .context import Frame
from .sequence import CONTAINED_IN, OTHER, OVERLAPS, RELATION, interval_pairs

#: Kinds of a visit.
STAY = "stay"
VEHICLE_VISIT = "vehicle visit"
TRANSFERRING_VISIT = "transferring visit"
BOTTOM_VISIT = "⊥ visit"
KINDS = (STAY, VEHICLE_VISIT, TRANSFERRING_VISIT, BOTTOM_VISIT)

#: Columns of `visit_properties`.
KIND = "kind"
IS_TRIVIAL = "is_trivial"
N_NOT_AT_LOCATION = "n_not_at_location"
N_VEHICLE_RELATIONS = "n_vehicle_relations"
N_PROCESSING_AT_LOCATION = "n_processing_at_location"
N_EXCURSIONS = "n_excursions"
IS_CONTAINED = "is_contained"
CONTAINS = "contains"
IS_OVERLAPPING = "is_overlapping"
PROPERTY_COLUMNS = [
    KIND,
    IS_TRIVIAL,
    v.INTERRUPTED,
    N_NOT_AT_LOCATION,
    N_VEHICLE_RELATIONS,
    N_PROCESSING_AT_LOCATION,
    N_EXCURSIONS,
    IS_CONTAINED,
    CONTAINS,
    IS_OVERLAPPING,
]

#: Columns of `set_properties` (one row per handling unit).
IS_DISJOINT = "is_disjoint"
IS_HL_DISJOINT = "is_hl_disjoint"
IS_COVERING = "is_covering"


def kind_of(high_level: str | None, has_stop: bool, has_non_vehicle: bool) -> str:
    """The kind of one visit (Python version of `kind_expr`).

    Args:
        high_level: hl of the visit (None = ⊥).
        has_stop: The visit has a stop (a relation at hl not on a vehicle).
        has_non_vehicle: Some located relation of the visit is not on a vehicle (L_¬v(ν) ≠ ∅).

    Returns:
        str: "⊥ visit", "stay", "vehicle visit" or "transferring visit".
    """
    if high_level is None:
        return BOTTOM_VISIT
    if has_stop:
        return STAY
    return TRANSFERRING_VISIT if has_non_vehicle else VEHICLE_VISIT


def kind_expr(
    high_level: pl.Expr, has_stop: pl.Expr, has_non_vehicle: pl.Expr
) -> pl.Expr:
    """The kind of a visit as a polars expression (same rule as `kind_of`).

    Args:
        high_level: hl of the visit (null = ⊥).
        has_stop: Boolean: the visit has a stop.
        has_non_vehicle: Boolean: L_¬v(ν) ≠ ∅.

    Returns:
        pl.Expr: The kind (string).
    """
    return (
        pl.when(high_level.is_null())
        .then(pl.lit(BOTTOM_VISIT))
        .when(has_stop)
        .then(pl.lit(STAY))
        .when(has_non_vehicle)
        .then(pl.lit(TRANSFERRING_VISIT))
        .otherwise(pl.lit(VEHICLE_VISIT))
    )


def trivial_expr(n_relations: str = v.N_RELATIONS) -> pl.Expr:
    """Trivial visit: |σ| = 1 (concept note, "Properties").

    Args:
        n_relations: Column with |σ|.

    Returns:
        pl.Expr: Boolean.
    """
    return pl.col(n_relations) == 1


def with_positions(visits: pl.DataFrame, relations: pl.DataFrame) -> pl.DataFrame:
    """Make sure a visits table has first_position, last_position and visit_id.

    Lets every function here take a hand-written visit set given by its first and last event.

    Args:
        visits: One row per visit with hu, high_level and either first_position, last_position or
            first_event, last_event.
        relations: Relations with hu, event, position.

    Returns:
        pl.DataFrame: `visits` with the positions (looked up from the events if missing) and a visit_id
        (1, 2, ... in hu and position order if missing).
    """
    out = visits
    if v.FIRST_POSITION not in out.columns or v.LAST_POSITION not in out.columns:
        pos = relations.select(c.HU, c.EVENT, pl.col(v.POSITION).cast(pl.Int64))
        out = out.join(
            pos.rename({c.EVENT: v.FIRST_EVENT, v.POSITION: v.FIRST_POSITION}),
            on=[c.HU, v.FIRST_EVENT],
        ).join(
            pos.rename({c.EVENT: v.LAST_EVENT, v.POSITION: v.LAST_POSITION}),
            on=[c.HU, v.LAST_EVENT],
        )
    if v.VISIT_ID not in out.columns:
        out = (
            out.sort(c.HU, v.FIRST_POSITION)
            .with_row_index(v.VISIT_ID, offset=1)
            .with_columns(pl.col(v.VISIT_ID).cast(pl.Int64))
        )
    return out


def visit_pairs(visits: Frame) -> Frame:
    """The contained and overlapping pairs of a visit set (per handling unit).

    ν ⊑ ν' ("contained in") iff σ ⊑ σ' and ν ≠ ν'; ν ∥ ν' ("overlaps") iff they share a relation and neither
    is contained in the other. Built on `sequence.interval_pairs`.

    Args:
        visits: One row per visit with visit_id, hu, first_position, last_position.

    Returns:
        Frame: hu, visit_id, other_visit_id, relation ("contained in" / "overlaps", read: visit relation
        other), n_shared (shared relations); an overlap appears in both directions.
    """
    return interval_pairs(visits, c.HU, v.VISIT_ID, v.FIRST_POSITION, v.LAST_POSITION)


def pair_flags(visits: Frame, pairs: Frame) -> Frame:
    """Per visit: is_contained, contains, is_overlapping (from `visit_pairs`).

    Args:
        visits: One row per visit with visit_id.
        pairs: Output of `visit_pairs` for the same visits.

    Returns:
        Frame: visit_id, is_contained, contains, is_overlapping.
    """
    other = OTHER + v.VISIT_ID
    contained = pairs.filter(pl.col(RELATION) == CONTAINED_IN)
    flags = [
        (contained.select(v.VISIT_ID).unique(), IS_CONTAINED),
        (contained.select(pl.col(other).alias(v.VISIT_ID)).unique(), CONTAINS),
        (
            pairs.filter(pl.col(RELATION) == OVERLAPS).select(v.VISIT_ID).unique(),
            IS_OVERLAPPING,
        ),
    ]
    out = visits.select(v.VISIT_ID)
    for ids, name in flags:
        out = out.join(
            ids.with_columns(pl.lit(True).alias(name)), on=v.VISIT_ID, how="left"
        ).with_columns(pl.col(name).fill_null(False))
    return out


def visit_properties(
    visits: Frame,
    visit_relations: Frame,
    excursions: Frame | None = None,
    location: str = "loc",
) -> Frame:
    """The properties of every visit of any visit set.

    Args:
        visits: One row per visit with visit_id, hu, high_level, first_position, last_position, n_relations,
            n_at_location (e.g. `maximal.visit_table`).
        visit_relations: Its visit relations with on_vehicle and is_stop (`shifts.add_stops`); with the
            column is_processing_event, processing relations at hl are counted (else 0).
        excursions: Output of `excursions.excursions` for the same visits; None = n_excursions is computed
            from `visit_relations`.
        location: Column of loc.

    Returns:
        Frame: `visits` with the columns of `PROPERTY_COLUMNS` (interrupted is recomputed), sorted by
        visit_id.
    """
    from .excursions import excursion_counts
    from .excursions import excursions as find_excursions

    names = visit_relations.collect_schema().names()
    processing = (
        pl.col(v.IS_PROCESSING_EVENT)
        if v.IS_PROCESSING_EVENT in names
        else pl.lit(False)
    )
    at_hl = pl.col(v.AT_LOCATION) & pl.col(v.VISIT_HIGH_LEVEL).is_not_null()
    per_visit = visit_relations.group_by(v.VISIT_ID).agg(
        pl.col(v.ON_VEHICLE).sum().cast(pl.Int64).alias(N_VEHICLE_RELATIONS),
        (processing & at_hl).sum().cast(pl.Int64).alias(N_PROCESSING_AT_LOCATION),
        pl.col(v.IS_STOP).any().alias("_has_stop"),
        (pl.col(location).is_not_null() & ~pl.col(v.ON_VEHICLE))
        .any()
        .alias("_has_non_vehicle"),
    )
    if excursions is None:
        excursions = find_excursions(visit_relations)
    pairs = visit_pairs(visits)
    return (
        visits.drop(
            [col for col in PROPERTY_COLUMNS if col in visits.collect_schema().names()]
        )
        .join(per_visit, on=v.VISIT_ID, how="left")
        .join(excursion_counts(visits, excursions), on=v.VISIT_ID, how="left")
        .join(pair_flags(visits, pairs), on=v.VISIT_ID, how="left")
        .with_columns(
            kind_expr(
                pl.col(v.HIGH_LEVEL), pl.col("_has_stop"), pl.col("_has_non_vehicle")
            ).alias(KIND),
            trivial_expr().alias(IS_TRIVIAL),
            (pl.col(v.N_RELATIONS) > pl.col(v.N_AT_LOCATION)).alias(v.INTERRUPTED),
            (pl.col(v.N_RELATIONS) - pl.col(v.N_AT_LOCATION)).alias(N_NOT_AT_LOCATION),
        )
        .drop("_has_stop", "_has_non_vehicle")
        .sort(v.VISIT_ID)
    )


def set_properties(
    visits: Frame,
    visit_relations: Frame,
    relations: Frame,
    pairs: Frame | None = None,
) -> Frame:
    """Per handling unit: is its visit set V(hu) disjoint, hl-disjoint, covering?

    - disjoint: no visit contained or overlapping, i.e. every relation lies in at most one visit;
    - hl-disjoint: every relation lies in R_hl of at most one visit;
    - covering: every relation of hu lies in some visit.
    Handling units of `relations` without any visit get false for covering and null for the others.

    Args:
        visits: The visit set.
        visit_relations: Its visit relations.
        relations: All relations E2HU (hu, position).
        pairs: Output of `visit_pairs`; None = computed.

    Returns:
        Frame: hu, n_visits, is_disjoint, is_hl_disjoint, is_covering; sorted by hu.
    """
    if pairs is None:
        pairs = visit_pairs(visits)
    per_hu_visits = visits.group_by(c.HU).agg(pl.len().cast(pl.Int64).alias("n_visits"))
    not_disjoint = (
        pairs.select(c.HU).unique().with_columns(pl.lit(False).alias(IS_DISJOINT))
    )
    hl_shared = (
        visit_relations.filter(pl.col(v.AT_LOCATION))
        .group_by(c.HU, v.POSITION)
        .agg(pl.len().alias("_n"))
        .filter(pl.col("_n") > 1)
        .select(c.HU)
        .unique()
        .with_columns(pl.lit(False).alias(IS_HL_DISJOINT))
    )
    covered = visit_relations.select(c.HU, v.POSITION).unique()
    uncovered = (
        relations.select(c.HU, pl.col(v.POSITION).cast(pl.Int64))
        .join(
            covered.with_columns(pl.col(v.POSITION).cast(pl.Int64)),
            on=[c.HU, v.POSITION],
            how="anti",
        )
        .select(c.HU)
        .unique()
        .with_columns(pl.lit(False).alias(IS_COVERING))
    )
    all_hus = relations.select(c.HU).unique()
    return (
        all_hus.join(per_hu_visits, on=c.HU, how="left")
        .join(not_disjoint, on=c.HU, how="left")
        .join(hl_shared, on=c.HU, how="left")
        .join(uncovered, on=c.HU, how="left")
        .with_columns(
            pl.col("n_visits").fill_null(0),
            *(
                pl.when(pl.col("n_visits") > 0)
                .then(pl.col(col).fill_null(True))
                .alias(col)
                for col in (IS_DISJOINT, IS_HL_DISJOINT)
            ),
            (pl.col(IS_COVERING).fill_null(True) & (pl.col("n_visits") > 0)).alias(
                IS_COVERING
            ),
        )
        .select(c.HU, "n_visits", IS_DISJOINT, IS_HL_DISJOINT, IS_COVERING)
        .sort(c.HU)
    )


def rq_h1_violations(
    relations: Frame, column: str = v.HIGH_LEVEL, time: str = c.TIME
) -> Frame:
    """Flag RQ-H1: relations of a handling unit with the same timestamp but different locations.

    RQ-H1 (`overview/concepts/Visits/Deriving Visits.md`, ^rq-h1): all relations of a handling unit with the same timestamp have the same
    (high-level) location. It holds at Levels 1 to 3 by construction; at Level 0, tied relations can differ
    in being located or not (null counts as a value of its own here).

    Args:
        relations: Relations with hu, event, `time` and `column`.
        column: The location column to compare, e.g. "high_level" (default) or "loc".
        time: Timestamp column.

    Returns:
        Frame: One row per violating (hu, time): hu, time, events (sorted list), values (sorted distinct
        values of `column`, null included); empty if RQ-H1 holds.
    """
    return (
        relations.group_by(c.HU, time)
        .agg(
            pl.col(c.EVENT).sort().alias("events"),
            pl.col(column).unique().sort(nulls_last=True).alias("values"),
            pl.col(column).n_unique().alias("_n"),
        )
        .filter(pl.col("_n") > 1)
        .drop("_n")
        .sort(c.HU, time)
    )


def flag_rq_h1(relations: Frame, column: str = v.HIGH_LEVEL) -> bool:
    """True if RQ-H1 holds (no violations, `rq_h1_violations`).

    Args:
        relations: Relations with hu, event, time and `column`.
        column: The location column to compare.

    Returns:
        bool: True if no handling unit has relations with the same timestamp at different locations.
    """
    found = rq_h1_violations(relations, column)
    if isinstance(found, pl.LazyFrame):
        found = found.collect()
    return found.height == 0


def located_processing(
    relations: Frame, processing: Collection[str] | None = None
) -> Frame:
    """Per handling unit: number of located processing relations (e ∈ P and hat-hl ≠ ⊥).

    Args:
        relations: Relations with hu, event, high_level (and is_transformation if `processing` is None).
        processing: The processing operations P as event ids; None = the transformation events T.

    Returns:
        Frame: hu, n_located_processing.
    """
    from .order import processing_flag

    return relations.group_by(c.HU).agg(
        (processing_flag(processing) & pl.col(v.HIGH_LEVEL).is_not_null())
        .sum()
        .cast(pl.Int64)
        .alias("n_located_processing")
    )
