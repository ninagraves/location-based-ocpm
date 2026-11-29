"""ARCHIVED: time inside and outside hl during a visit (old concept note `overview/concepts/Visit Mappings.md`,
"identifying shifts", related notations).

Archived 2026-11-29 (`archive/README.md`): the current concept has dwell times and the time spent at a
location (`visits.dwell`), but not the split into inside and outside hl. Used by the archived visit overview.
"""

import polars as pl

from ...visits import columns as v
from ...visits.context import Frame
from ...visits.dwell import DWELL_TIME

#: Columns of `time_inside_outside`.
TIME_INSIDE = "time_inside"
TIME_OUTSIDE = "time_outside"


def time_inside_outside(dwell_relations: Frame, visits: Frame) -> Frame:
    """Per visit: time inside hl, d_hl(ν), and time outside, d(ν) - d_hl(ν).

    Args:
        dwell_relations: Output of `add_dwell_times` (with at_location).
        visits: The visits with visit_id and duration.

    Returns:
        Frame: visit_id, time_inside, time_outside.
    """
    inside = dwell_relations.group_by(v.VISIT_ID).agg(
        pl.col(DWELL_TIME).filter(pl.col(v.AT_LOCATION)).sum().alias(TIME_INSIDE)
    )
    return (
        visits.select(v.VISIT_ID, v.DURATION)
        .join(inside, on=v.VISIT_ID, how="left")
        .with_columns(
            pl.col(TIME_INSIDE).fill_null(pl.col(v.DURATION) - pl.col(v.DURATION))
        )
        .with_columns((pl.col(v.DURATION) - pl.col(TIME_INSIDE)).alias(TIME_OUTSIDE))
        .select(v.VISIT_ID, TIME_INSIDE, TIME_OUTSIDE)
        .sort(v.VISIT_ID)
    )
