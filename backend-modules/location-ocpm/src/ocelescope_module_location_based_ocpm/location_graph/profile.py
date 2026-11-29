"""Location graph: the profile of a selected location (`claude_notes/location-graph.md`, section 4).

All values are about the visits ν ∈ V_map at the selected location h (or ⊥), in two steps per chart: a data function
(polars frame, usable in the notebooks) and a figure function (Plotly).

| chart | data | what it shows |
|---|---|---|
| Excursions per visit | `excursion_counts` | visits by their number of absorbed excursions |
| Shifts per visit | `shift_counts` | visits by their number of internal and external shifts |
| Visit durations | `visit_durations` | distribution of the durations (entry to exit) |
| Visits per handling unit | `visits_per_hu` | handling units by their number of visits to h, per object type |
| Entries and exits | `entries_and_exits` | where the handling units come from and go to (previous / next visit of V_map) |
| Time on excursions | `excursion_times` | distribution of the time a visit spends on excursions |
| Excursion targets | `excursion_targets` | where the excursions go, with and without vehicles |
| Handling units present | `occupancy` | how many handling units are at h over time (entries +1, exits −1) |
| Activities during visits | `visit_activities` | most frequent activities of the relations at h within the visits |

Example (running example, defaults, h = A): 3 visits (c1, c2, s1); c1's and c2's visits absorbed one excursion each
(⟨e7, e8⟩ to B and T, ⟨e8⟩ to T), so "Excursions per visit" has 1 visit with 0 and 2 with 1, and "Excursion targets"
counts T twice and B once (without vehicles: B once).
"""

from collections.abc import Collection

import plotly.graph_objects as go
import polars as pl
from plotly.subplots import make_subplots

from ..derivation import columns as c
from ..visits import columns as v
from ..visits.pipeline import VisitAnalysis
from ..visits.trace_figure import CATEGORICAL
from .sequences import BOTTOM
from .visit_dfg import at_location

#: Bars per ranking chart (no aggregated "other" bar; Nina, 2026-11-13).
TOP = 10
#: Labels of the start and end of a trace in "Entries and exits".
START, END = "▶ start of trace", "■ end of trace"
#: Primary and accent colour of the module palette.
PRIMARY, ACCENT = "#006165", "#CE108A"


def visits_at(resolved: VisitAnalysis, high_level: str | None) -> pl.DataFrame:
    """The visits of V_map at the location (None = ⊥), with the duration in seconds (column seconds).

    Args:
        resolved: The analysis of V_map.
        high_level: The location.

    Returns:
        pl.DataFrame: The rows of `VisitAnalysis.visits`.
    """
    return resolved.visits.filter(at_location(v.HIGH_LEVEL, high_level)).with_columns(
        (pl.col(v.DURATION).dt.total_microseconds() / 1e6).alias("seconds")
    )


def time_unit(seconds: pl.Series) -> tuple[str, float]:
    """A readable unit for durations: the largest of d, h, min, s below the median (s if empty).

    Example: durations of 2 h to 10 h give ("h", 3600).
    """
    median = seconds.drop_nulls().median() if seconds.drop_nulls().len() else 0
    for unit, size in (("d", 86400.0), ("h", 3600.0), ("min", 60.0)):
        if median and median >= size:
            return unit, size
    return "s", 1.0


def key_numbers(resolved: VisitAnalysis, high_level: str | None) -> dict:
    """Key numbers of the location: visits, handling units, interrupted visits, excursions, shifts, durations.

    Returns:
        dict: n_visits, n_handling_units, n_interrupted, n_excursions, n_internal_shifts, n_external_shifts,
        native_share (relations at h of all relations of the visits), median_duration and mean_duration (seconds).
    """
    visits = visits_at(resolved, high_level)
    if visits.is_empty():
        return dict(n_visits=0, n_handling_units=0, n_interrupted=0, n_excursions=0, n_internal_shifts=0,
                    n_external_shifts=0, native_share=None, median_duration=None, mean_duration=None)
    return dict(
        n_visits=visits.height,
        n_handling_units=visits[c.HU].n_unique(),
        n_interrupted=int(visits[v.INTERRUPTED].fill_null(False).sum()),
        n_excursions=int(visits["n_excursions"].fill_null(0).sum()),
        n_internal_shifts=int(visits["n_internal_shifts"].fill_null(0).sum()),
        n_external_shifts=int(visits["n_external_shifts"].fill_null(0).sum()),
        native_share=float(visits[v.N_AT_LOCATION].sum() / visits[v.N_RELATIONS].sum()),
        median_duration=visits["seconds"].median(),
        mean_duration=visits["seconds"].mean(),
    )


