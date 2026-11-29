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
| Events per visit | `visit_groups` | distribution of the relations of a visit (its length) |
| Trace lengths | `trace_lengths` | the handling units visiting h by the length of their object trace and their number of visits |
| Most frequent variants | `top_variants` | the most frequent visit-location sequences of the handling units visiting h |

Several charts can be coloured by a second dimension (Nina, 2026-11-29), chosen in the chart's "colour by" menu
(`COLOUR_OPTIONS`, `visit_groups`): the object type, whether the visit has excursions, whether it is vehicle-only
(all its relations at h on vehicles) and whether it has a processing operation at h. All charts use every visit of
V_map to h: they do not depend on the variants or the activities selected on the page.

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


#: The second dimensions of the "colour by" menus: label -> column of `visit_groups` (None = one colour).
COLOUR_OPTIONS: dict[str, str | None] = {
    "nothing": None,
    "object type": c.OBJECT_TYPE,
    "excursions": "excursions",
    "vehicle-only": "vehicle_only",
    "processing": "processing",
}


def visit_groups(visits: pl.DataFrame, relations: pl.DataFrame) -> pl.DataFrame:
    """The visits with the values of the "colour by" dimensions (`COLOUR_OPTIONS`) as labels.

    Args:
        visits: `visits_at`.
        relations: Relations with hu and object_type.

    Returns:
        pl.DataFrame: `visits` with columns object_type, excursions ("with excursions" / "without excursions"),
        vehicle_only ("vehicle-only" / "not vehicle-only"), processing ("with processing" / "without processing").
    """
    types = relations.select(c.HU, c.OBJECT_TYPE).unique(c.HU)
    label = lambda condition, yes, no: pl.when(condition).then(pl.lit(yes)).otherwise(pl.lit(no))
    return visits.join(types, on=c.HU, how="left").with_columns(
        pl.col(c.OBJECT_TYPE).fill_null("?"),
        label(pl.col("n_excursions").fill_null(0) > 0, "with excursions", "without excursions").alias("excursions"),
        label(
            (pl.col("n_vehicle_relations") == pl.col(v.N_AT_LOCATION)) & pl.col(v.HIGH_LEVEL).is_not_null(),
            "vehicle-only",
            "not vehicle-only",
        ).alias("vehicle_only"),
        label(pl.col("n_processing_at_location") > 0, "with processing", "without processing").alias("processing"),
    )


def trace_lengths(resolved: VisitAnalysis, relations: pl.DataFrame, high_level: str | None) -> pl.DataFrame:
    """The handling units visiting the location: the length of their object trace (relations) and their number of
    visits of V_map (anywhere) and to the location.

    Returns:
        pl.DataFrame: Columns hu, object_type, n_relations, n_visits, n_visits_here.
    """
    here = visits_at(resolved, high_level).group_by(c.HU).agg(pl.len().cast(pl.Int64).alias("n_visits_here"))
    lengths = relations.group_by(c.HU).agg(pl.col(c.OBJECT_TYPE).first(), pl.len().cast(pl.Int64).alias("n_relations"))
    visits = resolved.visits.group_by(c.HU).agg(pl.len().cast(pl.Int64).alias("n_visits"))
    return (
        here.join(lengths, on=c.HU, how="left")
        .join(visits, on=c.HU, how="left")
        .select(c.HU, pl.col(c.OBJECT_TYPE).fill_null("?"), "n_relations", "n_visits", "n_visits_here")
        .sort(c.HU)
    )


def top_variants(resolved: VisitAnalysis, relations: pl.DataFrame, high_level: str | None, n: int = TOP) -> pl.DataFrame:
    """The most frequent variants (visit-location sequences of V_map, ⊥ for unlocated visits) of the handling units
    visiting the location, independent of the variants selected on the page.

    Example (running example, defaults, h = A): c1 ⟨A, T⟩, c2 ⟨A, B⟩ and s1 ⟨A⟩ give three variants, once each.

    Returns:
        pl.DataFrame: Columns variant (locations joined by " → "), object_type, handling_units, share (of the
        handling units visiting h); the `n` most frequent variants (over all types), by type.
    """
    visiting = visits_at(resolved, high_level).select(c.HU).unique()
    types = relations.select(c.HU, c.OBJECT_TYPE).unique(c.HU)
    sequences = (
        resolved.visits.join(visiting, on=c.HU, how="semi")
        .sort(c.HU, v.FIRST_POSITION)
        .group_by(c.HU, maintain_order=True)
        .agg(pl.col(v.HIGH_LEVEL).fill_null(BOTTOM).str.join(" → ").alias("variant"))
        .join(types, on=c.HU, how="left")
        .with_columns(pl.col(c.OBJECT_TYPE).fill_null("?"))
    )
    total = max(sequences.height, 1)
    top = (
        sequences.group_by("variant")
        .agg(pl.len().alias("_n"))
        .sort(["_n", "variant"], descending=[True, False])
        .head(n)
        .with_row_index("_rank")
    )
    return (
        sequences.join(top, on="variant")
        .group_by("_rank", "variant", c.OBJECT_TYPE)
        .agg(pl.len().cast(pl.Int64).alias("handling_units"))
        .with_columns((pl.col("handling_units") / total).alias("share"))
        .sort("_rank", c.OBJECT_TYPE)
        .drop("_rank")
    )


