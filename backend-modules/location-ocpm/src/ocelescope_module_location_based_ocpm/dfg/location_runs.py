"""Location DFG (Nina, 2026-11-29): the directly-follows graph of the page with locations as nodes instead of
activities.

Each handling unit's trace is cut into its *location runs*: maximal infixes of consecutive events after which the
handling unit is at the same location (the location column ℓ chosen on the page: loc^k for "Locations", hl^k for
"High-level locations").
Each run becomes one node occurrence named after its location (⊥ for unlocated runs).
These are exactly the maximal visits for ℓ with κ_max = 0 and the identity as high-level function, so no excursion is
absorbed.

Example (running example, Level 3, ℓ = loc): the trace of c1 gives the runs A1 (e3, e4), A2 (e5), B1 (e7), T (e8),
A2 (e9, e11), T (e13, e14), i.e. the location trace ⟨A1, A2, B1, T, A2, T⟩ with the arcs ▶ -> A1, A1 -> A2,
A2 -> B1, B1 -> T, T -> A2, A2 -> T and T -> ■.

The graph machinery of the page is reused unchanged: `location_frames` builds a `graph.LogFrames` whose events are
the runs (one synthetic event per run, activity = location, time = its first event's time), so the variant filter, the
activity selection (here: the projection on selected locations) and the arc settings all work as for activities.
Runs follow the DFG's trace order (Nina, 2026-11-29): at a handling unit's first timestamp transformation events
come first, at its last timestamp last (`traces.boundary_rank`), then the AS4 tie order.
Each run also carries its kinds (vehicle-only, processing, transforming; `location_nodes.py`) for the badges of the
location list, the default selection and the node statistics.
Documented in `docs/pages/directly-follows-graph.md`, section "Location DFG".
"""

from collections.abc import Collection

import polars as pl

from ..derivation import columns as c
from ..visits import columns as v
from ..visits.order import add_tie_rank
from . import columns as d
from .graph import LogFrames
from .location_nodes import PROCESSING, TRANSFORMATION, VEHICLE_ONLY, default_counts, kind_badges, node_stats
from .traces import BOUNDARY_RANK, boundary_rank

#: Node name of an unlocated run.
UNLOCATED = "⊥"
#: Separator of the synthetic event ids (hu#000001).
SEPARATOR = "#"
#: Digits of the run number in a synthetic event id (so that ids sort in run order).
RUN_DIGITS = 6


def location_runs(
    relations: pl.DataFrame,
    location: str,
    processing: Collection[str] | None = None,
    vehicles: Collection[str] = (),
    low_location: str | None = None,
    with_events: bool = False,
) -> pl.DataFrame:
    """The location runs of every handling unit: maximal infixes of its trace (DFG order) at the same location.

    Args:
        relations: The relations (`Derivation.relations`): columns hu, event, time, is_movement,
            is_transformation and `location` (and `low_location`).
        location: Column of ℓ.
        processing: The processing operations P (event ids), for the AS4 tie order and the kind "processing"; None =
            the transformation events.
        vehicles: The vehicles V (low-level locations), for the kind "vehicle-only".
        low_location: Column of the low-level location loc^k that `vehicles` refers to; None = `location`.
        with_events: Return the run of every relation instead (columns hu, event, run).

    Returns:
        pl.DataFrame: Columns hu, object_type, run (1-based per handling unit), location (null = ⊥), first_event,
        last_event, time (of the first event), last_time, n_events, vehicle_only, processing, transformation; sorted
        by hu and run.
    """
    low = pl.col(low_location or location)
    is_processing = pl.col(c.EVENT).is_in(list(processing)) if processing is not None else pl.col(c.IS_TRANSFORMATION)
    rows = relations.select(
        c.HU,
        c.OBJECT_TYPE,
        c.EVENT,
        c.TIME,
        c.IS_MOVEMENT,
        c.IS_TRANSFORMATION,
        pl.col(location).alias("_loc"),
        low.is_in(list(vehicles)).fill_null(False).alias("_vehicle"),
        is_processing.fill_null(False).alias("_processing"),
    )
    ordered = add_tie_rank(rows.with_columns(boundary_rank(c.HU)), processing).sort(
        c.HU, c.TIME, BOUNDARY_RANK, v.TIE_RANK, c.EVENT
    )
    first_of_hu = pl.int_range(pl.len()).over(c.HU) == 0
    changed = pl.col("_loc").ne_missing(pl.col("_loc").shift(1).over(c.HU))
    numbered = ordered.with_columns((first_of_hu | changed).cast(pl.Int64).cum_sum().over(c.HU).alias("run"))
    if with_events:
        return numbered.select(c.HU, c.EVENT, "run")
    return (
        numbered
        .group_by(c.HU, "run", maintain_order=True)
        .agg(
            pl.col(c.OBJECT_TYPE).first(),
            pl.col("_loc").first().alias("location"),
            pl.col(c.EVENT).first().alias("first_event"),
            pl.col(c.EVENT).last().alias("last_event"),
            pl.col(c.TIME).first().alias(c.TIME),
            pl.col(c.TIME).last().alias("last_time"),
            pl.len().cast(pl.Int64).alias("n_events"),
            (pl.col("_vehicle").all() & pl.col("_loc").first().is_not_null()).alias(VEHICLE_ONLY),
            pl.col("_processing").any().alias(PROCESSING),
            pl.col(c.IS_TRANSFORMATION).fill_null(False).any().alias(TRANSFORMATION),
        )
        .sort(c.HU, "run")
    )