# region Data


def excursion_counts(visits: pl.DataFrame) -> pl.DataFrame:
    """Visits by number of absorbed excursions (0 to the largest, gaps filled with 0).

    Returns:
        pl.DataFrame: Columns n_excursions, visits.
    """
    counts = visits.group_by(pl.col("n_excursions").fill_null(0)).agg(pl.len().alias("visits"))
    top = int(counts["n_excursions"].max() or 0) if counts.height else 0
    return (
        pl.DataFrame({"n_excursions": list(range(top + 1))}, schema={"n_excursions": pl.Int64})
        .join(counts.with_columns(pl.col("n_excursions").cast(pl.Int64)), on="n_excursions", how="left")
        .with_columns(pl.col("visits").fill_null(0))
    )


def shift_counts(visits: pl.DataFrame) -> pl.DataFrame:
    """Visits by number of internal and of external shifts.

    Returns:
        pl.DataFrame: Columns kind ("internal", "external"), shifts, visits.
    """
    parts = [
        visits.group_by(pl.col(f"n_{kind}_shifts").fill_null(0).cast(pl.Int64).alias("shifts"))
        .agg(pl.len().cast(pl.Int64).alias("visits"))
        .with_columns(pl.lit(kind).alias("kind"))
        for kind in ("internal", "external")
    ]
    return pl.concat(parts).select("kind", "shifts", "visits").sort("kind", "shifts", descending=[True, False])


def visit_durations(visits: pl.DataFrame) -> pl.DataFrame:
    """The duration of every visit in seconds.

    Returns:
        pl.DataFrame: Columns hu, visit_id, seconds.
    """
    return visits.select(c.HU, v.VISIT_ID, "seconds")


def visits_per_hu(visits: pl.DataFrame, relations: pl.DataFrame) -> pl.DataFrame:
    """Handling units by their number of visits to the location, per object type.

    Args:
        visits: `visits_at`.
        relations: Relations with hu and object_type.

    Returns:
        pl.DataFrame: Columns object_type, n_visits, handling_units.
    """
    types = relations.select(c.HU, c.OBJECT_TYPE).unique(c.HU)
    return (
        visits.group_by(c.HU)
        .agg(pl.len().cast(pl.Int64).alias("n_visits"))
        .join(types, on=c.HU, how="left")
        .group_by(c.OBJECT_TYPE, "n_visits")
        .agg(pl.len().cast(pl.Int64).alias("handling_units"))
        .sort(c.OBJECT_TYPE, "n_visits")
    )


def entries_and_exits(resolved: VisitAnalysis, high_level: str | None, n: int = TOP) -> pl.DataFrame:
    """Where the handling units come from and go to: the location of the previous and of the next visit of V_map
    (excursions are inside the visits, so they do not count).

    Returns:
        pl.DataFrame: Columns direction ("from", "to"), location (⊥, or the start / end of the trace), visits; the
        `n` most frequent per direction.
    """
    ordered = resolved.visits.sort(c.HU, v.FIRST_POSITION).with_columns(
        pl.col(v.HIGH_LEVEL).fill_null(BOTTOM).shift(1).over(c.HU).alias("from"),
        pl.col(v.HIGH_LEVEL).fill_null(BOTTOM).shift(-1).over(c.HU).alias("to"),
    )
    mine = ordered.filter(at_location(v.HIGH_LEVEL, high_level)).with_columns(
        pl.col("from").fill_null(START), pl.col("to").fill_null(END)
    )
    parts = [
        mine.group_by(pl.col(direction).alias("location"))
        .agg(pl.len().cast(pl.Int64).alias("visits"))
        .sort(["visits", "location"], descending=[True, False])
        .head(n)
        .with_columns(pl.lit(direction).alias("direction"))
        for direction in ("from", "to")
    ]
    return pl.concat(parts).select("direction", "location", "visits")


