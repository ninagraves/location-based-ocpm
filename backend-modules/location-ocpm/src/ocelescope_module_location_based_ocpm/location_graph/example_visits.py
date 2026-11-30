"""Example visits of a location (Nina, 2026-11-30): the most frequent visit variants, each shown by one of its visits.

A visit variant is the sequence of activities of a visit's relations, excursions included, in trace order (AS4); on the
Visits page, where all locations are shown together, the location is part of the variant. The page shows the
`DEFAULT_VARIANTS` most frequent variants, each by its earliest visit (first entry time, then handling unit), in one of
two views:
- "locations" (`variant_locations_figure`): the visit's relations coloured by their location ℓ with the high-level
  ribbon (`visits.trace_figure`), no visit bars (the row is the visit);
- "activities" (`variant_object_traces`): the visit's events as chevrons with their activity and the other objects
  involved (`instances.traces.object_traces`), projected on the event categories.

Example (extended running example e1-e41, κ_max = 2, S1): the 8 visits to A are 8 different variants, each occurring
once, e.g. ⟨cast slab, inspect slab, roll⟩ (s1 · v1, e1-e3) and ⟨roll⟩ (c6 · v1, e26); over all locations the most
frequent variant is (B, ⟨crane move⟩) with 2 visits (c7 · v2 at e34, c8 · v2 at e41), shown by c7 · v2, the earlier one.
"""

from collections.abc import Collection
from dataclasses import dataclass

import plotly.graph_objects as go
import polars as pl

from ..derivation import columns as c
from ..instances.traces import ObjectTraces, object_traces
from ..instances.object_graph import ObjectFrames
from ..visit_jobs import VisitResults
from ..visits import columns as v
from ..visits.trace_figure import Axis, relations_for_figure, trace_figure
from .visit_dfg import VISIT_OBJECT, at_location, visit_numbers

#: Variants shown by default (Nina, 2026-11-30: "only show the most frequent 5") and at most.
DEFAULT_VARIANTS = 5
MAX_VARIANTS = 20


@dataclass(frozen=True)
class VisitVariants:
    """The visit variants of a location (or of all locations).

    Attributes:
        variants: One row per variant, most frequent first: rank (1-based), high_level, activities (list), count, share
            (of the visits), visit_id, hu, object_type and visit_object ("c1 · v2") of its earliest visit.
        n_visits: Visits considered.
    """

    variants: pl.DataFrame
    n_visits: int


def visit_variants(results: VisitResults, high_level: str | None, all_locations: bool = False) -> VisitVariants:
    """The variants of the visits of V_map to a location, most frequent first.

    Args:
        results: The visits.
        high_level: The location (None = ⊥); ignored if `all_locations`.
        all_locations: All visits; the location is part of the variant.

    Returns:
        VisitVariants: The variants and the number of visits.
    """
    visits = results.resolved.visits
    if not all_locations:
        visits = visits.filter(at_location(v.HIGH_LEVEL, high_level))
    numbers = visit_numbers(results.resolved.visits.filter(pl.col(c.HU).is_in(visits[c.HU].unique().implode())))
    sequences = (
        results.resolved.visit_relations.select(v.VISIT_ID, v.POSITION, c.ACTIVITY)
        .join(visits.select(v.VISIT_ID), on=v.VISIT_ID, how="semi")
        .sort(v.VISIT_ID, v.POSITION)
        .group_by(v.VISIT_ID, maintain_order=True)
        .agg(pl.col(c.ACTIVITY).alias("activities"))
    )
    types = results.mapping.relations.select(c.HU, c.OBJECT_TYPE).unique(c.HU)
    rows = (
        visits.select(v.VISIT_ID, c.HU, v.HIGH_LEVEL, v.ENTRY_TIME)
        .join(sequences, on=v.VISIT_ID)
        .join(numbers.select(v.VISIT_ID, VISIT_OBJECT), on=v.VISIT_ID)
        .join(types, on=c.HU, how="left")
        .with_columns(pl.col("activities").list.join("␟").alias("_key"))
    )
    key = [v.HIGH_LEVEL, "_key"]
    variants = (
        rows.sort(v.ENTRY_TIME, c.HU, nulls_last=True)
        .group_by(key, maintain_order=True)
        .agg(
            pl.len().alias("count"),
            pl.col("activities").first(),
            pl.col(v.VISIT_ID).first(),
            pl.col(c.HU).first(),
            pl.col(c.OBJECT_TYPE).first(),
            pl.col(VISIT_OBJECT).first(),
        )
        .sort(["count", v.HIGH_LEVEL, "_key"], descending=[True, False, False], nulls_last=True)
        .with_columns(
            pl.int_range(1, pl.len() + 1).alias("rank"),
            (pl.col("count") / max(rows.height, 1)).alias("share"),
        )
        .select("rank", v.HIGH_LEVEL, "activities", "count", "share", v.VISIT_ID, c.HU, c.OBJECT_TYPE, VISIT_OBJECT)
    )
    return VisitVariants(variants=variants, n_visits=rows.height)


