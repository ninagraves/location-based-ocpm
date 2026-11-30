"""Step 2: the variant filter, per object type (called "paths" before; Nina, 2026-11-15).

A *variant* of an object is the sequence of the activities of its (projected) trace.
The variant threshold $\\pi_{ot} \\in [0, 100]$ (percent) of an object type $ot$ keeps the most frequent variants of
$ot$ until they cover at least $\\pi_{ot}$ % of its objects: variants are ranked by their number of objects
(descending; equally frequent variants by their first occurrence in the log, i.e. the earliest first event of
their objects, Nina 2026-11-15; then by the variant itself), and a variant is kept if the objects of the
variants ranked before it cover less than $\\pi_{ot} / 100 \\cdot |O_{ot}|$.
Ties are not kept together on purpose: in logistics logs most objects often have a variant of their own (all
variants have one object), and keeping ties would then keep every variant for any threshold.
$\\pi_{ot} = 100$ keeps every variant, $\\pi_{ot} = 0$ keeps none.
Default (Nina, 2026-11-15): one threshold for all selected types, the smallest whole percentage that keeps at
least the `TOP_VARIANTS` = 3 top-ranked variants of every selected type (`default_variant_threshold`).
("The percentage it would take": since ties are not kept together, every threshold above the share of the first
two variants keeps the third; rounded up to the next whole percentage.)
Only the objects of kept variants contribute to the arcs and nodes of the graph.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping

import polars as pl

from ..derivation import columns as c
from . import columns as d

#: Number of top-ranked variants of every type that the default variant threshold keeps (Nina, 2026-11-15).
TOP_VARIANTS = 3
#: Column: time of the first event of an object (and the earliest of a variant's objects).
FIRST_TIME = "first_time"
#: Column: rank of a variant within its object type (1 = most frequent).
RANK = "rank"


def object_variants(traces: pl.DataFrame) -> pl.DataFrame:
    """The variant of every object.

    Args:
        traces: Object traces, sorted by object and position (`traces.object_traces`).

    Returns:
        pl.DataFrame: Columns object, object_type, variant (activities joined by `VARIANT_SEPARATOR`),
        first_time (time of the object's first event).
    """
    return traces.group_by(d.OBJECT, c.OBJECT_TYPE, maintain_order=True).agg(
        pl.col(c.ACTIVITY).sort_by(d.POSITION).str.join(d.VARIANT_SEPARATOR).alias(d.VARIANT),
        pl.col(c.TIME).min().alias(FIRST_TIME),
    )


def variant_ranking(variants: pl.DataFrame) -> pl.DataFrame:
    """The variants of every object type with their number of objects, most frequent first.

    Equally frequent variants are ranked by their first occurrence in the log (the earliest first event of
    their objects; Nina, 2026-11-15), then by the variant itself.

    Args:
        variants: Columns object, object_type, variant, first_time (`object_variants`).

    Returns:
        pl.DataFrame: Columns object_type, variant, objects (count), first_time, rank (1 = most frequent,
        within the object type), covered_before (objects of the paths ranked before it within the object
        type), sorted by object type and rank.
    """
    return (
        variants.group_by(c.OBJECT_TYPE, d.VARIANT)
        .agg(pl.len().alias(d.OBJECTS), pl.col(FIRST_TIME).min())
        .sort([c.OBJECT_TYPE, d.OBJECTS, FIRST_TIME, d.VARIANT], descending=[False, True, False, False])
        .with_columns(
            pl.int_range(1, pl.len() + 1, dtype=pl.UInt32).over(c.OBJECT_TYPE).alias(RANK),
            (pl.col(d.OBJECTS).cum_sum().over(c.OBJECT_TYPE) - pl.col(d.OBJECTS)).alias("covered_before"),
        )
    )


def needed_variant_thresholds(ranking: pl.DataFrame) -> dict[str, float]:
    """Per object type: the smallest whole percentage that keeps its `TOP_VARIANTS` (3) top-ranked variants.

    A variant is kept if the variants ranked before it cover less than the threshold, so the third variant is
    kept by every threshold above the share $s_2$ of the objects of the first two: the smallest whole percentage is
    $\\lfloor s_2 \\rfloor + 1$ (with fewer than 3 variants: the share of all but the last one; 1 variant: 1 %).
    Example: 5 coils with a variant each: $s_2$ = 40 % -> 41 % (keeps exactly 3 variants, which cover 60 %).

    Args:
        ranking: Ranked variants (`variant_ranking`).

    Returns:
        dict[str, float]: Object type -> threshold in percent (at most 100).
    """
    last = pl.col(RANK) == pl.min_horizontal(pl.lit(TOP_VARIANTS), pl.col(RANK).max().over(c.OBJECT_TYPE))
    shares = (
        ranking.with_columns((pl.col("covered_before") * 100 / pl.col(d.OBJECTS).sum().over(c.OBJECT_TYPE)).alias("share"))
        .filter(last)
        .select(c.OBJECT_TYPE, "share")
    )
    return {t: min(100.0, float(math.floor(round(v, 6)) + 1)) for t, v in shares.iter_rows()}


#: Decimals of the exact needed thresholds shown in the unfold of the activity list (Nina, 2026-11-18).
EXACT_DECIMALS = 3


def activity_variant_thresholds(ranking: pl.DataFrame) -> pl.DataFrame:
    """Per object type and activity: the smallest whole variant threshold that keeps a variant containing it.

    The activity is on an included trace as soon as the best-ranked variant $v$ containing it is kept, i.e. for every
    threshold above the share of the objects of the variants ranked before $v$ (`covered_before`): the smallest whole
    percentage is that share rounded down plus 1 (Nina, 2026-11-15, for the activity list). Example: 10 pallets with
    the variants (5, 3, 1, 1 pallets); SC only in the third variant: covered before 8 -> 81 %.
    `needed_exact` is the smallest threshold with `EXACT_DECIMALS` (3) decimals (Nina, 2026-11-18, shown in the
    unfold): the share rounded down to 3 decimals plus 0.001, e.g. 2 of 3 objects before (66.666… %) -> 66.667 %,
    where `needed` says 67 %.

    Args:
        ranking: Ranked variants (`variant_ranking`).

    Returns:
        pl.DataFrame: Columns object_type, activity, needed (whole percent, 1 to 100), needed_exact (percent with 3
        decimals, 0.001 to 100).
    """
    step = 10.0**EXACT_DECIMALS
    total = pl.col(d.OBJECTS).sum().over(c.OBJECT_TYPE)
    return (
        ranking.with_columns((pl.col("covered_before") * 100 / total).alias("share"))
        .with_columns(pl.col(d.VARIANT).str.split(d.VARIANT_SEPARATOR).alias(c.ACTIVITY))
        .explode(c.ACTIVITY)
        .group_by(c.OBJECT_TYPE, c.ACTIVITY)
        .agg(pl.col("share").min())
        .select(
            c.OBJECT_TYPE,
            c.ACTIVITY,
            pl.min_horizontal(pl.col("share").round(6).floor() + 1, pl.lit(100.0)).alias("needed"),
            pl.min_horizontal(
                ((pl.col("share") * step).round(6).floor() + 1) / step, pl.lit(100.0)
            ).round(EXACT_DECIMALS).alias("needed_exact"),
        )
        .sort(c.OBJECT_TYPE, c.ACTIVITY)
    )


def default_variant_threshold(ranking: pl.DataFrame, object_types: Collection[str]) -> float:
    """The default variant threshold: one value for all given types that keeps at least their 3 top variants.

    The largest `needed_variant_thresholds` of the types (Nina, 2026-11-15). Example: pallets need 41 %, trucks
    61 % -> 61 % for both (pallets then keep 3 or more variants).

    Args:
        ranking: Ranked variants (`variant_ranking`).
        object_types: The selected object types.

    Returns:
        float: Threshold in percent (100 if no type has variants).
    """
    needed = [v for t, v in needed_variant_thresholds(ranking).items() if t in set(object_types)]
    return max(needed) if needed else 100.0


def kept_variants(ranking: pl.DataFrame, thresholds: Mapping[str, float]) -> pl.DataFrame:
    """The variants kept by the variant thresholds.

    Args:
        ranking: Ranked variants (`variant_ranking`).
        thresholds: Variant threshold per object type in percent (0 to 100, decimals allowed); a missing type uses
            100 (all variants).

    Returns:
        pl.DataFrame: The rows of `ranking` that are kept.
    """
    threshold = pl.col(c.OBJECT_TYPE).replace_strict(dict(thresholds), default=100.0, return_dtype=pl.Float64)
    total = pl.col(d.OBJECTS).sum().over(c.OBJECT_TYPE)
    # Compared in objects times percent (rounded against floating-point noise), so that e.g. 7 % of 100 objects
    # is exactly 7 objects.
    return ranking.filter(pl.col("covered_before") * 100 < (threshold * total).round(6))


def variant_filter(traces: pl.DataFrame, thresholds: Mapping[str, float]) -> pl.DataFrame:
    """Keep the traces of the objects whose variant is kept by the variant threshold of their object type.

    Args:
        traces: Object traces (`traces.object_traces`, projected by `projection.project_traces`).
        thresholds: Variant threshold per object type in percent; a missing type uses 100 (all variants).

    Returns:
        pl.DataFrame: The rows of `traces` of kept objects, in the same order.
    """
    variants = object_variants(traces)
    kept = kept_variants(variant_ranking(variants), thresholds).select(c.OBJECT_TYPE, d.VARIANT)
    objects = variants.join(kept, on=[c.OBJECT_TYPE, d.VARIANT], how="semi").select(d.OBJECT)
    return traces.join(objects, on=d.OBJECT, how="semi", maintain_order="left")


#: Column: the deselected activity that is added to the projection (`added_activity_thresholds`).
CANDIDATE = "candidate"
#: Separates object type and candidate in the pseudo object types of `added_activity_thresholds`.
PSEUDO_SEPARATOR = "\x1f"


def _ranked_before(objects: str, first_time: str, variant: str, other: str) -> pl.Expr:
    """True if the variant in the columns (objects, first_time, variant) is ranked before v*, whose columns carry the
    suffix `other` (`variant_ranking`: more objects first, then the earlier first time, then the variant)."""
    o, t, v = pl.col(objects), pl.col(first_time), pl.col(variant)
    o2, t2, v2 = pl.col(d.OBJECTS + other), pl.col(FIRST_TIME + other), pl.col(d.VARIANT + other)
    return (o > o2) | ((o == o2) & ((t < t2) | ((t == t2) & (v < v2))))


def _first_times_without(
    variants: pl.DataFrame, pairs: pl.DataFrame, candidates: pl.DataFrame
) -> pl.DataFrame:
    """The first time of a variant without the objects that have a candidate: per (object type, candidate, variant)
    of `pairs`, the earliest first time of the variant's objects that do not have the candidate.

    The variant's objects are numbered k = 0, 1, ... by first time. The objects with the candidate have the numbers
    k_0 < k_1 < ...; the first object without it has the smallest number not among them, which is the number of
    i with k_i = i (all k_i = i form a prefix, since the k_i are distinct and increasing). Example: the objects 0, 1
    and 3 have the candidate, so object 2 is the first without it. Pairs whose objects all have the candidate get no
    row. (Vectorised on 2026-11-29: the former walk along k took a round per object and 9 s on the steel log.)
    """
    ordered = variants.sort(c.OBJECT_TYPE, d.VARIANT, FIRST_TIME, d.OBJECT).with_columns(
        pl.int_range(pl.len()).over(c.OBJECT_TYPE, d.VARIANT).alias("_k")
    )
    keys = [c.OBJECT_TYPE, CANDIDATE, d.VARIANT]
    first_free = (
        candidates.join(ordered.select(d.OBJECT, c.OBJECT_TYPE, d.VARIANT, "_k"), on=[d.OBJECT, c.OBJECT_TYPE])
        .join(pairs.select(keys), on=keys, how="semi")
        .group_by(keys)
        .agg((pl.col("_k").sort() == pl.int_range(pl.len())).sum().alias("_free"))
    )
    return (
        pairs.select(keys)
        .join(first_free, on=keys, how="left")
        .with_columns(pl.col("_free").fill_null(0))
        .join(
            ordered.select(c.OBJECT_TYPE, d.VARIANT, pl.col("_k").alias("_free"), pl.col(FIRST_TIME).alias("_new_time")),
            on=[c.OBJECT_TYPE, d.VARIANT, "_free"],
        )
        .select(*keys, "_new_time")
    )


def added_activity_thresholds(
    traces: pl.DataFrame, variants: pl.DataFrame, included: Mapping[str, Collection[str]]
) -> pl.DataFrame:
    """Per object type and deselected activity: the variant threshold it would need if it were selected (alone).

    For a deselected activity $a$ of a selected type $ot$, the traces are projected on the selected activities plus
    $a$; objects without $a$ keep their variant. The needed threshold is then `activity_variant_thresholds` of $a$
    on these variants (Nina, 2026-11-16, for the lower part of the activity list).
    Example: coils project on (roll, crane move); "label" occurs in 2 of 5 coils, which then get the variant
    (roll, label, crane move) of 2 objects, ranked first -> 1 %.

    How it is computed without ranking all variants once per candidate (that took 57 million rows for the 2,160
    locations and 26,000 handling units of a type in the location DFG of a large log; 2026-11-29):
    - Only the objects with $a$ change their variant, and exactly their new variants contain $a$; the best ranked of
      them, $v^*$, decides. It comes from ranking the changed objects alone, one pseudo object type per candidate.
    - The objects ranked before $v^*$ are those of the unchanged variants ranked before it: the original ranking's
      variants ranked before $v^*$ (a running sum over the original ranking with $v^*$ sorted in), corrected for the
      variants that lost objects with $a$ (fewer objects, possibly a later first time: `_first_times_without`).
    - The total is the type's objects with a projected variant, minus those with $a$ among them, plus all objects
      with $a$.

    Args:
        traces: Object traces of the selected types before the projection (after removing event categories).
        variants: The variants of the projected traces (`object_variants`).
        included: Selected type -> its selected activities.

    Returns:
        pl.DataFrame: Columns object_type, activity, needed, needed_exact (as `activity_variant_thresholds`); only deselected activities of
        selected types that occur in their traces.
    """
    schema = {c.OBJECT_TYPE: pl.String, c.ACTIVITY: pl.String, "needed": pl.Float64, "needed_exact": pl.Float64}
    pairs = pl.DataFrame(
        [(t, a) for t, activities in included.items() for a in activities],
        schema={c.OBJECT_TYPE: pl.String, c.ACTIVITY: pl.String},
        orient="row",
    )
    own = traces.filter(pl.col(c.OBJECT_TYPE).is_in(list(included)))
    # (object, candidate): the deselected activities each object has.
    candidates = (
        own.join(pairs, on=[c.OBJECT_TYPE, c.ACTIVITY], how="anti")
        .select(d.OBJECT, c.OBJECT_TYPE, pl.col(c.ACTIVITY).alias(CANDIDATE))
        .unique()
    )
    if candidates.is_empty():
        return pl.DataFrame(schema=schema)
    selected_rows = own.join(pairs, on=[c.OBJECT_TYPE, c.ACTIVITY], how="semi")
    # Changed objects: their selected events plus the candidate's events.
    changed_rows = pl.concat(
        [
            candidates.join(selected_rows, on=[d.OBJECT, c.OBJECT_TYPE]),
            candidates.join(own, left_on=[d.OBJECT, c.OBJECT_TYPE, CANDIDATE], right_on=[d.OBJECT, c.OBJECT_TYPE, c.ACTIVITY])
            .with_columns(pl.col(CANDIDATE).alias(c.ACTIVITY)),
        ],
        how="diagonal",
    )
    pseudo = pl.concat_str(c.OBJECT_TYPE, pl.lit(PSEUDO_SEPARATOR), CANDIDATE)
    changed = object_variants(changed_rows.with_columns(pseudo.alias(c.OBJECT_TYPE)).sort(d.OBJECT, d.POSITION))
    split = pl.col(c.OBJECT_TYPE).str.split_exact(PSEUDO_SEPARATOR, 1)
    # v* per candidate: the best ranked new variant (all of them contain the candidate).
    best = (
        variant_ranking(changed)
        .filter(pl.col(RANK) == 1)
        .with_columns(split.struct.field("field_0").alias("_type"), split.struct.field("field_1").alias(CANDIDATE))
        .select(
            pl.col("_type").alias(c.OBJECT_TYPE),
            CANDIDATE,
            pl.col(d.OBJECTS).alias(d.OBJECTS + "_b"),
            pl.col(FIRST_TIME).alias(FIRST_TIME + "_b"),
            pl.col(d.VARIANT).alias(d.VARIANT + "_b"),
        )
    )
    n_changed = candidates.group_by(c.OBJECT_TYPE, CANDIDATE).agg(pl.len().alias("_changed"))
    ranking = variant_ranking(variants).select(c.OBJECT_TYPE, d.VARIANT, d.OBJECTS, FIRST_TIME)
    totals = ranking.group_by(c.OBJECT_TYPE).agg(pl.col(d.OBJECTS).sum().alias("_total"))
    # Objects of the original ranking before v*: sort v* into the ranking and sum the objects before it.
    merged = (
        pl.concat(
            [
                ranking.with_columns(pl.lit(None, pl.String).alias(CANDIDATE)),
                best.select(
                    c.OBJECT_TYPE,
                    pl.col(d.VARIANT + "_b").alias(d.VARIANT),
                    pl.col(d.OBJECTS + "_b").alias(d.OBJECTS),
                    pl.col(FIRST_TIME + "_b").alias(FIRST_TIME),
                    CANDIDATE,
                ),
            ],
            how="vertical_relaxed",
        )
        .sort([c.OBJECT_TYPE, d.OBJECTS, FIRST_TIME, d.VARIANT], descending=[False, True, False, False])
        .with_columns(
            pl.when(pl.col(CANDIDATE).is_null()).then(pl.col(d.OBJECTS)).otherwise(0).cum_sum().over(c.OBJECT_TYPE).alias("_before")
        )
        .filter(pl.col(CANDIDATE).is_not_null())
        .select(c.OBJECT_TYPE, CANDIDATE, "_before")
    )
    # Variants that lose objects with the candidate: (type, candidate, variant, lost objects).
    affected = (
        candidates.join(variants.select(d.OBJECT, c.OBJECT_TYPE, d.VARIANT), on=[d.OBJECT, c.OBJECT_TYPE])
        .group_by(c.OBJECT_TYPE, CANDIDATE, d.VARIANT)
        .agg(pl.len().alias("_lost"))
        .join(ranking, on=[c.OBJECT_TYPE, d.VARIANT])
        .with_columns((pl.col(d.OBJECTS) - pl.col("_lost")).alias("_left"))
    )
    remaining = affected.filter(pl.col("_left") > 0)
    affected = affected.join(
        _first_times_without(variants, remaining, candidates), on=[c.OBJECT_TYPE, CANDIDATE, d.VARIANT], how="left"
    ).join(best, on=[c.OBJECT_TYPE, CANDIDATE])
    before_old = _ranked_before(d.OBJECTS, FIRST_TIME, d.VARIANT, "_b")
    before_new = (pl.col("_left") > 0) & _ranked_before("_left", "_new_time", d.VARIANT, "_b").fill_null(False)
    corrections = affected.group_by(c.OBJECT_TYPE, CANDIDATE).agg(
        (pl.when(before_new).then(pl.col("_left")).otherwise(0) - pl.when(before_old).then(pl.col(d.OBJECTS)).otherwise(0))
        .sum()
        .alias("_correction"),
        pl.col("_lost").sum().alias("_lost"),
    )
    step = 10.0**EXACT_DECIMALS
    share = (
        best.select(c.OBJECT_TYPE, CANDIDATE)
        .join(merged, on=[c.OBJECT_TYPE, CANDIDATE], how="left")
        .join(corrections, on=[c.OBJECT_TYPE, CANDIDATE], how="left")
        .join(n_changed, on=[c.OBJECT_TYPE, CANDIDATE], how="left")
        .join(totals, on=c.OBJECT_TYPE, how="left")
        .with_columns(pl.col("_before", "_correction", "_lost", "_total").fill_null(0))
        .with_columns(
            (
                (pl.col("_before") + pl.col("_correction")) * 100 / (pl.col("_total") - pl.col("_lost") + pl.col("_changed"))
            ).alias("share")
        )
    )
    return share.select(
        c.OBJECT_TYPE,
        pl.col(CANDIDATE).alias(c.ACTIVITY),
        pl.min_horizontal(pl.col("share").round(6).floor() + 1, pl.lit(100.0)).cast(pl.Float64).alias("needed"),
        pl.min_horizontal(((pl.col("share") * step).round(6).floor() + 1) / step, pl.lit(100.0))
        .round(EXACT_DECIMALS)
        .cast(pl.Float64)
        .alias("needed_exact"),
    ).sort(c.OBJECT_TYPE, c.ACTIVITY)
