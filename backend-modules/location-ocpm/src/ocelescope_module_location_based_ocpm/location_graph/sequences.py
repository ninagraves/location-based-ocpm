"""Location graph, steps 1 and 2 (`claude_notes/location-graph.md`, sketch `overview/concepts/General/Location Graph.md`).

1. `visit_location_sequences`: every handling unit's trace rewritten as the sequence of the high-level locations of
   its visits in V_map, one entry per visit however many relations it has.
2. The treatment of unlocated relations (`Unlocated`): drop every handling unit with an unlocated relation (default),
   project the sequences on the located visits, or keep the unlocated visits as ⊥.

`location_graph_frames` turns the sequences into a `dfg.graph.LogFrames` with one synthetic event per visit (activity
= the visit's location), so that steps 3 to 5 (variants, projection on selected locations, arc threshold) are those of
the directly-follows graph page (`dfg.graph.directly_follows_graph`).

Example (running example, defaults: ℓ = loc, provided agg, κ_max = 2, S5 with λ = 0.75): V_map(c1) = ⟨(A, e3–e11),
(T, e13–e14)⟩ gives vls(c1) = ⟨A, T⟩; c5 has one unlocated visit (⊥, e16–e17), so with "drop" it is left out, with
"project" its sequence is empty (so it is left out as well) and with "bottom" it is ⟨⊥⟩.
"""

from dataclasses import dataclass
from typing import Literal

import polars as pl

from ..derivation import columns as c
from ..dfg import columns as d
from ..dfg.graph import LogFrames
from ..dfg.location_nodes import PROCESSING, TRANSFORMATION, VEHICLE_ONLY, default_counts, kind_badges, node_stats
from ..visits import columns as v

#: Treatment of unlocated relations (step 2).
Unlocated = Literal["drop", "project", "bottom"]
#: Default treatment (Nina, 2026-11-29).
DEFAULT_UNLOCATED: Unlocated = "drop"
#: Node name of an unlocated visit.
BOTTOM = "⊥"
#: Column of the node name of a visit in the sequences.
NODE = "node"
#: Column of the 1-based position of a visit in its handling unit's sequence.
STEP = "step"


@dataclass(frozen=True)
class LocationSequences:
    """The visit-location sequences after step 2.

    Attributes:
        steps: One row per kept visit: hu, object_type, step, node, visit_id, high_level (null = ⊥), entry_time,
            exit_time; sorted by hu and step.
        dropped: Handling units left out (with "drop": those with an unlocated relation; with "project": also those
            with only unlocated visits).
    """

    steps: pl.DataFrame
    dropped: list[str]


def hu_object_types(relations: pl.DataFrame) -> pl.DataFrame:
    """The object type of every handling unit with relations.

    Args:
        relations: Relations with columns hu and object_type.

    Returns:
        pl.DataFrame: Columns hu, object_type.
    """
    return relations.select(c.HU, c.OBJECT_TYPE).unique(c.HU, keep="first").sort(c.HU)


def visit_location_sequences(
    visits: pl.DataFrame, relations: pl.DataFrame, unlocated: Unlocated = DEFAULT_UNLOCATED
) -> LocationSequences:
    """Steps 1 and 2: the visit-location sequence vls(hu) = ⟨hl(ν_1), ..., hl(ν_r)⟩ of every handling unit.

    Consecutive visits of V_map are at different locations (`claude_notes/visit-mapping-guarantees.md`, point 3), so
    a sequence never repeats a location twice in a row before the projection.

    Args:
        visits: V_map (`VisitAnalysis.visits` of the mapping set): hu, visit_id, high_level, first_position,
            entry_time, exit_time.
        relations: The relations of the visits (`MappingAnalysis.relations`): hu, object_type and high_level (the
            relation's own high-level location; null = unlocated).
        unlocated: "drop" every handling unit with an unlocated relation, "project" the sequences on the located
            visits, or keep the unlocated visits as ⊥ ("bottom").

    Returns:
        LocationSequences: The sequences and the handling units left out.
    """
    steps = visits.select(c.HU, v.VISIT_ID, v.HIGH_LEVEL, v.FIRST_POSITION, v.ENTRY_TIME, v.EXIT_TIME).sort(c.HU, v.FIRST_POSITION)
    all_units = set(steps[c.HU].unique().to_list())
    if unlocated == "drop":
        bad = relations.filter(pl.col(v.HIGH_LEVEL).is_null())[c.HU].unique().to_list()
        steps = steps.filter(~pl.col(c.HU).is_in(bad))
    elif unlocated == "project":
        steps = steps.filter(pl.col(v.HIGH_LEVEL).is_not_null())
    steps = (
        steps.with_columns(
            pl.int_range(1, pl.len() + 1).over(c.HU).alias(STEP),
            pl.col(v.HIGH_LEVEL).fill_null(BOTTOM).alias(NODE),
        )
        .join(hu_object_types(relations), on=c.HU, how="left")
        .select(c.HU, c.OBJECT_TYPE, STEP, NODE, v.VISIT_ID, v.HIGH_LEVEL, v.ENTRY_TIME, v.EXIT_TIME)
        .sort(c.HU, STEP)
    )
    dropped = sorted(all_units - set(steps[c.HU].unique().to_list()))
    return LocationSequences(steps, dropped)


