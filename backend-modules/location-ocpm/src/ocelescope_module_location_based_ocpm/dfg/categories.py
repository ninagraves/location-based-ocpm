"""Step 1a: the event categories of the page's toolbar (Nina, 2026-11-15; "Other movements" since 2026-11-20).

Five categories of events, all selected by default; deselecting one removes the events of that category from the
traces (projection, as the activity selection in `projection.py`), before anything else:

| Key | Label | Events |
|---|---|---|
| `to_vehicle` | Move to vehicle | $e \\in M$ with target location $uloc(e) \\in V$ |
| `to_storage` | Move to storage | $e \\in M$ with $uloc(e) \\in W$ |
| `other_movement` | Other movements | $e \\in M$ with $uloc(e) \\notin V \\cup W$ (or not provided) |
| `processing` | Processing | $P$ |
| `transformation` | Transforming | $T$ |

The three movement categories split $M$ (Nina, 2026-11-20: the button "Movements" for all of $M$ was dropped). The
categories can still overlap (a movement may be a processing operation; $P$ may contain transformation events): an
event is removed only if **all** its categories are deselected (Nina, 2026-11-15). Events in no category are always
kept.
Example: a "load truck" event (uloc = truck, a vehicle) is only in Move to vehicle: deselecting it removes the event.
A "crane move" to a gate is only in Other movements: deselecting Other movements removes it, Move to vehicle and Move
to storage leave it.
"""

from __future__ import annotations

from collections.abc import Collection

import polars as pl

from ..derivation import columns as c
from . import columns as d

TO_VEHICLE = "to_vehicle"
TO_STORAGE = "to_storage"
OTHER_MOVEMENT = "other_movement"
PROCESSING = "processing"
TRANSFORMATION = "transformation"
#: Category key -> label, in the order of the toolbar.
CATEGORIES: dict[str, str] = {
    TO_VEHICLE: "Move to vehicle",
    TO_STORAGE: "Move to storage",
    OTHER_MOVEMENT: "Other movements",
    PROCESSING: "Processing",
    TRANSFORMATION: "Transforming",
}
#: Categories deselected by default (Nina, 2026-11-16: Move to vehicle / storage; 2026-11-19: all movements, since
#: 2026-11-20 as the three movement categories). As an event stays while any of its categories is selected, this
#: removes the movements that are not also processing operations or transformations.
DEFAULT_EXCLUDED: tuple[str, ...] = (TO_VEHICLE, TO_STORAGE, OTHER_MOVEMENT)


def event_categories(events: pl.DataFrame, vehicles: Collection[str], storage_units: Collection[str]) -> pl.DataFrame:
    """The categories of every event.

    Args:
        events: Events with columns event, is_movement, is_transformation, is_processing and uloc (target location;
            null = not provided).
        vehicles: The vehicles V (locations).
        storage_units: The storage units W (locations).

    Returns:
        pl.DataFrame: Column event and one boolean column per key of `CATEGORIES`.
    """
    movement = pl.col(c.IS_MOVEMENT).fill_null(False)
    to_vehicle = movement & pl.col(c.ULOC).is_in(list(vehicles)).fill_null(False)
    to_storage = movement & pl.col(c.ULOC).is_in(list(storage_units)).fill_null(False)
    return events.select(
        c.EVENT,
        to_vehicle.alias(TO_VEHICLE),
        to_storage.alias(TO_STORAGE),
        (movement & ~to_vehicle & ~to_storage).alias(OTHER_MOVEMENT),
        pl.col(c.IS_PROCESSING).fill_null(False).alias(PROCESSING),
        pl.col(c.IS_TRANSFORMATION).fill_null(False).alias(TRANSFORMATION),
    )


def category_counts(categories: pl.DataFrame) -> dict[str, int]:
    """Number of events per category.

    Args:
        categories: `event_categories`.

    Returns:
        dict[str, int]: Category key -> events of the log in it.
    """
    row = categories.select(pl.col(k).sum() for k in CATEGORIES).row(0, named=True)
    return {k: int(v or 0) for k, v in row.items()}


