"""ARCHIVED (2026-11-29): event agreement under the visit mapping vl_V and its metrics.

Archived because the current concept (`overview/concepts/Visits/Visit mapping.md`) has no metrics for mapping
sets; vl_V itself stays in `visits/visit_location.py`. `visits.pipeline.VisitAnalysis` used to hold these
frames as `agreement` and `agreement_metrics`.

Agreement under vl_V is the agreement of `derivation.agreement.event_agreement` with ℓ = vl_V (no copy of the
definition): an event agrees iff no two of its handling units have different locations ≠ ⊥. The metrics
compare it with the agreement under the high-level location function \\hat{hl}:

| metric | column | definition | better |
|---|---|---|---|
| p^e_agr | n_agreeing, n_events, p_agr | \\|E_t^+(vl_V)\\| / \\|E\\| | ↑ |
| N^e_agr,lost | n_agr_lost | \\|E_t^+(\\hat{hl}) \\ E_t^+(vl_V)\\|, events the mapping breaks | ↓ |
| N^e_agr,gain | n_agr_gain | \\|E_t^+(vl_V) \\ E_t^+(\\hat{hl})\\|, events the mapping repairs | ↑ |

E = the events with at least one hu relation (in the given relations).

Example:
    analysis = analyse_mapping(mapping, "loc", vehicles, P, storage_units)
    changes = agreement_changes(analysis.relations, analysis.visits)
    agreement_metrics(changes)  # one row: n_events, n_agreeing, p_agr, n_agr_lost, n_agr_gain
"""

import polars as pl

from ...derivation import columns as c
from ...derivation.agreement import event_agreement
from ...visits import columns as v
from ...visits.visit_location import VISIT_LOCATION, visit_location

#: Columns of `agreement_changes`.
AGREEING_HIGH_LEVEL = "agreeing_high_level"
AGREEING_VISIT_LOCATION = "agreeing_vl"
CHANGE = "change"
LOST = "lost"
GAINED = "gained"
#: Columns of `agreement_metrics`.
AGREEMENT_METRIC_COLUMNS = [
    "n_events",
    "n_agreeing",
    "p_agr",
    "n_agr_lost",
    "n_agr_gain",
]


def agreement_changes(
    relations: pl.DataFrame,
    visits: pl.DataFrame,
    high_level: str = v.HIGH_LEVEL,
) -> pl.DataFrame:
    """Agreement of every event under \\hat{hl} and under vl_V, and whether the mapping breaks or repairs it.

    Args:
        relations: The relations with hu, event, time, position and `high_level`.
        visits: A disjoint and covering set of visits (see `visit_location`).
        high_level: Column of \\hat{hl}.

    Returns:
        pl.DataFrame: One row per event of E (events with at least one relation), in the order of time: event,
        agreeing_high_level, agreeing_vl, change ("lost" = agreeing under \\hat{hl} only, "gained" =
        under vl_V only, null = unchanged).
    """
    located = visit_location(relations, visits)
    events = relations.sort(c.TIME, c.EVENT).select(c.EVENT).unique(maintain_order=True)
    before = event_agreement(relations, events, high_level).select(
        c.EVENT, pl.col("agreeing").alias(AGREEING_HIGH_LEVEL)
    )
    after = event_agreement(located, events, VISIT_LOCATION).select(
        c.EVENT, pl.col("agreeing").alias(AGREEING_VISIT_LOCATION)
    )
    a, b = pl.col(AGREEING_HIGH_LEVEL), pl.col(AGREEING_VISIT_LOCATION)
    return before.join(after, on=c.EVENT, maintain_order="left").with_columns(
        pl.when(a & ~b)
        .then(pl.lit(LOST))
        .when(~a & b)
        .then(pl.lit(GAINED))
        .alias(CHANGE)
    )


def agreement_metrics(changes: pl.DataFrame) -> pl.DataFrame:
    """p^e_agr, N^e_agr,lost and N^e_agr,gain of `agreement_changes` (pooled over its events).

    Args:
        changes: Output of `agreement_changes` (possibly filtered to some events).

    Returns:
        pl.DataFrame: One row with `AGREEMENT_METRIC_COLUMNS`; p_agr is null without events.
    """
    return (
        changes.select(
            pl.len().cast(pl.Int64).alias("n_events"),
            pl.col(AGREEING_VISIT_LOCATION).sum().cast(pl.Int64).alias("n_agreeing"),
            (pl.col(CHANGE) == LOST).sum().cast(pl.Int64).alias("n_agr_lost"),
            (pl.col(CHANGE) == GAINED).sum().cast(pl.Int64).alias("n_agr_gain"),
        )
        .with_columns(
            pl.when(pl.col("n_events") > 0)
            .then(pl.col("n_agreeing") / pl.col("n_events"))
            .alias("p_agr")
        )
        .select(AGREEMENT_METRIC_COLUMNS)
    )


def changed_events(changes: pl.DataFrame, change: str) -> list[str]:
    """The event ids with the given change ("lost" or "gained"), in the order of `changes` (time).

    Args:
        changes: Output of `agreement_changes`.
        change: `LOST` or `GAINED`.

    Returns:
        list[str]: e.g. ["e8"].
    """
    return changes.filter(pl.col(CHANGE) == change)[c.EVENT].to_list()
