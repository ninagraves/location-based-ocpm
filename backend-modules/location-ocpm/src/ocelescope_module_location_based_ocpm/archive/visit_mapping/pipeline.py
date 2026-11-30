"""ARCHIVED (2026-11-29): the evaluation metrics of a mapping set and the comparison of strategies by them.

`visit_mapping.pipeline.derive_mapping_set` used to return the metrics as `MappingAnalysis.metrics`, and
`compare_strategies` lived there too. Both are rebuilt here from a `MappingAnalysis`, so they can be brought
back without being rewritten. The default comparison includes the archived S6 (`strategies.domain_knowledge`).

Example:
    mapping = derive_mapping_set(relations, "loc", agg, vehicles, 3, P, "S1", storage_units)
    metrics = mapping_set_metrics(mapping, vehicles, P)
    metrics.pooled  # one row: n_visits, p_conf, p_agr, ...
    table, analyses = compare_strategies(relations, location="loc", agg=agg, vehicles=vehicles, kappa=3,
                                         processing=P, storage_units=storage_units)
"""

from collections.abc import Collection, Sequence

import polars as pl

from ...visit_mapping.pipeline import MappingAnalysis, derive_mapping_set
from ...visit_mapping.strategies import LocalStrategy, StrategyLike
from ...visit_mapping.sweep import later_wins
from .metrics import MappingMetrics, mapping_metrics
from .strategies import domain_knowledge

#: Column of the comparison table: the strategy's name.
STRATEGY = "strategy"


def mapping_set_metrics(
    analysis: MappingAnalysis,
    vehicles: Collection[str] = (),
    processing: Collection[str] | None = None,
    location: str = "loc",
    trivial_excludes_connecting: bool = True,
) -> MappingMetrics:
    """The evaluation metrics of the mapping set of `analysis` (as `MappingAnalysis.metrics` before 2026-11-29).

    Args:
        analysis: Output of `visit_mapping.pipeline.derive_mapping_set`.
        vehicles: The set V (the same as for `derive_mapping_set`).
        processing: The processing operations P as event ids; None = T.
        location: Column of loc.
        trivial_excludes_connecting: See `metrics.visit_metrics`.

    Returns:
        MappingMetrics: Per visit, per handling unit and pooled.
    """
    return mapping_metrics(
        analysis.relations,
        analysis.mapping,
        vehicles,
        processing,
        location,
        trivial_excludes_connecting=trivial_excludes_connecting,
    )


def compare_strategies(
    relations: pl.DataFrame | pl.LazyFrame,
    strategies: Sequence[StrategyLike] | None = None,
    trivial_excludes_connecting: bool = True,
    **kwargs,
) -> tuple[pl.DataFrame, dict[str, MappingAnalysis]]:
    """Pooled metrics of several strategies side by side.

    Args:
        relations: As for `derive_mapping_set`.
        strategies: The strategies to compare; None = S1 to S5 and the archived S6.
        trivial_excludes_connecting: See `metrics.visit_metrics`.
        **kwargs: Further arguments of `derive_mapping_set` (location, agg, vehicles, kappa, processing, ...).

    Returns:
        tuple[pl.DataFrame, dict[str, MappingAnalysis]]: One row per strategy (column strategy, then the
        pooled metrics), and the analyses by strategy name.
    """
    if strategies is None:
        # S4 as it was when the metrics were archived ("later wins"; S4 became "no vehicle absorption" on 2026-11-29).
        strategies = ("S1", "S2", "S3", LocalStrategy(later_wins, "S4 later wins"), "S5", domain_knowledge())
    analyses = {}
    tables = []
    for strategy in strategies:
        analysis = derive_mapping_set(relations, strategy=strategy, **kwargs)
        analyses[analysis.strategy] = analysis
        metrics = mapping_set_metrics(
            analysis,
            kwargs.get("vehicles", ()),
            kwargs.get("processing"),
            kwargs.get("location", "loc"),
            trivial_excludes_connecting,
        )
        tables.append(metrics.pooled.with_columns(pl.lit(analysis.strategy).alias(STRATEGY)))
    table = pl.concat(tables)
    return table.select(STRATEGY, pl.exclude(STRATEGY)), analyses