def excursion_times(resolved: VisitAnalysis, relations: pl.DataFrame, high_level: str | None) -> pl.DataFrame:
    """Time on excursions per visit: per excursion Δ(ξ) = time of the return relation − time of its first relation,
    summed per visit (only visits with excursions).

    Args:
        resolved: The analysis of V_map.
        relations: Relations with hu, position and time (`MappingAnalysis.relations`).
        high_level: The location.

    Returns:
        pl.DataFrame: Columns visit_id, hu, n_excursions, seconds.
    """
    ids = visits_at(resolved, high_level)[v.VISIT_ID]
    times = relations.select(c.HU, v.POSITION, c.TIME)
    excursions = resolved.excursions.filter(pl.col(v.VISIT_ID).is_in(ids.to_list()))
    return (
        excursions.join(times.rename({v.POSITION: v.FIRST_POSITION, c.TIME: "start"}), on=[c.HU, v.FIRST_POSITION], how="left")
        .with_columns((pl.col(v.LAST_POSITION) + 1).alias("_return"))
        .join(times.rename({v.POSITION: "_return", c.TIME: "back"}), on=[c.HU, "_return"], how="left")
        .group_by(v.VISIT_ID, c.HU)
        .agg(
            pl.len().cast(pl.Int64).alias("n_excursions"),
            ((pl.col("back") - pl.col("start")).dt.total_microseconds() / 1e6).sum().alias("seconds"),
        )
        .sort(v.VISIT_ID)
    )


def excursion_targets(
    resolved: VisitAnalysis, high_level: str | None, vehicles: Collection[str] = (), n: int = TOP
) -> pl.DataFrame:
    """Where the excursions of the visits go: per target location the excursions reaching it, once with all targets
    and once without vehicles (an excursion only onto vehicles then has no target).

    Args:
        resolved: The analysis of V_map.
        high_level: The location.
        vehicles: The vehicles, as locations of the visits (high-level locations with ℓ = low and provided agg).
        n: Targets per variant.

    Returns:
        pl.DataFrame: Columns variant ("all", "without vehicles"), target, excursions.
    """
    ids = visits_at(resolved, high_level)[v.VISIT_ID].to_list()
    targets = (
        resolved.excursions.filter(pl.col(v.VISIT_ID).is_in(ids))
        .with_row_index("_excursion")
        .explode("excursion_locations")
        .select("_excursion", pl.col("excursion_locations").fill_null(BOTTOM).alias("target"))
        .unique()
    )
    vehicles = list(vehicles)
    parts = []
    for variant, rows in (("all", targets), ("without vehicles", targets.filter(~pl.col("target").is_in(vehicles)))):
        parts.append(
            rows.group_by("target")
            .agg(pl.len().cast(pl.Int64).alias("excursions"))
            .sort(["excursions", "target"], descending=[True, False])
            .head(n)
            .with_columns(pl.lit(variant).alias("variant"))
        )
    return pl.concat(parts).select("variant", "target", "excursions")


def occupancy(visits: pl.DataFrame) -> pl.DataFrame:
    """Handling units present at the location over time: +1 at every entry, −1 at every exit (exits first at equal
    times).

    Returns:
        pl.DataFrame: Columns time, present (after the change at that time).
    """
    changes = pl.concat(
        [
            visits.select(pl.col(v.ENTRY_TIME).alias(c.TIME), pl.lit(1).alias("change"), pl.lit(1).alias("_order")),
            visits.select(pl.col(v.EXIT_TIME).alias(c.TIME), pl.lit(-1).alias("change"), pl.lit(0).alias("_order")),
        ]
    ).drop_nulls(c.TIME)
    return (
        changes.sort(c.TIME, "_order")
        .with_columns(pl.col("change").cum_sum().alias("present"))
        .group_by(c.TIME, maintain_order=True)
        .agg(pl.col("present").last())
    )