# endregion

# region Figures


def _ranked_values(frame: pl.DataFrame, column: str) -> list[str]:
    """The values of a column, most frequent first (each chart ranks its own colours; Nina, 2026-11-13)."""
    counts = frame.group_by(column).len().sort(["len", column], descending=[True, False])
    return [str(x) for x in counts[column].to_list()]


def colour_menu(buttons: list[dict]) -> dict:
    """The "colour by" dropdown of a chart, at its top left (the top right holds Plotly's download buttons)."""
    return dict(buttons=buttons, x=0, xanchor="left", y=1.02, yanchor="bottom", showactive=True, pad=dict(l=0, t=0), font=dict(size=11))


def coloured_figure(
    frame: pl.DataFrame,
    x: str,
    kind: str = "histogram",
    options: dict[str, str | None] = COLOUR_OPTIONS,
    scale: float = 1.0,
) -> go.Figure:
    """A histogram (or a bar chart of counts per integer value, `kind="bar"`) of a column, with a "colour by" menu:
    per option one stacked trace per value of its column, only those of the first option visible.

    Example: the visit durations coloured by "object type" get one stacked histogram per type (coil, sheet).

    Args:
        frame: One row per item (e.g. `visit_groups`), with `x` and the columns of the options.
        x: The column on the x axis.
        kind: "histogram" (binned, shared bins) or "bar" (counts per value, for small integers).
        options: Menu label -> column (None = one colour); options whose column is missing are left out.
        scale: Divisor of the x values (e.g. 3600 for hours).

    Returns:
        go.Figure: The stacked chart with the menu (no menu if there is only one option).
    """
    options = {label: col for label, col in options.items() if col is None or col in frame.columns}
    fig = go.Figure()
    groups: list[int] = []
    for label, col in options.items():
        values = [None] if col is None else _ranked_values(frame, col)
        for i, value in enumerate(values):
            rows = frame if col is None else frame.filter(pl.col(col).cast(pl.String) == value)
            colour = PRIMARY if col is None else CATEGORICAL[i % len(CATEGORICAL)]
            name = "all" if col is None else value
            visible = label == next(iter(options))
            if kind == "bar":
                counts = rows.group_by(x).len().sort(x)
                fig.add_bar(x=counts[x].to_list(), y=counts["len"].to_list(), name=name, marker_color=colour, visible=visible, showlegend=col is not None)
            else:
                fig.add_histogram(x=(rows[x] / scale).to_list(), name=name, marker_color=colour, visible=visible, bingroup=1, nbinsx=20, showlegend=col is not None)
        groups.append(len(values))
    fig.update_layout(barmode="stack")
    if len(options) > 1:
        buttons, start = [], 0
        total = sum(groups)
        for (label, _), size in zip(options.items(), groups):
            visible = [start <= i < start + size for i in range(total)]
            buttons.append(dict(label=f"colour by: {label}", method="restyle", args=[{"visible": visible}]))
            start += size
        fig.update_layout(updatemenus=[colour_menu(buttons)])
    return fig


def _layout(figure: go.Figure, x: str, y: str, height: int = 260) -> go.Figure:
    """Common layout of the profile charts (a chart with a legend gets room for it below the x axis title)."""
    legend = any(getattr(t, "showlegend", None) is not False for t in figure.data) and len(figure.data) > 1
    if legend:
        height += 40
    figure.update_layout(
        height=height,
        margin=dict(l=50, r=10, t=40 if figure.layout.updatemenus else 10, b=90 if legend else 40),
        xaxis_title=x,
        yaxis_title=y,
        bargap=0.15,
        # The legend below the x axis title, never on it.
        legend=dict(orientation="h", x=0, y=-0.18, yanchor="top"),
    )
    return figure


def excursion_figure(groups: pl.DataFrame) -> go.Figure:
    """Stacked bar chart of the visits by number of excursions (`visit_groups`), with a "colour by" menu (the
    "excursions" option is left out, it would only repeat the x axis)."""
    options = {k: col for k, col in COLOUR_OPTIONS.items() if col != "excursions"}
    frame = groups.with_columns(pl.col("n_excursions").fill_null(0).cast(pl.Int64))
    fig = coloured_figure(frame, "n_excursions", "bar", options)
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


def duration_figure(
    durations: pl.DataFrame, title: str = "visit duration", options: dict[str, str | None] = COLOUR_OPTIONS
) -> go.Figure:
    """Histogram of durations in seconds (`visit_groups`, `excursion_times`), in a readable unit, with a "colour by"
    menu of the options whose columns are present."""
    unit, size = time_unit(durations["seconds"])
    fig = coloured_figure(durations, "seconds", "histogram", options, scale=size)
    return _layout(fig, f"{title} ({unit})", "visits")