def variant_label(row: dict) -> str:
    """Row name of a variant: rank, frequency and share, e.g. "#1 · 312 visits (23 %)"."""
    n = row["count"]
    return f"#{row['rank']} · {n:,} visit{'s' if n != 1 else ''} ({row['share'] * 100:.0f} %)"


def _variant_relations(results: VisitResults, variants: pl.DataFrame) -> pl.DataFrame:
    """The relations of the shown visits, with hu replaced by the variant's row name (column `_label`)."""
    labels = variants.select(v.VISIT_ID, pl.Series("_label", [variant_label(r) for r in variants.iter_rows(named=True)]))
    members = results.resolved.visit_relations.join(labels, on=v.VISIT_ID).select(c.HU, c.EVENT, "_label", v.VISIT_ID)
    return results.mapping.relations.drop(v.VISIT_ID).join(members, on=[c.HU, c.EVENT])


def variant_locations_figure(results: VisitResults, variants: pl.DataFrame, axis: Axis = "trace position") -> go.Figure:
    """The shown visits as location traces: one row per variant ("#1 · 312 visits (23 %)", below it the visit "c1 · v2"),
    relations coloured by their location ℓ, the high-level ribbon below; no visit bars.

    Args:
        results: The visits.
        variants: The shown variants (`VisitVariants.variants`, rows in display order).
        axis: The x axis.

    Returns:
        go.Figure: The figure.
    """
    inputs = results.inputs
    relations = _variant_relations(results, variants)
    shown = relations.join(variants.select(v.VISIT_ID, VISIT_OBJECT), on=v.VISIT_ID).with_columns(
        pl.col("_label").alias(c.HU), pl.col(VISIT_OBJECT).alias(c.OBJECT_TYPE)
    ).drop("_label", VISIT_OBJECT)
    order = [variant_label(r) for r in variants.iter_rows(named=True)]
    rel = relations_for_figure(
        shown, inputs.location, order, inputs.agg, inputs.vehicles, inputs.storage_units, axis, list(inputs.processing)
    )
    return trace_figure(rel, None, filled_groups=(), dashed_groups=())


def variant_object_traces(
    results: VisitResults,
    variants: pl.DataFrame,
    frames: ObjectFrames,
    categories: pl.DataFrame,
    excluded: Collection[str] = (),
) -> ObjectTraces:
    """The shown visits as object traces: one row per variant with the visit's events as chevrons (activity, other
    objects involved), projected on the event categories (`instances.traces.object_traces`).

    The handling unit itself is not listed among the other objects of its events; other handling units are.

    Args:
        results: The visits.
        variants: The shown variants (`VisitVariants.variants`, rows in display order).
        frames: Tables of the log (`object_graph.object_frames`).
        categories: `dfg.categories.event_categories` of all events.
        excluded: Deselected category keys.

    Returns:
        ObjectTraces: Rows named like the variants (`variant_label`).
    """
    inputs = results.inputs
    relations = _variant_relations(results, variants)
    own = relations.select(pl.col("_label"), pl.col(c.HU).alias("_own")).unique("_label")
    renamed = relations.drop(c.HU).rename({"_label": c.HU})
    labels = [variant_label(r) for r in variants.iter_rows(named=True)]
    units = variants.select(pl.Series(c.HU, labels), c.OBJECT_TYPE)
    traces = object_traces(
        renamed, frames, categories, labels, units, inputs.location, v.HIGH_LEVEL, list(inputs.processing), excluded,
        max_traces=MAX_VARIANTS,
    )
    real_units = set(results.mapping.relations[c.HU].unique().to_list())
    events = traces.events.join(own.rename({"_label": c.HU}), on=c.HU, how="left").with_columns(
        pl.col("objects").list.eval(
            pl.element().struct.with_fields(pl.element().struct.field("object").is_in(list(real_units)).alias("is_hu"))
        )
    )
    # drop the row's own handling unit from the other objects of its events
    exploded = events.with_row_index("_row").explode("objects")
    kept = exploded.filter(pl.col("objects").is_null() | (pl.col("objects").struct.field("object") != pl.col("_own")))
    regrouped = kept.group_by("_row", maintain_order=True).agg(pl.col("objects").drop_nulls())
    events = (
        events.with_row_index("_row")
        .drop("objects")
        .join(regrouped, on="_row", how="left")
        .with_columns(pl.col("objects").fill_null(pl.lit([], dtype=traces.events.schema["objects"])))
        .sort("_row")
        .drop("_row", "_own")
        .select(traces.events.columns)
    )
    return ObjectTraces(events=events, totals=traces.totals, categories=traces.categories, notes=traces.notes)
