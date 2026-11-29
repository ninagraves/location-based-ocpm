"""ARCHIVED: the visit results that the current concept no longer has, rebuilt from a `VisitAnalysis`.

Archived 2026-11-29 (`archive/README.md`). `visits.pipeline.analyse_visits` and `analyse_visit_set` used to
return these frames as well; now they live here, so they can be brought back without being rewritten:

- the set metrics of the visit set, pooled and per handling unit (`set_metrics.py`);
- the four transfer categories of the earlier concept (stay, direct, vehicle and external shift) with the
  DD-S1 option (`shifts_four_categories.py`);
- the time inside and outside hl (`inside_outside.py`);
- the visit overview: transfer, target and processing statistics and one row per visit (`overview.py`).

Example:
    analysis = analyse_visits(relations, kappa=3, vehicles={"T"}, agg=agg, storage_units={"B1"})
    archived = archived_visit_results(analysis, vehicles={"T"})
    archived.overview  # one row per visit, as before 2026-11-29
"""

from collections.abc import Collection
from dataclasses import dataclass

import polars as pl

from ...visits import columns as v
from ...visits.pipeline import VisitAnalysis
from ...visits.shifts import N_STOPS
from .inside_outside import time_inside_outside
from .overview import (
    processing_statistics,
    transfer_relations,
    transfer_statistics,
    transfer_targets,
    visit_overview,
)
from .set_metrics import set_metrics
from .shifts_four_categories import shift_summary, transfers


@dataclass
class ArchivedVisitResults:
    """The archived results of one visit set (eager frames).

    Attributes:
        set_metrics: One row with the set metrics (`set_metrics.set_metrics`).
        set_metrics_per_hu: The same per handling unit.
        transfers: One row per transfer μ_j with one of the four old categories.
        visits: The visits with the old shift summary (n_direct_shifts, n_vehicle_shifts, ...).
        inside_outside: Per visit: time inside and outside hl.
        transfer_statistics: Per visit and transfer category (`overview.transfer_statistics`).
        transfer_targets: Per visit, category and vehicle / external hl (`overview.transfer_targets`).
        processing_statistics: Per visit and processing activity (empty without waiting times).
        overview: One row per visit with all overview columns (`overview.visit_overview`).
    """

    set_metrics: pl.DataFrame
    set_metrics_per_hu: pl.DataFrame
    transfers: pl.DataFrame
    visits: pl.DataFrame
    inside_outside: pl.DataFrame
    transfer_statistics: pl.DataFrame
    transfer_targets: pl.DataFrame
    processing_statistics: pl.DataFrame
    overview: pl.DataFrame


def archived_visit_results(
    analysis: VisitAnalysis,
    location: str = "loc",
    vehicles_outside_external: bool = False,
) -> ArchivedVisitResults:
    """The archived results for the visit set of `analysis`.

    Args:
        analysis: Output of `visits.pipeline.analyse_visits` or `analyse_visit_set` (with the stops and dwell
            times in its visit relations; the vehicles are those `analysis` was computed with).
        location: Column of loc.
        vehicles_outside_external: DD-S1 of the old categories. False (default): a trip only on vehicles is a
            vehicle shift wherever the vehicles are; True: only if all its relations are at hl.

    Returns:
        ArchivedVisitResults: All frames, collected.
    """
    vrel = analysis.visit_relations
    old_transfers = transfers(vrel, location, vehicles_outside_external)
    base = analysis.visits.select(_columns_before_shifts(analysis.visits.columns))
    with_shifts = base.join(shift_summary(vrel, old_transfers, location), on=v.VISIT_ID, how="left")
    inside = time_inside_outside(vrel, base)
    statistics = transfer_statistics(old_transfers)
    targets = transfer_targets(transfer_relations(vrel, old_transfers), location)
    waiting = analysis.waiting
    if waiting is not None:
        per_activity = processing_statistics(waiting.waiting_times)
    else:
        per_activity = pl.DataFrame(
            schema={v.VISIT_ID: pl.Int64, "activity": pl.String, "n_operations": pl.Int64}
        )
    overview = visit_overview(
        with_shifts,
        inside,
        statistics,
        waiting.summary if waiting is not None else None,
        per_activity if waiting is not None else None,
    )
    rel = analysis.relations
    return ArchivedVisitResults(
        set_metrics=set_metrics(base, vrel, rel),
        set_metrics_per_hu=set_metrics(base, vrel, rel, by_hu=True),
        transfers=old_transfers,
        visits=with_shifts.sort(v.VISIT_ID),
        inside_outside=inside,
        transfer_statistics=statistics,
        transfer_targets=targets,
        processing_statistics=per_activity,
        overview=overview,
    )


def _columns_before_shifts(columns: Collection[str]) -> list[str]:
    """The columns of a visits frame up to (excluding) the shift summary: the visit and its properties."""
    columns = list(columns)
    return columns[: columns.index(N_STOPS)] if N_STOPS in columns else columns
