"""What the location nodes of the graphs carry besides their frequency (Nina, 2026-11-29): kinds, default selection and
node statistics.

The location graphs of the page "Directly-follows graph" (Nodes: Locations, High-level locations, Visits) turn every
*occurrence* of a location in a handling unit's trace (a location run, `location_runs.py`, or a visit of V_map,
`location_graph/sequences.py`) into one synthetic event. This module works on a table of these occurrences
(`OCCURRENCE_COLUMNS`) and derives:

- **Kinds** (badges in the location list, like the event categories of activities): an occurrence is *vehicle-only*
  if all its relations at the location are on vehicles (loc ∈ V), *processing* if one of them is a processing
  operation (P), *transforming* if one of them is a transformation event (T). `kind_badges` counts them per location
  and per object type and location, in the shape of `graph.LogFrames.category_badges`.
- **Default selection** (`default_counts`): the locations ranked for the preselection: vehicle-only locations (every
  occurrence vehicle-only) are left out; the others are ranked by their processing or transforming occurrences, then by
  all occurrences, then by name. The usual rule (most frequent 40 %, 3 to 10 per type) then picks from this ranking.
- **Node statistics** (`node_stats`): per location the medians of duration, events and shifts of its occurrences and
  the shares of processing and vehicle-only occurrences, over all occurrences in the log (independent of the selection
  and the variant filter). The page writes them into the nodes and colours the nodes by one of them.

Example (running example, Locations, Level 3): T has the runs (e8) and (e13, e14) of c1, all on the truck, so T is
vehicle-only and left out of the default selection; A1 has the run (e3, e4) of c1 with e3 (roll, a transformation) and
e4 (label, processing), so its badges are P and T.
"""

from __future__ import annotations

import polars as pl
from pydantic import BaseModel

from ..derivation import columns as c
from . import columns as d

#: Kind keys (also the badge keys of the location list).
VEHICLE_ONLY = "vehicle_only"
PROCESSING = "processing"
TRANSFORMATION = "transformation"
KINDS = (VEHICLE_ONLY, PROCESSING, TRANSFORMATION)
#: Columns of an occurrence table: synthetic event id, object type, location (as activity), the kinds, the duration
#: in seconds, the number of events, and the shifts (null where they are not defined, e.g. for location runs).
OCCURRENCE_COLUMNS = (
    c.EVENT,
    c.OBJECT_TYPE,
    c.ACTIVITY,
    VEHICLE_ONLY,
    PROCESSING,
    TRANSFORMATION,
    "duration",
    "n_events",
    "n_internal_shifts",
    "n_external_shifts",
)


class NodeStat(BaseModel):
    """Statistics of a location node over all its occurrences in the log.

    Attributes:
        activity: The location (node name).
        occurrences: Its occurrences (runs or visits).
        median_duration: Median duration in seconds (last minus first timestamp of a run; entry to exit of a visit).
        median_events: Median number of events.
        median_internal_shifts: Median number of internal shifts (visits only; None for runs).
        median_external_shifts: Median number of external shifts (visits only; None for runs).
        processing_share: Share of the occurrences with a processing operation.
        vehicle_share: Share of the vehicle-only occurrences.
        external_share: In the DFG of the visits to a location with "Include excursions": the share of the node's
            relations that are not at the location (1 = only on excursions); None elsewhere.
    """

    activity: str
    occurrences: int
    median_duration: float | None = None
    median_events: float | None = None
    median_internal_shifts: float | None = None
    median_external_shifts: float | None = None
    processing_share: float | None = None
    vehicle_share: float | None = None
    external_share: float | None = None


def kind_badges(occurrences: pl.DataFrame) -> tuple[dict[tuple, dict[str, int]], dict[tuple, dict[str, int]]]:
    """The kind badges of the location list: occurrences per kind, per location and per (object type, location).

    Args:
        occurrences: An occurrence table (`OCCURRENCE_COLUMNS`).

    Returns:
        tuple: ({(location,): {kind: n}}, {(object type, location): {kind: n}}), only non-zero kinds, as
        `graph.LogFrames.category_badges`.
    """

    def by(keys: list[str]) -> dict[tuple, dict[str, int]]:
        counts = occurrences.group_by(keys).agg(pl.col(k).cast(pl.Int64).sum() for k in KINDS)
        return {tuple(row[k] for k in keys): {k: row[k] for k in KINDS if row[k]} for row in counts.iter_rows(named=True)}

    return by([c.ACTIVITY]), by([c.OBJECT_TYPE, c.ACTIVITY])


def default_counts(occurrences: pl.DataFrame) -> pl.DataFrame:
    """The ranking of the locations for the default selection (see the module docstring).

    Args:
        occurrences: An occurrence table.

    Returns:
        pl.DataFrame: Columns object_type, activity, events (occurrences), sorted per type: processing or transforming
        occurrences (descending), occurrences (descending), name; without vehicle-only locations.
    """
    working = pl.col(PROCESSING) | pl.col(TRANSFORMATION)
    return (
        occurrences.group_by(c.OBJECT_TYPE, c.ACTIVITY)
        .agg(
            pl.len().alias(d.EVENTS),
            working.sum().alias("_working"),
            pl.col(VEHICLE_ONLY).all().alias("_vehicle"),
        )
        .filter(~pl.col("_vehicle"))
        .sort([c.OBJECT_TYPE, "_working", d.EVENTS, c.ACTIVITY], descending=[False, True, True, False])
        .select(c.OBJECT_TYPE, c.ACTIVITY, d.EVENTS)
    )


def node_stats(occurrences: pl.DataFrame) -> list[NodeStat]:
    """The statistics of every location node (see `NodeStat`).

    Args:
        occurrences: An occurrence table.

    Returns:
        list[NodeStat]: One per location, by name.
    """
    stats = (
        occurrences.group_by(c.ACTIVITY)
        .agg(
            pl.len().alias("occurrences"),
            pl.col("duration").median().alias("median_duration"),
            pl.col("n_events").median().alias("median_events"),
            pl.col("n_internal_shifts").median().alias("median_internal_shifts"),
            pl.col("n_external_shifts").median().alias("median_external_shifts"),
            pl.col(PROCESSING).mean().alias("processing_share"),
            pl.col(VEHICLE_ONLY).mean().alias("vehicle_share"),
        )
        .sort(c.ACTIVITY)
    )
    return [NodeStat(**row) for row in stats.iter_rows(named=True)]
