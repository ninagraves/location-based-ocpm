"""Dwell times and the time spent at locations (`overview/concepts/General Concepts and Notations.md`,
"Dwell time"), for the infix σ of a visit.

For a visit ν = (hu, hl, σ) with n = |σ|:
- dwell time δ_ν(i) = time(σ[i+1]) - time(σ[i]) for i < n, and δ_ν(n) = time(e_out(ν)) - time(σ[n]); the
  handling unit is at loc(σ[i]) for δ_ν(i) (loc is the location after an event). Σ_i δ_ν(i) = d(ν).
- time spent at a low-level location x: d_x(ν) = Σ of δ_ν(i) over the relations at x; at a high-level
  location hl': d_hl'(ν) likewise over the relations with hat-hl = hl'.
The concept's dwell time ends at the next event of σ; for the last relation of a visit it ends at the exit
event e_out(ν), so the dwell times of a visit add up to its duration d(ν).
The split into time inside and outside hl is archived (`archive/visits/inside_outside.py`).

Works for any set of visits (maximal, mapping set, hand-written) given its visit relations.
"""

import polars as pl

from ..derivation import columns as c
from . import columns as v
from .context import Frame
from .sequence import at_positions

#: Column of the visit relations: dwell time δ_ν(i).
DWELL_TIME = "dwell_time"
#: Columns of `time_spent`.
TIME_AT = "time_at"
N_RELATIONS_AT = "n_relations_at"


def add_dwell_times(visit_relations: Frame, visits: Frame) -> Frame:
    """Add δ_ν(i) to every row of the visit relations.

    How it works: the time of the next row of the same visit (`sequence.at_positions` with offset 1); for
    the last row the exit time of the visit.

    Args:
        visit_relations: Output of `maximal.visit_relations` (visit_id, position, time, ...).
        visits: The visits with visit_id and exit_time (e.g. `maximal.visit_table`).

    Returns:
        Frame: `visit_relations` with the column dwell_time (duration), sorted by visit_id and position.
    """
    nxt = at_positions(
        visit_relations,
        visit_relations,
        v.POSITION,
        {c.TIME: "_next_time"},
        group=v.VISIT_ID,
        offset=1,
    )
    return (
        nxt.join(
            visits.select(v.VISIT_ID, pl.col(v.EXIT_TIME).alias("_exit")),
            on=v.VISIT_ID,
            how="left",
        )
        .with_columns(
            (pl.col("_next_time").fill_null(pl.col("_exit")) - pl.col(c.TIME)).alias(
                DWELL_TIME
            )
        )
        .drop("_next_time", "_exit")
        .sort(v.VISIT_ID, v.POSITION)
    )


def time_spent(dwell_relations: Frame, by: str = "loc") -> Frame:
    """Time spent per visit and location: d_x(ν) (by loc) or d_hl'(ν) (by high_level).

    Args:
        dwell_relations: Output of `add_dwell_times`.
        by: Location column, e.g. the loc column (low-level) or "high_level"; null = ⊥.

    Returns:
        Frame: visit_id, hu, `by`, n_relations_at, time_at; sorted by visit_id and time_at (largest first).
    """
    return (
        dwell_relations.group_by(v.VISIT_ID, c.HU, by)
        .agg(
            pl.len().cast(pl.Int64).alias(N_RELATIONS_AT),
            pl.col(DWELL_TIME).sum().alias(TIME_AT),
        )
        .sort(v.VISIT_ID, TIME_AT, descending=[False, True])
    )