def visit_activities(resolved: VisitAnalysis, high_level: str | None, n: int = TOP) -> pl.DataFrame:
    """The most frequent activities of the relations at the location within its visits (excursions left out).

    Returns:
        pl.DataFrame: Columns activity, relations, processing (relations of processing operations).
    """
    rows = resolved.visit_relations.filter(at_location(v.VISIT_HIGH_LEVEL, high_level) & pl.col(v.AT_LOCATION))
    return (
        rows.group_by(c.ACTIVITY)
        .agg(pl.len().cast(pl.Int64).alias("relations"), pl.col(v.IS_PROCESSING_EVENT).fill_null(False).sum().cast(pl.Int64).alias("processing"))
        .sort(["relations", c.ACTIVITY], descending=[True, False])
        .head(n)
    )


# endregion

# region Figures


def _layout(figure: go.Figure, x: str, y: str, height: int = 260) -> go.Figure:
    """Common layout of the profile charts."""
    figure.update_layout(
        height=height,
        margin=dict(l=50, r=10, t=10, b=40),
        xaxis_title=x,
        yaxis_title=y,
        bargap=0.15,
        legend=dict(orientation="h", y=-0.25),
    )
    return figure


def excursion_figure(counts: pl.DataFrame) -> go.Figure:
    """Bar chart of `excursion_counts`."""
    fig = go.Figure(go.Bar(x=counts["n_excursions"].to_list(), y=counts["visits"].to_list(), marker_color=PRIMARY))
    fig.update_xaxes(dtick=1)
    return _layout(fig, "excursions per visit", "visits")


def shift_figure(counts: pl.DataFrame) -> go.Figure:
    """Grouped bar chart of `shift_counts`."""
    fig = go.Figure()
    for kind, colour in (("internal", PRIMARY), ("external", ACCENT)):
        rows = counts.filter(pl.col("kind") == kind)
        fig.add_bar(x=rows["shifts"].to_list(), y=rows["visits"].to_list(), name=f"{kind} shifts", marker_color=colour)
    fig.update_layout(barmode="group")
    fig.update_xaxes(dtick=1)
    return _layout(fig, "shifts per visit", "visits")


def duration_figure(durations: pl.DataFrame, title: str = "visit duration") -> go.Figure:
    """Histogram of durations in seconds (`visit_durations`, `excursion_times`), in a readable unit."""
    unit, size = time_unit(durations["seconds"])
    fig = go.Figure(go.Histogram(x=(durations["seconds"] / size).to_list(), marker_color=PRIMARY, nbinsx=20))
    return _layout(fig, f"{title} ({unit})", "visits")


def visits_per_hu_figure(counts: pl.DataFrame) -> go.Figure:
    """Stacked bar chart of `visits_per_hu`, one colour per object type."""
    fig = go.Figure()
    types = counts.group_by(c.OBJECT_TYPE).agg(pl.col("handling_units").sum()).sort("handling_units", descending=True)
    for i, t in enumerate(types[c.OBJECT_TYPE].to_list()):
        rows = counts.filter(pl.col(c.OBJECT_TYPE) == t)
        fig.add_bar(x=rows["n_visits"].to_list(), y=rows["handling_units"].to_list(), name=str(t), marker_color=CATEGORICAL[i % len(CATEGORICAL)])
    fig.update_layout(barmode="stack")
    fig.update_xaxes(dtick=1)
    return _layout(fig, "visits to the location per handling unit", "handling units")


def entries_exits_figure(rows: pl.DataFrame) -> go.Figure:
    """Two horizontal bar charts of `entries_and_exits`: coming from (left) and going to (right)."""
    fig = make_subplots(rows=1, cols=2, subplot_titles=("coming from", "going to"), horizontal_spacing=0.25)
    for col, (direction, colour) in enumerate((("from", PRIMARY), ("to", ACCENT)), start=1):
        part = rows.filter(pl.col("direction") == direction).reverse()
        fig.add_bar(x=part["visits"].to_list(), y=part["location"].to_list(), orientation="h", marker_color=colour, showlegend=False, row=1, col=col)
    n = max(rows.group_by("direction").len()["len"].max() or 1, 1)
    return _layout(fig, "visits", "", height=max(220, 60 + 24 * n))


