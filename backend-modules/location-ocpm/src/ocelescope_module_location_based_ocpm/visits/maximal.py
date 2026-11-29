"""Maximal visits (`overview/concepts/Visits/Deriving Visits.md`, "Visits" and "Deriving maximal Visits").

A visit ν = (hu, hl, σ) is a stay of a handling unit at one high-level location hl ∈ HL_⊥: an infix σ of
otrace(hu) that starts when hu enters hl, ends with its last event there, and contains no excursion
longer than the excursion tolerance κ(hl) (κ(⊥) = 0) and, optionally and only in addition to κ, no
excursion at hl ∈ HL that takes longer than Δ_max (`max_excursion_duration`).
The maximal visits of hu at hl are found without enumerating infixes: take the positions of hu at hl in
order and cut wherever the gap between two consecutive ones is longer than κ(hl); every piece is one
maximal visit.

The steps, each a function of its own (all work on eager and lazy polars frames alike):
1. `add_trace_positions`: position of every relation in otrace(hu).
2. `context.add_high_level_locations`: hat-hl of every relation (agg, completed by identity).
3. `add_kappa`: κ(hat-hl) of every relation.
4. `add_gaps`: the gap g_j to the previous relation of hu at the same high-level location, i.e. the size
   of the excursion in between in events or (`count_timestamps`) in distinct timestamps (optionally
   without relations on vehicles), and `add_gap_measures`: the duration of the excursion in between (for
   the optional limit Δ_max).
5. `add_visit_ids`: whether a relation starts a new maximal visit, and the visit it belongs to at its
   own high-level location.
6. `maximal_visits`: one row per maximal visit (first, last and exit event, duration, ...), via
   `visit_table`, which builds the same table for any set of visits given as intervals.
7. `visit_relations`: one row per visit and relation r ∈ R(ν), i.e. including the relations of excursions.
`derive_maximal_visits` runs steps 1 to 6 in one call.
"""

from collections.abc import Collection, Mapping
from datetime import timedelta
from numbers import Integral

import polars as pl

from ..derivation import columns as c
from . import columns as v
from .context import Frame, add_high_level_locations
from .order import add_tie_rank
from .sequence import add_positions, at_positions, expand_intervals


def add_trace_positions(
    relations: Frame,
    processing: Collection[str] | None = None,
    movement: str = c.IS_MOVEMENT,
) -> Frame:
    """Add the position of every relation in otrace(hu), starting at 1.

    otrace(hu) orders the events of hu by time (`seq` in the concept); events with the same timestamp
    are ordered by AS4 (`order.py`): movements first, then processing operations, then the others, each
    group by event id.

    Args:
        relations: One row per hu-event relation with columns hu, time, event, `movement` (and
            is_transformation if `processing` is None).
        processing: The processing operations P as event ids, used for the tie-break; None = the
            transformation events T. Use the same P as for the waiting times.
        movement: Boolean column marking the movement events M.

    Returns:
        Frame: `relations` sorted by hu, time, tie_rank, event, with the columns tie_rank and position.
    """
    ranked = add_tie_rank(relations, processing, movement)
    return add_positions(ranked, c.HU, [c.TIME, v.TIE_RANK, c.EVENT])


def add_kappa(
    relations: Frame, kappa: int, high_level: str = v.HIGH_LEVEL
) -> Frame:
    """Add κ(hat-hl), the excursion tolerance of the relation's own high-level location.

    The concept defines one tolerance κ_max for every hl ∈ HL and κ(⊥) = 0.
    To allow one tolerance per high-level location later, only this function has to change (e.g. join
    κ from a small table with one row per high-level location).

    Args:
        relations: Relations frame with the column `high_level` (null = ⊥).
        kappa: κ_max ≥ 0, the tolerance of every high-level location; ⊥ always gets 0 (DD-V3). Always
            required (Nina, 2026-11-29): there is no "no limit"; a maximal excursion duration only comes
            on top of it.
        high_level: Column of hat-hl.

    Returns:
        Frame: `relations` with the column kappa (Int64).

    Raises:
        ValueError: If `kappa` is None, not an integer or negative.
    """
    if kappa is None or isinstance(kappa, bool) or not isinstance(kappa, Integral):
        raise ValueError(
            f"kappa (κ_max, the excursion tolerance) is always required and must be an integer ≥ 0, got {kappa!r}."
        )
    if kappa < 0:
        raise ValueError(f"The excursion tolerance must be at least 0, got {kappa}.")
    return relations.with_columns(
        pl.when(pl.col(high_level).is_null())
        .then(0)
        .otherwise(pl.lit(kappa, dtype=pl.Int64))
        .cast(pl.Int64)
        .alias(v.KAPPA)
    )


