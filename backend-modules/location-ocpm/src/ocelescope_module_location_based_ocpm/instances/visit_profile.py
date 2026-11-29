"""Visit columns of the HU profile and the visits of an unfolded row (Nina, 2026-11-29: "Add information on visits to
the instance page"; draft, the columns are Claude's suggestion).

The visits are those of the settings bar (`visit_jobs.VisitResults`): the maximal visits V_max and the mapping set
V_map (`overview/concepts/Visits/Visit mapping.md`).

- `visit_profile`: one row per handling unit with the visit columns (`VISIT_COLUMNS`).
- `hu_visits`: the visits of one handling unit (both sets), for its unfolded row.
- `visit_trace_figure`: the visit traces of some handling units: ℓ, high-level location, maximal and resolved visits
  (`visits.trace_figure`).
Documented in `docs/pages/instances.md`, section "Visits".
"""

from collections.abc import Sequence

import plotly.graph_objects as go
import polars as pl

from ocelescope_module_location_based_ocpm.derivation import columns as c
from ocelescope_module_location_based_ocpm.visits import columns as v
from ocelescope_module_location_based_ocpm.visits.pipeline import VisitAnalysis
from ocelescope_module_location_based_ocpm.visits.trace_figure import (
    Axis,
    relations_for_figure,
    trace_figure,
)

#: The visit columns of the profile, in table order, with their meaning.
VISIT_COLUMNS: dict[str, str] = {
    "n_maximal_visits": "|V_max(hu)|: maximal visits of the handling unit",
    "n_contained_visits": "Maximal visits contained in another maximal visit of the handling unit",
    "n_overlapping_visits": "Maximal visits overlapping another maximal visit of the handling unit",
    "n_visits": "|V_map(hu)|: visits of the mapping set (the final visits)",
    "n_interrupted_visits": "Visits of V_map with an absorbed excursion (some relation not at the visit's location)",
    "n_excursions": "Excursions absorbed by the visits of V_map",
    "n_native": "Relations at their own high-level location in V_map (conforming relations)",
    "native_share": "Share of the relations at their own high-level location in V_map (0..1)",
    "n_internal_shifts": "Internal shifts within the visits of V_map",
    "n_external_shifts": "External shifts within the visits of V_map",
    "n_visited_high_levels": "Distinct high-level locations of the visits of V_map (⊥ not counted)",
    "n_unlocated_visits": "Visits of V_map to ⊥",
    "longest_visit": "Duration of the longest visit of V_map (seconds)",
    "main_high_level": "High-level location of V_map where the handling unit spends the most time",
}


def visit_profile(maximal: VisitAnalysis, resolved: VisitAnalysis) -> pl.DataFrame:
    """The visit columns of the HU profile: one row per handling unit with visits.

    Example (running example, κ_max = 2, S5 with λ = 0.75): c1 has 3 maximal visits (one to A overlapping one to T,
    and the visit to B contained in the one to A) and 2 visits in V_map, A (e3 to e11, absorbing ⟨e7, e8⟩) and
    T (e13, e14).

    Args:
        maximal: The analysis of V_max.
        resolved: The analysis of V_map.

    Returns:
        pl.DataFrame: Column hu and the columns of `VISIT_COLUMNS`.
    """
    mx = maximal.visits.group_by(c.HU).agg(
        pl.len().cast(pl.Int64).alias("n_maximal_visits"),
        pl.col("is_contained").fill_null(False).sum().cast(pl.Int64).alias("n_contained_visits"),
        pl.col("is_overlapping").fill_null(False).sum().cast(pl.Int64).alias("n_overlapping_visits"),
    )
    visits = resolved.visits.with_columns(
        (pl.col(v.DURATION).dt.total_microseconds() / 1e6).alias("_seconds")
    )
    time_at = (
        visits.filter(pl.col(v.HIGH_LEVEL).is_not_null())
        .group_by(c.HU, v.HIGH_LEVEL)
        .agg(pl.col("_seconds").sum())
        .sort(["_seconds", v.HIGH_LEVEL], descending=[True, False])
        .group_by(c.HU, maintain_order=True)
        .agg(pl.col(v.HIGH_LEVEL).first().alias("main_high_level"))
    )
    mp = visits.group_by(c.HU).agg(
        pl.len().cast(pl.Int64).alias("n_visits"),
        pl.col(v.INTERRUPTED).fill_null(False).sum().cast(pl.Int64).alias("n_interrupted_visits"),
        pl.col("n_excursions").fill_null(0).sum().cast(pl.Int64).alias("n_excursions"),
        pl.col(v.N_AT_LOCATION).sum().cast(pl.Int64).alias("n_native"),
        (pl.col(v.N_AT_LOCATION).sum() / pl.col(v.N_RELATIONS).sum()).alias("native_share"),
        pl.col("n_internal_shifts").fill_null(0).sum().cast(pl.Int64).alias("n_internal_shifts"),
        pl.col("n_external_shifts").fill_null(0).sum().cast(pl.Int64).alias("n_external_shifts"),
        pl.col(v.HIGH_LEVEL).drop_nulls().n_unique().cast(pl.Int64).alias("n_visited_high_levels"),
        pl.col(v.HIGH_LEVEL).is_null().sum().cast(pl.Int64).alias("n_unlocated_visits"),
        pl.col("_seconds").max().alias("longest_visit"),
    )
    return (
        mx.join(mp, on=c.HU, how="full", coalesce=True)
        .join(time_at, on=c.HU, how="left")
        .select(c.HU, *VISIT_COLUMNS)
        .sort(c.HU)
    )


def _seconds(column: str) -> pl.Expr:
    """A duration column as seconds."""
    return (pl.col(column).dt.total_microseconds() / 1e6).alias(column)