def targets_figure(rows: pl.DataFrame) -> go.Figure:
    """Grouped horizontal bar chart of `excursion_targets`."""
    fig = go.Figure()
    order = rows.filter(pl.col("variant") == "all")["target"].to_list()[::-1]
    for variant, colour in (("all", PRIMARY), ("without vehicles", ACCENT)):
        part = rows.filter(pl.col("variant") == variant)
        fig.add_bar(x=part["excursions"].to_list(), y=part["target"].to_list(), orientation="h", name=variant, marker_color=colour)
    fig.update_layout(barmode="group", yaxis=dict(categoryorder="array", categoryarray=order))
    return _layout(fig, "excursions", "", height=max(220, 80 + 30 * max(len(order), 1)))


def occupancy_figure(rows: pl.DataFrame) -> go.Figure:
    """Step chart of `occupancy`."""
    fig = go.Figure(go.Scatter(x=rows[c.TIME].to_list(), y=rows["present"].to_list(), mode="lines", line_shape="hv", line_color=PRIMARY, fill="tozeroy"))
    return _layout(fig, "time", "handling units present")


def activities_figure(rows: pl.DataFrame) -> go.Figure:
    """Horizontal bar chart of `visit_activities` (processing operations in the accent colour)."""
    part = rows.reverse()
    fig = go.Figure()
    fig.add_bar(x=(part["relations"] - part["processing"]).to_list(), y=part[c.ACTIVITY].to_list(), orientation="h", name="other events", marker_color=PRIMARY)
    fig.add_bar(x=part["processing"].to_list(), y=part[c.ACTIVITY].to_list(), orientation="h", name="processing operations", marker_color=ACCENT)
    fig.update_layout(barmode="stack")
    return _layout(fig, "relations at the location", "", height=max(220, 80 + 24 * max(rows.height, 1)))


# endregion


def location_profile(
    resolved: VisitAnalysis, relations: pl.DataFrame, high_level: str | None, vehicles: Collection[str] = ()
) -> tuple[dict, list[tuple[str, str, str, go.Figure]]]:
    """Key numbers and all charts of the profile of a location.

    Args:
        resolved: The analysis of V_map.
        relations: `MappingAnalysis.relations` (hu, object_type, position, time).
        high_level: The location (None = ⊥).
        vehicles: The vehicles as locations of the visits.

    Returns:
        tuple: `key_numbers` and a list of (id, title, description, figure), in the order of the module docstring.
    """
    visits = visits_at(resolved, high_level)
    excursions = excursion_times(resolved, relations, high_level)
    charts = [
        ("excursions", "Excursions per visit", "Visits by their number of absorbed excursions.", excursion_figure(excursion_counts(visits))),
        ("shifts", "Shifts per visit", "Visits by their number of internal shifts (between locations of the same high-level location) and external shifts (absorbed moves away and back).", shift_figure(shift_counts(visits))),
        ("durations", "Visit durations", "Distribution of the durations of the visits (entry to exit).", duration_figure(visit_durations(visits))),
        ("per_hu", "Visits per handling unit", "Handling units by their number of visits to the location, per object type.", visits_per_hu_figure(visits_per_hu(visits, relations))),
        ("entries_exits", "Entries and exits", "Where the handling units come from and go to: the previous and the next visit (excursions are part of the visit, so they do not count).", entries_exits_figure(entries_and_exits(resolved, high_level))),
        ("excursion_times", "Time on excursions", "Per visit with excursions: the time spent on them (from the first excursion event to the event moving the handling unit back).", duration_figure(excursions, "time on excursions")),
        ("targets", "Excursion targets", "Where the excursions go (an excursion counts once per location it reaches), with and without vehicles.", targets_figure(excursion_targets(resolved, high_level, vehicles))),
        ("occupancy", "Handling units present", "How many handling units are at the location over time (entry +1, exit −1).", occupancy_figure(occupancy(visits))),
        ("activities", "Activities during visits", "Most frequent activities of the relations at the location within its visits (excursions left out); processing operations in pink.", activities_figure(visit_activities(resolved, high_level))),
    ]
    return key_numbers(resolved, high_level), charts