def add_gaps(
    relations: Frame,
    high_level: str = v.HIGH_LEVEL,
    location: str = "loc",
    vehicles: Collection[str] = (),
    ignore_vehicles: bool = False,
    count_timestamps: bool = False,
) -> Frame:
    """Add the gap before every relation: the size of the excursion since the previous relation of the
    handling unit at the same high-level location, as compared with the tolerance κ.

    Concept (`overview/concepts/Visits/Deriving Visits.md`, size |ξ|_κ of an excursion and gap g_j): by
    default the size counts the events in between, so the gap is g_j = p_j - p_{j-1} - 1, with p_{j-1} the
    position of the previous relation of the same handling unit at the same high-level location (⊥ counts
    as one location here). With `count_timestamps` (DD-V1), the size is the number of distinct timestamps of
    the events in between instead, so several events at the same time count once.
    With `ignore_vehicles` (Nina, 2026-10-31), relations on a vehicle (loc ∈ V) in between do not count,
    even if the vehicle maps to another high-level location; so a trip on a truck that is not part of hl
    does not use up the tolerance (with `count_timestamps`: only the timestamps of the other events count).
    Gaps before ⊥ relations always count every event, since visits to ⊥ allow no excursions (κ(⊥) = 0
    behaves the same in both modes: any event in between cuts).
    The first relation of a handling unit at a high-level location has no gap (null).

    Example: A1 at 1:00, then B1 and B2 both at 2:00, then A1 at 3:00 (A1, A2 → A; B1, B2 → B): the
    gap before the second A1 is 2 (events) or 1 (timestamps); with κ = 1 only the timestamp mode keeps
    one visit to A.

    How it works: w = 0 for relations that do not count, 1 otherwise; with C the cumulative sum of w per
    handling unit, the counted events strictly between p_{j-1} and p_j are n = C(p_j) - w(p_j) - C(p_{j-1})
    (with w = 1 everywhere this is p_j - p_{j-1} - 1). For the timestamps, r is the dense rank of the time
    among the counted relations of the handling unit (the trace is sorted by time, so the counted
    timestamps between two positions are consecutive ranks); the gap is r(last counted relation before
    p_j) - r(first counted relation after p_{j-1}) + 1, and 0 if n = 0.

    Args:
        relations: Output of `add_trace_positions` with the columns `high_level` and `location`.
        high_level: Column of hat-hl.
        location: Column of loc (only used with `ignore_vehicles`).
        vehicles: The set V (only used with `ignore_vehicles`).
        ignore_vehicles: True = relations on a vehicle do not count towards the gap (default False:
            they count).
        count_timestamps: True = the gap is the number of distinct timestamps of the counted events in
            between; default False: the number of counted events.

    Returns:
        Frame: `relations` with the column gap (null for the first relation at a high-level location).
    """
    if ignore_vehicles:
        weight = (~pl.col(location).is_in(list(vehicles)).fill_null(False)).cast(
            pl.Int64
        )
    else:
        weight = pl.repeat(1, pl.len(), dtype=pl.Int64)
    out = relations.with_columns(weight.alias("_w")).with_columns(
        (pl.col("_w").cum_sum().over(c.HU, order_by=v.POSITION) - pl.col("_w")).alias(
            "_c"
        )
    )
    # `over` puts all nulls (⊥) of a handling unit into one group, so ⊥ needs no stand-in value.
    group = (c.HU, high_level)
    previous_c = (
        (pl.col("_c") + pl.col("_w")).shift(1).over(*group, order_by=v.POSITION)
    )
    previous_p = pl.col(v.POSITION).shift(1).over(*group, order_by=v.POSITION)
    counted = pl.col("_c") - previous_c
    if count_timestamps:
        out = out.with_columns(
            pl.when(pl.col("_w") == 1)
            .then(pl.col(c.TIME))
            .rank("dense")
            .over(c.HU)
            .cast(pl.Int64)
            .alias("_r")
        ).with_columns(
            pl.col("_r").forward_fill().shift(1).over(c.HU, order_by=v.POSITION).alias("_r_last_before"),
            pl.col("_r").backward_fill().shift(-1).over(c.HU, order_by=v.POSITION).alias("_r_first_after"),
        )
        first_after_previous = pl.col("_r_first_after").shift(1).over(*group, order_by=v.POSITION)
        counted = (
            pl.when(counted == 0)
            .then(0)
            .otherwise(pl.col("_r_last_before") - first_after_previous + 1)
        )
    gap = (
        pl.when(pl.col(high_level).is_null())
        .then(pl.col(v.POSITION) - previous_p - 1)
        .otherwise(counted)
    )
    helpers = ["_w", "_c"] + (["_r", "_r_last_before", "_r_first_after"] if count_timestamps else [])
    return out.with_columns(gap.cast(pl.Int64).alias(v.GAP)).drop(helpers)


