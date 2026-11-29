"""Example traces of a location (Nina, 2026-11-29): the object traces of handling units visiting it and the traces of
the visits themselves, every event coloured by its location ℓ (`visits.trace_figure`), so that excursions and shifts
stand out.

- `visiting_handling_units`: the handling units with visits to the location, most visits first (the default examples
  and the choices of the page).
- `object_traces_figure`: the whole object traces of some of them with their visits of V_map (filled bars).
- `visit_traces_figure`: only the relations of their visits to the location, one row per visit ("c1 · v2"), each with
  its visit bar; positions start at 1 in every visit.

Example (running example, κ_max = 2, S5 with λ = 0.75): A has the visit v1 of c1 from e3 to e11; its visit trace is
⟨e3, ..., e11⟩ with the excursion ⟨e7, e8⟩ to T in the colour of T, its object trace is all of otrace(c1) with the
visits v1 (A) and v2 (T).
"""

from collections.abc import Sequence

import plotly.graph_objects as go
import polars as pl

from ..derivation import columns as c
from ..visit_jobs import VisitResults
from ..visits import columns as v
from ..visits.trace_figure import Axis, relations_for_figure, trace_figure
from .visit_dfg import VISIT_OBJECT, at_location, visit_numbers


def visiting_handling_units(results: VisitResults, high_level: str | None) -> pl.DataFrame:
    """The handling units with visits of V_map to a location.

    Args:
        results: The visits.
        high_level: The location (None = ⊥).

    Returns:
        pl.DataFrame: Columns hu, object_type, visits; most visits first, then by id.
    """
    visits = results.resolved.visits.filter(at_location(v.HIGH_LEVEL, high_level))
    types = results.mapping.relations.select(c.HU, c.OBJECT_TYPE).unique(c.HU)
    return (
        visits.group_by(c.HU)
        .agg(pl.len().alias("visits"))
        .join(types, on=c.HU, how="left")
        .sort(["visits", c.HU], descending=[True, False])
        .select(c.HU, c.OBJECT_TYPE, "visits")
    )


def object_traces_figure(
    results: VisitResults, handling_units: Sequence[str], axis: Axis = "trace position"
) -> go.Figure:
    """The object traces of some handling units with their visits of V_map.

    Args:
        results: The visits.
        handling_units: The handling units, top to bottom.
        axis: The x axis.

    Returns:
        go.Figure: Relations at ℓ coloured by location, high-level ribbon, visits of V_map as filled bars.
    """
    inputs = results.inputs
    rel = relations_for_figure(
        results.mapping.relations,
        inputs.location,
        list(handling_units),
        inputs.agg,
        inputs.vehicles,
        inputs.storage_units,
        axis,
        list(inputs.processing),
    )
    visits = (
        results.resolved.visits.filter(pl.col(c.HU).is_in(list(handling_units)))
        .join(visit_numbers(results.resolved.visits.filter(pl.col(c.HU).is_in(list(handling_units)))), on=v.VISIT_ID)
        .select(
            c.HU,
            v.HIGH_LEVEL,
            v.FIRST_EVENT,
            v.LAST_EVENT,
            pl.lit("resolved").alias("group"),
            ("v" + pl.col("visit_no").cast(pl.String)).alias(v.VISIT_ID),
        )
    )
    return trace_figure(rel, visits, filled_groups=("resolved",), dashed_groups=())


def visit_traces_figure(
    results: VisitResults, high_level: str | None, handling_units: Sequence[str], axis: Axis = "trace position"
) -> go.Figure:
    """The traces of the visits of some handling units to a location: one row per visit with its relations
    (excursions included) and its visit bar.

    Args:
        results: The visits.
        high_level: The location (None = ⊥).
        handling_units: The handling units, top to bottom (their visits in trace order).
        axis: The x axis.

    Returns:
        go.Figure: One row per visit ("c1 · v2"), relations coloured by location.
    """
    inputs = results.inputs
    units = list(handling_units)
    mine = results.resolved.visits.filter(pl.col(c.HU).is_in(units))
    numbers = visit_numbers(mine)
    chosen = mine.filter(at_location(v.HIGH_LEVEL, high_level)).join(numbers, on=v.VISIT_ID)
    rank = {hu: i for i, hu in enumerate(units)}
    chosen = chosen.with_columns(pl.col(c.HU).replace_strict(rank, return_dtype=pl.Int64).alias("_rank")).sort(
        "_rank", "visit_no"
    )
    members = results.resolved.visit_relations.join(chosen.select(v.VISIT_ID, VISIT_OBJECT), on=v.VISIT_ID).select(
        c.HU, c.EVENT, VISIT_OBJECT
    )
    relations = (
        results.mapping.relations.join(members, on=[c.HU, c.EVENT])
        .drop(c.HU)
        .rename({VISIT_OBJECT: c.HU})
    )
    rel = relations_for_figure(
        relations,
        inputs.location,
        chosen[VISIT_OBJECT].to_list(),
        inputs.agg,
        inputs.vehicles,
        inputs.storage_units,
        axis,
        list(inputs.processing),
    )
    visits = chosen.select(
        pl.col(VISIT_OBJECT).alias(c.HU),
        v.HIGH_LEVEL,
        v.FIRST_EVENT,
        v.LAST_EVENT,
        pl.lit("resolved").alias("group"),
        ("v" + pl.col("visit_no").cast(pl.String)).alias(v.VISIT_ID),
    )
    return trace_figure(rel, visits, filled_groups=("resolved",), dashed_groups=())