def events_figure(groups: pl.DataFrame) -> go.Figure:
    """Histogram of the relations per visit (`visit_groups`), with a "colour by" menu."""
    fig = coloured_figure(groups, v.N_RELATIONS, "histogram")
    return _layout(fig, "events (relations) per visit", "visits")


def trace_lengths_figure(lengths: pl.DataFrame) -> go.Figure:
    """Histogram of the object-trace lengths of the visiting handling units (`trace_lengths`) by object type, with the
    medians of the relations and of the visits per handling unit in the axis title."""
    fig = coloured_figure(lengths, "n_relations", "histogram", {"object type": c.OBJECT_TYPE, "nothing": None})
    title = "relations in the object trace"
    if lengths.height:
        title += (
            f" (median {lengths['n_relations'].median():g}; per handling unit {lengths['n_visits'].median():g} visits,"
            f" {lengths['n_visits_here'].median():g} here)"
        )
    return _layout(fig, title, "handling units")


def variants_figure(rows: pl.DataFrame, max_label: int = 60) -> go.Figure:
    """Horizontal stacked bars of `top_variants` (one colour per object type), most frequent at the top; long
    variants are shortened in the axis label and shown in full on mouse-over."""
    order = rows.group_by("variant", maintain_order=True).agg(pl.col("handling_units").sum())["variant"].to_list()
    short = {x: x if len(x) <= max_label else x[: max_label // 2 - 1] + " … " + x[-(max_label // 2 - 2):] for x in order}
    fig = go.Figure()
    for i, t in enumerate(_ranked_values(rows, c.OBJECT_TYPE)):
        part = rows.filter(pl.col(c.OBJECT_TYPE) == t)
        fig.add_bar(
            x=part["handling_units"].to_list(),
            y=[short[x] for x in part["variant"].to_list()],
            customdata=list(zip(part["variant"].to_list(), part["share"].to_list())),
            hovertemplate="%{customdata[0]}<br>%{x} handling units (%{customdata[1]:.0%})<extra>" + str(t) + "</extra>",
            orientation="h",
            name=str(t),
            marker_color=CATEGORICAL[i % len(CATEGORICAL)],
        )
    fig.update_layout(barmode="stack", yaxis=dict(categoryorder="array", categoryarray=[short[x] for x in order][::-1]))
    return _layout(fig, "handling units", "", height=max(220, 80 + 26 * max(len(order), 1)))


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
    fig.update_yaxes(automargin=True)
    fig = _layout(fig, "visits", "", height=max(240, 80 + 24 * n))
    fig.update_layout(margin=dict(t=30))
    return fig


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
    groups = visit_groups(visits, relations)
    by_visit = groups.select(v.VISIT_ID, c.OBJECT_TYPE, "vehicle_only", "processing")
    excursions = excursion_times(resolved, relations, high_level).join(by_visit, on=v.VISIT_ID, how="left")
    excursion_options = {k: col for k, col in COLOUR_OPTIONS.items() if col != "excursions"}
    charts = [
        ("excursions", "Excursions per visit", "Visits by their number of absorbed excursions.", excursion_figure(groups)),
        ("shifts", "Shifts per visit", "Visits by their number of internal shifts (between locations of the same high-level location) and external shifts (absorbed moves away and back).", shift_figure(shift_counts(visits))),
        ("durations", "Visit durations", "Distribution of the durations of the visits (entry to exit).", duration_figure(groups)),
        ("per_hu", "Visits per handling unit", "Handling units by their number of visits to the location, per object type.", visits_per_hu_figure(visits_per_hu(visits, relations))),
        ("entries_exits", "Entries and exits", "Where the handling units come from and go to: the previous and the next visit (excursions are part of the visit, so they do not count).", entries_exits_figure(entries_and_exits(resolved, high_level))),
        ("excursion_times", "Time on excursions", "Per visit with excursions: the time spent on them (from the first excursion event to the event moving the handling unit back).", duration_figure(excursions, "time on excursions", excursion_options)),
        ("targets", "Excursion targets", "Where the excursions go (an excursion counts once per location it reaches), with and without vehicles.", targets_figure(excursion_targets(resolved, high_level, vehicles))),
        ("occupancy", "Handling units present", "How many handling units are at the location over time (entry +1, exit −1).", occupancy_figure(occupancy(visits))),
        ("activities", "Activities during visits", "Most frequent activities of the relations at the location within its visits (excursions left out); processing operations in pink.", activities_figure(visit_activities(resolved, high_level))),
        ("events", "Events per visit", "Distribution of the number of relations of a visit (from entry to exit, excursions included).", events_figure(groups)),
        ("trace_lengths", "Trace lengths", "The handling units visiting the location by the length of their whole object trace (relations); the medians of the relations and of the visits per handling unit in the axis title.", trace_lengths_figure(trace_lengths(resolved, relations, high_level))),
        ("variants", "Most frequent variants", "The most frequent visit-location sequences of the handling units visiting the location (all their visits of V_map, ⊥ for unlocated visits), independent of the variants selected on the page.", variants_figure(top_variants(resolved, relations, high_level))),
    ]
    return key_numbers(resolved, high_level), charts