def add_gap_measures(relations: Frame, high_level: str = v.HIGH_LEVEL) -> Frame:
    """Add the duration Δ of the excursion before every relation (for the optional limit Δ_max).

    The excursion before p_j is ξ = otrace(hu)[p_{j-1} + 1 : p_j - 1] (all its events are not at hl).
    gap_duration = Δ(ξ) = time(e_{p_j}) - time(e_{p_{j-1}+1}), from its first event until the first event
    back at hl (`overview/concepts/Visits/Deriving Visits.md`, excursion box); 0 if it is empty, null for the
    first relation of a handling unit at a high-level location. Relations on vehicles always count here
    (`ignore_vehicles` only concerns the size of the excursion).
    Example (running example, Level 3): c1 at A, then e7 at B1 (7:00) and e8 on T, back at A with e9 (9:00):
    gap_duration of (e9, c1) = 2 h.

    How it works: the time of the next relation in the trace is taken at p_{j-1} and shifted per (hu, hl).

    Args:
        relations: Output of `add_trace_positions` with the column `high_level`.
        high_level: Column of hat-hl.

    Returns:
        Frame: `relations` with the column gap_duration (duration).
    """
    group = (c.HU, high_level)
    out = relations.with_columns(
        pl.col(c.TIME).shift(-1).over(c.HU, order_by=v.POSITION).alias("_time_after"),
    )
    previous_p = pl.col(v.POSITION).shift(1).over(*group, order_by=v.POSITION)
    first_time = pl.col("_time_after").shift(1).over(*group, order_by=v.POSITION)
    empty = (pl.col(v.POSITION) - previous_p - 1) == 0
    zero = pl.col(c.TIME) - pl.col(c.TIME)
    return out.with_columns(
        pl.when(empty)
        .then(zero)
        .otherwise(pl.col(c.TIME) - first_time)
        .alias(v.GAP_DURATION),
    ).drop("_time_after")