def sequence_event_id(hu: pl.Expr, step: pl.Expr) -> pl.Expr:
    """The synthetic event id of a visit in the location graph: hu@000001 (sorts in step order)."""
    return pl.concat_str([hu, pl.lit("@"), step.cast(pl.String).str.zfill(6)])


def visit_occurrences(sequences: LocationSequences, visits: pl.DataFrame, visit_relations: pl.DataFrame) -> pl.DataFrame:
    """The visits of the sequences as an occurrence table (`dfg.location_nodes.OCCURRENCE_COLUMNS`).

    A visit is vehicle-only if all its relations at its location are on vehicles, processing if one of them is a
    processing operation, transforming if one of them is a transformation event.

    Args:
        sequences: `visit_location_sequences`.
        visits: V_map with its properties (`VisitAnalysis.visits`).
        visit_relations: The relations of the visits (`VisitAnalysis.visit_relations`: visit_id, at_location,
            is_transformation).

    Returns:
        pl.DataFrame: One row per visit of the sequences.
    """
    transforming = (
        visit_relations.filter(pl.col("at_location").fill_null(False))
        .group_by(v.VISIT_ID)
        .agg(pl.col(c.IS_TRANSFORMATION).fill_null(False).any().alias(TRANSFORMATION))
    )
    props = visits.select(
        v.VISIT_ID,
        ((pl.col("n_vehicle_relations") == pl.col("n_at_location")) & pl.col(v.HIGH_LEVEL).is_not_null()).alias(VEHICLE_ONLY),
        (pl.col("n_processing_at_location") > 0).alias(PROCESSING),
        pl.col("duration").dt.total_seconds(fractional=True).alias("duration"),
        pl.col("n_relations").alias("n_events"),
        pl.col("n_internal_shifts").cast(pl.Float64),
        pl.col("n_external_shifts").cast(pl.Float64),
    )
    return (
        sequences.steps.join(props, on=v.VISIT_ID, how="left")
        .join(transforming, on=v.VISIT_ID, how="left")
        .select(
            sequence_event_id(pl.col(c.HU), pl.col(STEP)).alias(c.EVENT),
            c.OBJECT_TYPE,
            pl.col(NODE).alias(c.ACTIVITY),
            pl.col(VEHICLE_ONLY).fill_null(False),
            pl.col(PROCESSING).fill_null(False),
            pl.col(TRANSFORMATION).fill_null(False),
            "duration",
            "n_events",
            "n_internal_shifts",
            "n_external_shifts",
        )
    )


def location_graph_frames(sequences: LocationSequences, occurrences: pl.DataFrame | None = None) -> LogFrames:
    """The frames of the location graph: one synthetic event per visit, its activity the visit's location.

    Args:
        sequences: `visit_location_sequences`.
        occurrences: `visit_occurrences` (kinds and statistics of the nodes); None = none.

    Returns:
        LogFrames: Frames for `dfg.graph.directly_follows_graph` (no event categories, no processing operations).
    """
    steps = sequences.steps
    event = sequence_event_id(pl.col(c.HU), pl.col(STEP)).alias(c.EVENT)
    events = steps.select(
        event,
        pl.col(v.ENTRY_TIME).alias(c.TIME),
        pl.col(NODE).alias(c.ACTIVITY),
        pl.lit(False).alias(c.IS_MOVEMENT),
        pl.lit(False).alias(c.IS_TRANSFORMATION),
        pl.lit(False).alias(c.IS_PROCESSING),
    )
    objects = steps.select(pl.col(c.HU).alias(d.OBJECT), c.OBJECT_TYPE).unique(d.OBJECT).sort(d.OBJECT)
    return LogFrames(
        e2o=steps.select(event, pl.col(c.HU).alias(d.OBJECT), c.OBJECT_TYPE),
        events=events,
        objects=objects,
        handling_units=objects[d.OBJECT].alias(c.HU),
        processing=pl.Series(c.EVENT, [], dtype=pl.String),
        categories=None,
        category_badges=kind_badges(occurrences) if occurrences is not None else None,
        default_counts=default_counts(occurrences) if occurrences is not None else None,
        node_stats=node_stats(occurrences) if occurrences is not None else None,
    )