def run_occurrences(runs: pl.DataFrame, unlocated: str = "⊥") -> pl.DataFrame:
    """The runs as an occurrence table (`location_nodes.OCCURRENCE_COLUMNS`; shifts are not defined for runs).

    Args:
        runs: `location_runs`.
        unlocated: Node name of an unlocated run.

    Returns:
        pl.DataFrame: The occurrences.
    """
    return runs.select(
        run_event_id(pl.col(c.HU), pl.col("run")).alias(c.EVENT),
        c.OBJECT_TYPE,
        pl.col("location").fill_null(unlocated).alias(c.ACTIVITY),
        VEHICLE_ONLY,
        PROCESSING,
        TRANSFORMATION,
        (pl.col("last_time") - pl.col(c.TIME)).dt.total_seconds(fractional=True).alias("duration"),
        "n_events",
        pl.lit(None, pl.Float64).alias("n_internal_shifts"),
        pl.lit(None, pl.Float64).alias("n_external_shifts"),
    )


def run_event_id(hu: pl.Expr, run: pl.Expr) -> pl.Expr:
    """The synthetic event id of a run: hu#000001 (sorts in run order)."""
    return pl.concat_str([hu, pl.lit(SEPARATOR), run.cast(pl.String).str.zfill(RUN_DIGITS)])


def location_frames(runs: pl.DataFrame, objects: pl.DataFrame, unlocated: str = UNLOCATED) -> LogFrames:
    """The frames of the location DFG: one synthetic event per location run, its activity the run's location.

    Only handling units have locations, so only their object types can be selected; there are no event categories
    and no processing operations (runs are neither movements nor transformations).

    Args:
        runs: `location_runs`.
        objects: All objects, columns object and object_type (`graph.log_frames(...).objects`).
        unlocated: Node name of an unlocated run.

    Returns:
        LogFrames: The frames for `graph.directly_follows_graph`.
    """
    events = runs.select(
        run_event_id(pl.col(c.HU), pl.col("run")).alias(c.EVENT),
        pl.col(c.TIME),
        pl.col("location").fill_null(unlocated).alias(c.ACTIVITY),
        pl.lit(False).alias(c.IS_MOVEMENT),
        pl.lit(False).alias(c.IS_TRANSFORMATION),
        pl.lit(False).alias(c.IS_PROCESSING),
    )
    hu = runs[c.HU].unique().sort()
    hu_objects = objects.filter(pl.col(d.OBJECT).is_in(hu.to_list()))
    e2o = runs.select(run_event_id(pl.col(c.HU), pl.col("run")).alias(c.EVENT), pl.col(c.HU).alias(d.OBJECT)).join(
        hu_objects, on=d.OBJECT
    )
    occurrences = run_occurrences(runs, unlocated)
    return LogFrames(
        e2o=e2o,
        events=events,
        objects=hu_objects,
        handling_units=hu.alias(c.HU),
        processing=pl.Series(c.EVENT, [], dtype=pl.String),
        categories=None,
        category_badges=kind_badges(occurrences),
        default_counts=default_counts(occurrences),
        node_stats=node_stats(occurrences),
    )