def add_visit_ids(
    relations: Frame,
    high_level: str = v.HIGH_LEVEL,
    max_excursion_duration: timedelta | None = None,
) -> Frame:
    """Number the maximal visits and assign every relation to the one at its own high-level location.

    A relation p_j starts a new maximal visit iff (`overview/concepts/Visits/Deriving Visits.md`) it is the
    first one of its handling unit at its high-level location (j = 1, gap null), or the excursion before it
    is too large, g_j > κ(hl) (gap, `add_gaps`, in events or in timestamps), or, only if
    `max_excursion_duration` is given and only for hl ∈ HL, it takes too long, d_j > Δ_max (gap_duration,
    `add_gap_measures`). Δ_max is only an additional limit to κ, never instead of it.
    At ⊥ the tolerance is always 0 (DD-V3): any relation in between cuts.
    Counting these starts per handling unit and high-level location numbers the visits; the visit ids
    are then numbered 1, 2, ... over all visits, ordered by handling unit and first position.

    Every relation lies in exactly one maximal visit at its own high-level location (the one with this
    id); it can lie in further maximal visits at other high-level locations as part of their excursions
    (see `visit_relations`).

    Args:
        relations: Output of `add_gaps` with the columns kappa and `high_level` (and of `add_gap_measures`
            if `max_excursion_duration` is given).
        high_level: Column of hat-hl.
        max_excursion_duration: Δ_max, the maximum duration of an excursion at hl ∈ HL, in addition to κ;
            None = no limit (Δ_max = ∞).

    Returns:
        Frame: `relations` with the columns starts_visit (bool) and visit_id (Int64).
    """
    located = pl.col(high_level).is_not_null()
    starts = pl.col(v.GAP).is_null() | (pl.col(v.GAP) > pl.col(v.KAPPA)).fill_null(
        False
    )
    if max_excursion_duration is not None:
        starts = starts | (
            located & (pl.col(v.GAP_DURATION) > max_excursion_duration)
        ).fill_null(False)
    number = starts.cum_sum().over(c.HU, high_level, order_by=v.POSITION)
    # First position of the visit of each relation, then a dense rank over (hu, first position).
    first = pl.col(v.POSITION).min().over(c.HU, high_level, number)
    visit_id = pl.struct(pl.col(c.HU), first).rank("dense").cast(pl.Int64)
    return relations.with_columns(starts.alias(v.STARTS_VISIT)).with_columns(
        visit_id.alias(v.VISIT_ID)
    )


#: Columns computed by `visit_table`, in this order (after visit_id and the interval columns).
VISIT_TABLE_COLUMNS = [
    v.FIRST_EVENT,
    v.LAST_EVENT,
    v.EXIT_EVENT,
    v.ENTRY_TIME,
    v.LAST_TIME,
    v.EXIT_TIME,
    v.ENDS_TRACE,
    v.DURATION,
    v.N_RELATIONS,
    v.N_AT_LOCATION,
    v.INTERRUPTED,
]


