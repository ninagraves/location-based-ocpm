"""The page "Visits" (Nina, 2026-11-29: "a draft page for the visits page in which we get an overview of the computed
visits"; draft, the content is Claude's suggestion): key numbers, one row per location and charts of the visits of
the settings bar (V_max and V_map, `visit_jobs.VisitResults`).

- `key_numbers`: sizes of V_max and V_map, handling units, excursions, shifts, unlocated and vehicle-only visits,
  durations, the share of relations at their own location, and how many handling units needed a resolution (V_max not
  disjoint).
- `location_table`: per location of V_map its visits, handling units, durations, events, interrupted visits,
  excursions, shifts and the shares of vehicle-only and processing visits, and its maximal visits.
- `overview_charts`: visits per location, visit durations, events per visit, visits per handling unit, and the
  maximal visits by their relation to the others (contained, overlapping, neither); several with a "colour by" menu
  (`location_graph.profile.coloured_figure`).
Documented in `docs/pages/visits.md`.

Example (running example, κ_max = 2, S1): V_map has the visits of c1 ⟨A, T⟩, c2 ⟨A, B⟩, c3 ⟨T, B⟩, c4 ⟨B⟩, c5 ⟨⊥⟩ and
s1 ⟨A⟩, so the location table has A (3 visits, 2 of them interrupted), B (3), T (2) and ⊥ (1).
"""

import plotly.graph_objects as go
import polars as pl

from .derivation import columns as c
from .location_graph.profile import (
    CATEGORICAL,
    COLOUR_OPTIONS,
    _layout,
    _ranked_values,
    colour_menu,
    coloured_figure,
    duration_figure,
    visit_groups,
)
from .location_graph.sequences import BOTTOM
from .visit_jobs import VisitResults
from .visits import columns as v
from .visits.properties import IS_DISJOINT

#: Locations in the chart "Visits per location" (no aggregated "other" bar; Nina, 2026-11-13).
TOP_LOCATIONS = 25


def _visits(results: VisitResults) -> pl.DataFrame:
    """V_map with the duration in seconds and the "colour by" columns (`profile.visit_groups`)."""
    visits = results.resolved.visits.with_columns((pl.col(v.DURATION).dt.total_microseconds() / 1e6).alias("seconds"))
    return visit_groups(visits, results.mapping.relations)


def key_numbers(results: VisitResults) -> dict:
    """Key numbers of the visits.

    Returns:
        dict: n_maximal, n_visits, n_handling_units, visits_per_hu (mean), n_interrupted, n_excursions,
        n_internal_shifts, n_external_shifts, n_unlocated, n_vehicle_only, n_locations, native_share, median_duration,
        mean_duration (seconds), n_resolved_handling_units (handling units whose V_max is not disjoint, so the strategy
        had to choose), seconds (computing time).
    """
    visits = _visits(results)
    units = visits[c.HU].n_unique()
    sets = results.maximal.set_properties
    resolved_units = int((~sets[IS_DISJOINT].fill_null(True)).sum()) if IS_DISJOINT in sets.columns else 0
    return dict(
        n_maximal=results.maximal.visits.height,
        n_visits=visits.height,
        n_handling_units=units,
        visits_per_hu=visits.height / units if units else None,
        n_interrupted=int(visits[v.INTERRUPTED].fill_null(False).sum()),
        n_excursions=int(visits["n_excursions"].fill_null(0).sum()),
        n_internal_shifts=int(visits["n_internal_shifts"].fill_null(0).sum()),
        n_external_shifts=int(visits["n_external_shifts"].fill_null(0).sum()),
        n_unlocated=int(visits[v.HIGH_LEVEL].is_null().sum()),
        n_vehicle_only=int((visits["vehicle_only"] == "vehicle-only").sum()),
        n_locations=visits[v.HIGH_LEVEL].drop_nulls().n_unique(),
        native_share=float(visits[v.N_AT_LOCATION].sum() / visits[v.N_RELATIONS].sum()) if visits.height else None,
        median_duration=visits["seconds"].median(),
        mean_duration=visits["seconds"].mean(),
        n_resolved_handling_units=resolved_units,
        seconds=results.seconds,
    )


def location_table(results: VisitResults) -> pl.DataFrame:
    """One row per location of V_map (⊥ for unlocated visits), most visits first.

    Returns:
        pl.DataFrame: Columns location, visits, handling_units, median_duration, mean_duration (seconds),
        median_events, interrupted_share, excursions, internal_shifts, external_shifts, vehicle_only_share,
        processing_share, maximal_visits.
    """
    visits = _visits(results).with_columns(pl.col(v.HIGH_LEVEL).fill_null(BOTTOM).alias("location"))
    maximal = (
        results.maximal.visits.group_by(pl.col(v.HIGH_LEVEL).fill_null(BOTTOM).alias("location"))
        .agg(pl.len().cast(pl.Int64).alias("maximal_visits"))
    )
    return (
        visits.group_by("location")
        .agg(
            pl.len().cast(pl.Int64).alias("visits"),
            pl.col(c.HU).n_unique().cast(pl.Int64).alias("handling_units"),
            pl.col("seconds").median().alias("median_duration"),
            pl.col("seconds").mean().alias("mean_duration"),
            pl.col(v.N_RELATIONS).median().cast(pl.Float64).alias("median_events"),
            pl.col(v.INTERRUPTED).fill_null(False).mean().alias("interrupted_share"),
            pl.col("n_excursions").fill_null(0).sum().cast(pl.Int64).alias("excursions"),
            pl.col("n_internal_shifts").fill_null(0).sum().cast(pl.Int64).alias("internal_shifts"),
            pl.col("n_external_shifts").fill_null(0).sum().cast(pl.Int64).alias("external_shifts"),
            (pl.col("vehicle_only") == "vehicle-only").mean().alias("vehicle_only_share"),
            (pl.col("processing") == "with processing").mean().alias("processing_share"),
        )
        .join(maximal, on="location", how="left")
        .with_columns(pl.col("maximal_visits").fill_null(0))
        .sort(["visits", "location"], descending=[True, False])
    )