def hu_visits(maximal: VisitAnalysis, resolved: VisitAnalysis, hu: str) -> dict:
    """The visits of one handling unit, for its unfolded row of the HU profile.

    Args:
        maximal: The analysis of V_max.
        resolved: The analysis of V_map.
        hu: The handling unit.

    Returns:
        dict: `resolved` (the visits of V_map in trace order: visit_id, high_level, first_event, last_event,
        entry_time, exit_time, duration in seconds, n_relations, n_at_location, n_excursions, n_internal_shifts,
        n_external_shifts, kind, maximal_visit_id, locations) and `maximal` (the visits of V_max in trace order:
        visit_id, high_level, first_event, last_event, n_relations, n_at_location, interrupted, contained_in and
        overlaps: ids of the other maximal visits).
    """
    mine = pl.col(c.HU) == hu
    resolved_rows = (
        resolved.visits.filter(mine)
        .sort(v.FIRST_POSITION)
        .select(
            v.VISIT_ID,
            v.HIGH_LEVEL,
            v.FIRST_EVENT,
            v.LAST_EVENT,
            v.ENTRY_TIME,
            v.EXIT_TIME,
            _seconds(v.DURATION),
            v.N_RELATIONS,
            v.N_AT_LOCATION,
            pl.col("n_excursions").fill_null(0),
            pl.col("n_internal_shifts").fill_null(0),
            pl.col("n_external_shifts").fill_null(0),
            "kind",
            "maximal_visit_id",
            "locations",
        )
        .to_dicts()
    )
    pairs = maximal.pairs.filter(mine)

    def others(relation: str) -> pl.DataFrame:
        """Per visit the ids of the other visits it has the relation with."""
        return (
            pairs.filter(pl.col("relation") == relation)
            .group_by(v.VISIT_ID)
            .agg(pl.col("other_visit_id").sort().alias(relation.replace(" ", "_")))
        )

    maximal_rows = (
        maximal.visits.filter(mine)
        .sort(v.FIRST_POSITION)
        .select(v.VISIT_ID, v.HIGH_LEVEL, v.FIRST_EVENT, v.LAST_EVENT, v.N_RELATIONS, v.N_AT_LOCATION, v.INTERRUPTED)
        .join(others("contained in"), on=v.VISIT_ID, how="left")
        .join(others("overlaps"), on=v.VISIT_ID, how="left")
        .to_dicts()
    )
    for row in maximal_rows:
        row["contained_in"] = row.get("contained_in") or []
        row["overlaps"] = row.get("overlaps") or []
    return {"resolved": resolved_rows, "maximal": maximal_rows}


def figure_visits(maximal: VisitAnalysis, resolved: VisitAnalysis, handling_units: Sequence[str]) -> pl.DataFrame:
    """The visits of some handling units as `trace_figure` draws them: group "maximal" (ids m1, m2, ... per handling
    unit) and group "resolved" (ids v1, v2, ...).

    Args:
        maximal: The analysis of V_max.
        resolved: The analysis of V_map.
        handling_units: The handling units.

    Returns:
        pl.DataFrame: Columns hu, high_level, first_event, last_event, group, visit_id.
    """

    def group(analysis: VisitAnalysis, name: str, prefix: str) -> pl.DataFrame:
        return (
            analysis.visits.filter(pl.col(c.HU).is_in(list(handling_units)))
            .sort(c.HU, v.FIRST_POSITION)
            .select(
                c.HU,
                v.HIGH_LEVEL,
                v.FIRST_EVENT,
                v.LAST_EVENT,
                pl.lit(name).alias("group"),
                (pl.lit(prefix) + (pl.int_range(pl.len()).over(c.HU) + 1).cast(pl.String)).alias(v.VISIT_ID),
            )
        )

    return pl.concat([group(maximal, "maximal", "m"), group(resolved, "resolved", "v")])


def visit_trace_figure(
    relations: pl.DataFrame,
    maximal: VisitAnalysis,
    resolved: VisitAnalysis,
    handling_units: Sequence[str],
    location: str,
    agg: dict[str, str] | None,
    vehicles: Sequence[str] | frozenset[str],
    storage_units: Sequence[str] | frozenset[str],
    processing: Sequence[str],
    axis: Axis = "trace position",
    show_maximal: bool = True,
    show_resolved: bool = True,
) -> go.Figure:
    """The visit traces of some handling units: per handling unit its relations at ℓ (markers), its high-level
    locations (ribbon), its maximal visits (dashed outlines) and its resolved visits V_map (filled bars).

    Args:
        relations: The relations with position (`visit_jobs.VisitResults.mapping.relations`).
        maximal: The analysis of V_max.
        resolved: The analysis of V_map.
        handling_units: The handling units, top to bottom.
        location: Column of ℓ.
        agg: The high-level function of the visits (None = identity).
        vehicles: V on ℓ.
        storage_units: W on ℓ.
        processing: P (event ids).
        axis: x axis (`visits.trace_figure.Axis`).
        show_maximal: Draw the maximal visits.
        show_resolved: Draw the resolved visits (Nina, 2026-11-29: both can be hidden; with neither, only the
            relations and the high-level ribbon are drawn).

    Returns:
        go.Figure: The figure.
    """
    rel = relations_for_figure(relations, location, list(handling_units), agg, vehicles, storage_units, axis, processing)
    shown = figure_visits(maximal, resolved, handling_units)
    groups = [g for g, show in (("maximal", show_maximal), ("resolved", show_resolved)) if show]
    shown = shown.filter(pl.col("group").is_in(groups))
    return trace_figure(rel, shown, filled_groups=("resolved",), dashed_groups=("maximal",))