def visit_table(
    intervals: Frame, relations: Frame, high_level: str = v.HIGH_LEVEL
) -> Frame:
    """The visits table of ANY set of visits given as intervals of the traces.

    Used for the maximal visits (`maximal_visits`), for the visits of a mapping set
    (`visit_mapping.segments.mapping_visits`) and for hand-written visit sets, so every visit set has the
    same columns.

    Columns:
    - visit_id (kept if given, else 1, 2, ... in hu and position order), then the columns of `intervals`;
    - first_event e_i (= entry event e_in), last_event e_k;
    - exit_event e_out = otrace(hu)[k+1], or e_k if the trace ends with the visit (then ends_trace is true);
    - entry_time, last_time, exit_time, and duration d = time(e_out) - time(e_in);
    - n_relations = |σ| = k - i + 1, n_at_location = |R_hl(ν)|, and interrupted (R(ν) ≠ R_hl(ν)).

    Bounds of the duration (concept, "Visit duration"): if the visit ends with the trace, d is a lower
    bound; if the exit event is not a movement, the departure lies between e_k and e_out, so d is an
    upper bound. Both are left to the reader of the table (columns ends_trace and the exit event).

    How it works: the events and times are looked up at the first, last and last + 1 position of each
    interval (`sequence.at_positions`); n_at_location counts the conforming rows of `visit_relations`.

    Args:
        intervals: One row per visit with hu, high_level (null = ⊥), first_position, last_position, and
            optionally visit_id and further columns (kept).
        relations: The relations with hu, position, event, time and `high_level`.
        high_level: Column of hat-hl in `relations`.

    Returns:
        Frame: One row per visit, sorted by visit_id.
    """
    names = intervals.collect_schema().names()
    if v.VISIT_ID not in names:
        intervals = (
            intervals.sort(c.HU, v.FIRST_POSITION)
            .with_row_index(v.VISIT_ID, offset=1)
            .with_columns(pl.col(v.VISIT_ID).cast(pl.Int64))
        )
        names = [v.VISIT_ID, *names]
    else:
        names = [v.VISIT_ID, *(n for n in names if n != v.VISIT_ID)]
    rel = relations.select(c.HU, v.POSITION, c.EVENT, c.TIME, high_level)
    out = at_positions(
        intervals, rel, v.FIRST_POSITION, {c.EVENT: v.FIRST_EVENT, c.TIME: v.ENTRY_TIME}
    )
    out = at_positions(
        out, rel, v.LAST_POSITION, {c.EVENT: v.LAST_EVENT, c.TIME: v.LAST_TIME}
    )
    out = at_positions(
        out,
        rel,
        v.LAST_POSITION,
        {c.EVENT: "_next_event", c.TIME: "_next_time"},
        offset=1,
    )
    conforming = (
        visit_relations(
            rel,
            intervals.select(
                v.VISIT_ID, c.HU, v.HIGH_LEVEL, v.FIRST_POSITION, v.LAST_POSITION
            ),
            high_level,
        )
        .group_by(v.VISIT_ID)
        .agg(pl.col(v.AT_LOCATION).sum().cast(pl.Int64).alias(v.N_AT_LOCATION))
    )
    n_relations = pl.col(v.LAST_POSITION) - pl.col(v.FIRST_POSITION) + 1
    return (
        out.join(conforming, on=v.VISIT_ID, how="left")
        .with_columns(
            pl.col("_next_event").is_null().alias(v.ENDS_TRACE),
            pl.col("_next_event").fill_null(pl.col(v.LAST_EVENT)).alias(v.EXIT_EVENT),
            pl.col("_next_time").fill_null(pl.col(v.LAST_TIME)).alias(v.EXIT_TIME),
            n_relations.cast(pl.Int64).alias(v.N_RELATIONS),
            pl.col(v.N_AT_LOCATION).fill_null(0),
        )
        .with_columns(
            (pl.col(v.EXIT_TIME) - pl.col(v.ENTRY_TIME)).alias(v.DURATION),
            (pl.col(v.N_RELATIONS) > pl.col(v.N_AT_LOCATION)).alias(v.INTERRUPTED),
        )
        .select(*names, *VISIT_TABLE_COLUMNS)
        .sort(v.VISIT_ID)
    )


def maximal_visits(relations: Frame, high_level: str = v.HIGH_LEVEL) -> Frame:
    """One row per maximal visit ν = (hu, hl, otrace(hu)[i:k]).

    The relations of one visit id are exactly the visit's relations at its own hl, so the interval is
    [min position, max position] of the visit id; all further columns come from `visit_table`.

    Args:
        relations: Output of `add_visit_ids` (all relations of every handling unit, not only some).
        high_level: Column of hat-hl.

    Returns:
        Frame: visit_id, hu, high_level (null = ⊥ visit), kappa, first_position, last_position and the
        columns of `visit_table`; sorted by visit_id.
    """
    intervals = relations.group_by(v.VISIT_ID).agg(
        pl.col(c.HU).first(),
        pl.col(high_level).first().alias(v.HIGH_LEVEL),
        pl.col(v.KAPPA).first(),
        pl.col(v.POSITION).min().cast(pl.Int64).alias(v.FIRST_POSITION),
        pl.col(v.POSITION).max().cast(pl.Int64).alias(v.LAST_POSITION),
    )
    return visit_table(intervals, relations, high_level)


