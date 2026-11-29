"""Location graph: the second DFG, of the visits to a selected location (`claude_notes/location-graph.md`, section 3).

Every visit ν ∈ V_map at the selected high-level location h is one object (id "hu · v2": the handling unit and the
visit's number in its sequence; object type: the handling unit's), and its trace is the sequence of its relations
R(ν). With "include excursions" off (default), the relations of the excursions and the relation right after each
excursion (the event moving the handling unit back into h) are removed first.

Example (running example, defaults): the visit of c1 to A is ⟨e3, e4, e5, e7, e8, e9, e11⟩ with the excursion ⟨e7, e8⟩
(to B, then onto the truck T); without excursions its trace is ⟨e3, e4, e5, e11⟩ (e9 "unload truck" moved it back).

`visit_dfg_frames` builds a `dfg.graph.LogFrames` of these traces with the log's own events, so the event categories,
activity selection, variants and arc settings of the DFG page apply unchanged.
"""

import polars as pl

from ..derivation import columns as c
from ..derivation.pipeline import Derivation
from ..dfg import columns as d
from ..dfg.categories import event_categories
from ..dfg.graph import LogFrames
from ..visits import columns as v
from ..visits.pipeline import VisitAnalysis

#: Column of the visit's object id in the second DFG.
VISIT_OBJECT = "visit_object"


def at_location(column: str, high_level: str | None) -> pl.Expr:
    """True for rows whose `column` is the location `high_level` (None = ⊥)."""
    return pl.col(column).is_null() if high_level is None else pl.col(column) == high_level


def visit_numbers(visits: pl.DataFrame) -> pl.DataFrame:
    """The number of every visit in its handling unit's sequence (1-based, trace order) and its object id.

    Args:
        visits: Visits with hu, visit_id and first_position.

    Returns:
        pl.DataFrame: Columns visit_id, visit_no, visit_object ("c1 · v2").
    """
    return visits.sort(c.HU, v.FIRST_POSITION).select(
        v.VISIT_ID,
        (pl.int_range(1, pl.len() + 1).over(c.HU)).alias("visit_no"),
        pl.concat_str([pl.col(c.HU), pl.lit(" · v"), (pl.int_range(1, pl.len() + 1).over(c.HU)).cast(pl.String)]).alias(VISIT_OBJECT),
    )


def visit_relations_at(resolved: VisitAnalysis, high_level: str | None, include_excursions: bool = False) -> pl.DataFrame:
    """The relations of the visits of V_map to one location, without the excursions unless asked for.

    Args:
        resolved: The analysis of V_map.
        high_level: The selected location (None = ⊥).
        include_excursions: Keep the excursions and the events moving back into the location.

    Returns:
        pl.DataFrame: The rows of `VisitAnalysis.visit_relations` of these visits (sorted by visit and position),
        with visit_object.
    """
    rows = resolved.visit_relations.filter(at_location(v.VISIT_HIGH_LEVEL, high_level)).sort(v.VISIT_ID, v.POSITION)
    if not include_excursions:
        here = pl.col(v.AT_LOCATION)
        after_excursion = here & ~here.shift(1).over(v.VISIT_ID).fill_null(True)
        rows = rows.filter(here & ~after_excursion)
    numbers = visit_numbers(resolved.visits.filter(at_location(v.HIGH_LEVEL, high_level)))
    return rows.join(numbers, on=v.VISIT_ID, how="left")


def visit_dfg_frames(derivation: Derivation, rows: pl.DataFrame) -> LogFrames:
    """The frames of the second DFG: the visits as objects, their relations as their traces.

    Args:
        derivation: The derivation (events, P, V and W for the event categories).
        rows: `visit_relations_at`.

    Returns:
        LogFrames: Frames for `dfg.graph.directly_follows_graph`.
    """
    e2o = rows.select(c.EVENT, pl.col(VISIT_OBJECT).alias(d.OBJECT), c.OBJECT_TYPE).unique()
    kept = e2o[c.EVENT].unique()
    events = derivation.events.filter(pl.col(c.EVENT).is_in(kept.to_list()))
    objects = e2o.select(d.OBJECT, c.OBJECT_TYPE).unique(d.OBJECT).sort(d.OBJECT)
    categories = event_categories(
        events.select(c.EVENT, c.IS_MOVEMENT, c.IS_TRANSFORMATION, c.IS_PROCESSING, c.ULOC),
        derivation.context.vehicles,
        derivation.context.storage_units,
    )
    return LogFrames(
        e2o=e2o,
        events=events.select(c.EVENT, c.TIME, c.ACTIVITY, c.IS_MOVEMENT, c.IS_TRANSFORMATION, c.IS_PROCESSING),
        objects=objects,
        handling_units=objects[d.OBJECT].alias(c.HU),
        processing=events.filter(pl.col(c.IS_PROCESSING).fill_null(False))[c.EVENT],
        categories=categories,
    )