def maximal_relations(results: VisitResults) -> pl.DataFrame:
    """The maximal visits by their relation to the other maximal visits of their handling unit.

    Returns:
        pl.DataFrame: Columns relation ("contained in another", "overlapping another", "neither"), visits.
    """
    mx = results.maximal.visits.select(
        pl.when(pl.col("is_contained").fill_null(False))
        .then(pl.lit("contained in another"))
        .when(pl.col("is_overlapping").fill_null(False))
        .then(pl.lit("overlapping another"))
        .otherwise(pl.lit("neither"))
        .alias("relation")
    )
    order = pl.DataFrame({"relation": ["neither", "overlapping another", "contained in another"]})
    return order.join(mx.group_by("relation").agg(pl.len().cast(pl.Int64).alias("visits")), on="relation", how="left").with_columns(
        pl.col("visits").fill_null(0)
    )


def locations_figure(groups: pl.DataFrame, n: int = TOP_LOCATIONS) -> go.Figure:
    """Horizontal stacked bars of the `n` locations with the most visits, with a "colour by" menu."""
    frame = groups.with_columns(pl.col(v.HIGH_LEVEL).fill_null(BOTTOM).alias("location"))
    top = frame.group_by("location").len().sort(["len", "location"], descending=[True, False]).head(n)["location"].to_list()
    frame = frame.filter(pl.col("location").is_in(top))
    fig = go.Figure()
    sizes = []
    for label, col in COLOUR_OPTIONS.items():
        values = [None] if col is None else _ranked_values(frame, col)
        for i, value in enumerate(values):
            rows = frame if col is None else frame.filter(pl.col(col).cast(pl.String) == value)
            counts = rows.group_by("location").len()
            fig.add_bar(
                y=counts["location"].to_list(),
                x=counts["len"].to_list(),
                orientation="h",
                name="all" if col is None else value,
                marker_color="#006165" if col is None else CATEGORICAL[i % len(CATEGORICAL)],
                visible=label == "nothing",
                showlegend=col is not None,
            )
        sizes.append(len(values))
    buttons, start = [], 0
    for (label, _), size in zip(COLOUR_OPTIONS.items(), sizes):
        buttons.append(dict(label=f"colour by: {label}", method="restyle", args=[{"visible": [start <= i < start + size for i in range(sum(sizes))]}]))
        start += size
    fig.update_layout(
        barmode="stack",
        yaxis=dict(categoryorder="array", categoryarray=top[::-1]),
        updatemenus=[colour_menu(buttons)],
    )
    return _layout(fig, "visits", "", height=max(260, 80 + 22 * len(top)))


def visits_per_hu(results: VisitResults) -> pl.DataFrame:
    """Per handling unit with visits: its number of visits of V_map and its object type."""
    types = results.mapping.relations.select(c.HU, c.OBJECT_TYPE).unique(c.HU)
    return (
        results.resolved.visits.group_by(c.HU)
        .agg(pl.len().cast(pl.Int64).alias("n_visits"))
        .join(types, on=c.HU, how="left")
        .with_columns(pl.col(c.OBJECT_TYPE).fill_null("?"))
    )


def overview_charts(results: VisitResults) -> list[tuple[str, str, str, go.Figure]]:
    """The charts of the page: (id, title, description, figure)."""
    groups = _visits(results)
    per_hu = coloured_figure(visits_per_hu(results), "n_visits", "histogram", {"object type": c.OBJECT_TYPE, "nothing": None})
    events = coloured_figure(groups, v.N_RELATIONS, "histogram")
    relations = maximal_relations(results)
    mx = go.Figure(go.Bar(x=relations["relation"].to_list(), y=relations["visits"].to_list(), marker_color="#006165"))
    return [
        ("locations", "Visits per location", f"The {TOP_LOCATIONS} locations with the most visits of V_map (⊥ = unlocated).", locations_figure(groups)),
        ("durations", "Visit durations", "Distribution of the durations of the visits of V_map (entry to exit).", duration_figure(groups)),
        ("events", "Events per visit", "Distribution of the relations of a visit of V_map (excursions included).", _layout(events, "events (relations) per visit", "visits")),
        ("per_hu", "Visits per handling unit", "Handling units by their number of visits of V_map.", _layout(per_hu, "visits per handling unit", "handling units")),
        ("maximal", "Maximal visits", "The maximal visits V_max by their relation to the other maximal visits of their handling unit: contained in another, overlapping another (not contained), or neither. Only the contained and overlapping ones need the strategy.", _layout(mx, "", "maximal visits")),
    ]