def visit_relations(
    relations: Frame, visits: Frame, high_level: str = v.HIGH_LEVEL
) -> Frame:
    """One row per visit and relation r ∈ R(ν), i.e. every relation of the visit's infix σ.

    Relations of excursions appear once for every visit they lie in, so a relation can appear several
    times (once with its own maximal visit, and once per visit at another location around it).
    Works for any set of visits given by hu, first and last position (not only maximal ones).

    How it works: each visit is expanded to the positions first_position, ..., last_position
    (`sequence.expand_intervals`) and joined with the relations on (hu, position); the cost is linear in
    the size of the result.

    Args:
        relations: Relations frame with columns hu, position, `high_level` and any further columns
            (event, time, loc, ...), which are kept; a visit_id column of the relations is dropped, since
            the visit id of the row is the one of `visits`.
        visits: One row per visit with columns visit_id, hu, high_level, first_position, last_position.
        high_level: Column of hat-hl in `relations`.

    Returns:
        Frame: The relation columns plus visit_id, visit_high_level, first_position, last_position and
        at_location (hat-hl(r) = hl, where ⊥ = ⊥ counts as true), sorted by visit_id and position.
    """
    expanded = expand_intervals(
        visits.select(
            v.VISIT_ID,
            c.HU,
            pl.col(v.HIGH_LEVEL).alias(v.VISIT_HIGH_LEVEL),
            v.FIRST_POSITION,
            v.LAST_POSITION,
        )
    )
    names = relations.collect_schema().names()
    rel = relations.drop(v.VISIT_ID) if v.VISIT_ID in names else relations
    return (
        expanded.with_columns(pl.col(v.POSITION).cast(pl.Int64))
        .join(
            rel.with_columns(pl.col(v.POSITION).cast(pl.Int64)), on=[c.HU, v.POSITION]
        )
        .with_columns(
            pl.col(high_level)
            .eq_missing(pl.col(v.VISIT_HIGH_LEVEL))
            .alias(v.AT_LOCATION)
        )
        .sort(v.VISIT_ID, v.POSITION)
    )


def derive_maximal_visits(
    relations: Frame,
    location: str = "loc",
    agg: Mapping[str, str] | None = None,
    kappa: int = 0,
    vehicles: Collection[str] = (),
    ignore_vehicles: bool = False,
    processing: Collection[str] | None = None,
    max_excursion_duration: timedelta | None = None,
    count_timestamps: bool = False,
) -> tuple[Frame, Frame]:
    """All maximal visits V_max in one call (steps 1 to 6).

    Args:
        relations: One row per hu-event relation with columns hu, event, time, is_movement and `location`
            (and is_transformation if `processing` is None), e.g. a saved
            level mapping (`derivation.level_files.load_level_mapping`) or `Derivation.relations`.
        location: Column of the current location loc (null = ⊥), e.g. "loc" or "loc^3".
        agg: Location mapping L -> HL (partial, completed by identity); None = identity.
        kappa: κ_max ≥ 0, the maximum size of an excursion at every high-level location (κ(⊥) = 0);
            always required (None raises a ValueError, `add_kappa`).
        vehicles: The set V (only used with `ignore_vehicles`).
        ignore_vehicles: True = relations on a vehicle do not count towards the tolerance (see
            `add_gaps`); default False.
        processing: The processing operations P as event ids, only used to order events with the same
            timestamp (AS4, `add_trace_positions`); None = the transformation events T.
        max_excursion_duration: Optional Δ_max, only in addition to κ: maximum duration of an excursion
            ξ = σ[a:b] at hl ∈ HL, Δ(ξ) = time(σ[b+1]) - time(σ[a]) (its first event until the first event
            back at hl); None = no limit.
            Example (`data/mapping_example`, κ = 3, Δ_max = 2 h): b6's visit to A e26-e30 splits into e26 and
            e30, b1's visit to T e8-e14 into e8 and e13-e14.
        count_timestamps: DD-V1. False (default) = κ limits the number of events of an excursion; True = the
            number of distinct timestamps of its events (`add_gaps`).

    Returns:
        tuple[Frame, Frame]: The relations with the columns tie_rank, high_level, position, kappa, gap,
        gap_duration, starts_visit and visit_id; and the maximal visits (see `maximal_visits`).

    Raises:
        ValueError: If `kappa` is None or negative (`add_kappa`).
    """
    rel = add_trace_positions(relations, processing)
    rel = add_high_level_locations(rel, location, agg)
    rel = add_kappa(rel, kappa)
    rel = add_gaps(
        rel,
        location=location,
        vehicles=vehicles,
        ignore_vehicles=ignore_vehicles,
        count_timestamps=count_timestamps,
    )
    rel = add_gap_measures(rel)
    rel = add_visit_ids(rel, max_excursion_duration=max_excursion_duration)
    return rel, maximal_visits(rel)