def removed_events(categories: pl.DataFrame, excluded: Collection[str]) -> pl.DataFrame:
    """The events removed by deselecting categories: those in at least one category and in no selected one.

    Example: with Movements and Move to vehicle deselected, a "load truck" event (movement to a vehicle) is removed,
    a "roll" event (transformation, also processing) is kept, and an event in no category is kept.

    Args:
        categories: `event_categories`.
        excluded: Deselected category keys (unknown keys are ignored).

    Returns:
        pl.DataFrame: Column event (empty if nothing is deselected).
    """
    excluded = [k for k in excluded if k in CATEGORIES]
    if not excluded:
        return categories.select(c.EVENT).clear()
    selected = [k for k in CATEGORIES if k not in excluded]
    in_any = pl.any_horizontal(pl.col(k) for k in CATEGORIES)
    in_selected = pl.any_horizontal(pl.col(k) for k in selected) if selected else pl.lit(False)
    return categories.filter(in_any & ~in_selected).select(c.EVENT)


def remove_categories(
    traces: pl.DataFrame, categories: pl.DataFrame, excluded: Collection[str], kept_activities: Collection[str] = ()
) -> pl.DataFrame:
    """Remove the events whose categories are all deselected from the traces (projection).

    Activities in `kept_activities` keep all their events (Nina, 2026-11-29: checking an activity in the list
    overrides the event categories that were switched off before, e.g. "load truck" with Move to vehicle off).

    Args:
        traces: Object traces (`traces.object_traces`), sorted by object and position.
        categories: `event_categories`.
        excluded: Deselected category keys.
        kept_activities: Activities whose events stay whatever their categories.

    Returns:
        pl.DataFrame: The kept rows, same columns and order, with `position` renumbered from 1 per object.
    """
    if not [k for k in excluded if k in CATEGORIES]:
        return traces
    removed = removed_events(categories, excluded)
    kept = traces.filter(pl.col(c.ACTIVITY).is_in(list(kept_activities))).select(c.EVENT) if kept_activities else None
    if kept is not None and not kept.is_empty():
        removed = removed.join(kept, on=c.EVENT, how="anti")
    return (
        traces.join(removed, on=c.EVENT, how="anti", maintain_order="left")
        .with_columns(pl.int_range(1, pl.len() + 1, dtype=pl.UInt32).over(d.OBJECT).alias(d.POSITION))
    )


def grouped_category_counts(categories: pl.DataFrame, rows: pl.DataFrame, by: Collection[str]) -> pl.DataFrame:
    """Number of events per category within groups, e.g. per activity or per object type and activity.

    Args:
        categories: `event_categories`.
        rows: Column event and the columns `by`; each event at most once per group.
        by: The group columns.

    Returns:
        pl.DataFrame: The columns `by` and one count column per key of `CATEGORIES` (groups without any categorised
        event are left out).
    """
    return (
        rows.lazy()
        .join(categories.lazy(), on=c.EVENT)
        .group_by(list(by))
        .agg(pl.col(k).sum().cast(pl.Int64) for k in CATEGORIES)
        .filter(pl.any_horizontal(pl.col(k) > 0 for k in CATEGORIES))
        .collect()
    )


def counts_by_group(counts: pl.DataFrame, by: Collection[str]) -> dict[tuple, dict[str, int]]:
    """`grouped_category_counts` as a dictionary, with only the non-zero categories.

    Args:
        counts: `grouped_category_counts`.
        by: Its group columns.

    Returns:
        dict[tuple, dict[str, int]]: Group values -> category key -> events, e.g. {("load",): {"to_vehicle": 9}}.
    """
    return {
        tuple(row[b] for b in by): {k: row[k] for k in CATEGORIES if row[k]} for row in counts.iter_rows(named=True)
    }
