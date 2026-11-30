"""Tests of visit mapping sets (`visit_mapping` package) with the strategies S1 to S5 on the extended running
example and the extra traces in data/mapping_example/ (κ_max = 3, V = {T}, W = {B1}): the results of the working
note `claude_notes/visit-mapping-sets.md` (sections 5.2, 6.6) and Nina's target resolutions (4.1).
S6, the mapping metrics and the agreement under vl_V are archived (`tests/archive/test_archive_visit_mapping.py`)."""

from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path

import polars as pl
import pytest

from ocelescope_module_location_based_ocpm.derivation.level_files import MAPPING_SCHEMA
from ocelescope_module_location_based_ocpm.visits.maximal import derive_maximal_visits
from ocelescope_module_location_based_ocpm.visit_mapping.optimal import (
    lexicographic,
    optimal_segmentation,
    segment_cost,
    segment_stats,
    valid_ends,
    weighted,
)
from ocelescope_module_location_based_ocpm.visit_mapping.pipeline import derive_mapping_set
from ocelescope_module_location_based_ocpm.visit_mapping.strategies import (
    DEFAULT_LAMBDA,
    STRATEGIES,
    cost_optimal,
    no_vehicle_absorption,
)
from ocelescope_module_location_based_ocpm.visit_mapping.sweep import later_wins
from ocelescope_module_location_based_ocpm.visit_mapping.traces import split_traces
from ocelescope_module_location_based_ocpm.visits.context import location_context
from ocelescope_module_location_based_ocpm.visits.visit_location import visit_location


DATA = Path(__file__).parents[3] / "data" / "mapping_example"
RELATIONS = pl.read_csv(DATA / "relations.csv", schema=MAPPING_SCHEMA)
EXTRA = pl.read_csv(DATA / "extra_relations.csv", schema=MAPPING_SCHEMA)
CONTEXT = location_context(pl.read_csv(DATA / "locations.csv"))
P = pl.read_csv(DATA / "processing_events.csv")["event"].to_list()
KAPPA = 3
OPTIONS = {
    "location": "loc",
    "agg": CONTEXT.agg,
    "vehicles": CONTEXT.vehicles,
    "kappa": KAPPA,
    "processing": P,
    "storage_units": CONTEXT.storage_units,
}


#: Nina's targets (working note 4.1); s1, b3, b5 keep their maximal visits.
TARGETS = {
    "s1": "(A e1-e3)",
    "b1": "(A e3-e11) (T e13-e14)",
    "b2": "(A e3-e11) (B e12-e15)",
    "b3": "(T e8-e8) (B e10-e14)",
    "b4": "(B e15-e21)",
    "b5": "(⊥ e16-e17)",
    "s2": "(A e22-e26)",
    "b6": "(A e26-e30)",
    "b7": "(A e26-e33) (B e34-e34)",  # option 1; option 2 (A e26-e26) (B e31-e34) is fine too
    "b8": "(A e35-e37) (T e38-e38) (B e39-e41)",
}
B7_OPTION_2 = "(A e26-e26) (B e31-e34)"


def sequences(mapping: pl.DataFrame) -> dict[str, str]:
    """hu -> its visit sequence as text, e.g. "(A e3-e11) (T e13-e14)"."""
    text = pl.format(
        "({} {}-{})", pl.col("high_level").fill_null("⊥"), "first_event", "last_event"
    )
    rows = (
        mapping.sort("hu", "first_position")
        .group_by("hu", maintain_order=True)
        .agg(text.str.join(" "))
    )
    return dict(rows.rows())


def letters(analysis) -> dict[str, str]:
    """hu -> the high-level location of every relation in V_map, e.g. "ATBTA"."""
    expanded = analysis.mapping.join(
        analysis.relations.select("hu", "position"), on="hu"
    ).filter(pl.col("position").is_between("first_position", "last_position"))
    rows = expanded.group_by("hu").agg(
        pl.col("high_level").fill_null("⊥").sort_by("position").str.join("")
    )
    return dict(rows.rows())


@pytest.fixture(scope="module")
def analyses():
    """The five predefined strategies S1 to S5 on the running example, by strategy name."""
    results = (derive_mapping_set(RELATIONS, **OPTIONS, strategy=key) for key in STRATEGIES)
    return {result.strategy: result for result in results}


def by_key(analyses, key: str):
    """The analysis of a strategy key ("S1", ...)."""
    name = STRATEGIES[key]().name
    return analyses[name]


def test_s5_default_equals_s1(analyses):
    """Default λ = 0.5 (Nina, 2026-11-02) gives the same optima as λ = 0, i.e. S1 on the running example."""
    assert DEFAULT_LAMBDA == 0.5
    assert cost_optimal().name == "S5 cost-optimal (λ = 0.5)"
    assert sequences(by_key(analyses, "S5").mapping) == sequences(
        by_key(analyses, "S1").mapping
    )


def test_s1_misses_only_b8(analyses):
    result = sequences(by_key(analyses, "S1").mapping)
    assert {hu for hu in TARGETS if result[hu] != TARGETS[hu]} == {"b8"}
    assert result["b8"] == "(A e35-e40) (B e41-e41)"


def vehicle_trace() -> pl.DataFrame:
    """One handling unit v1 whose vehicle visit (T) has excursions, as the crane visits of htu-20150507 in the steel
    log: T A1 T B1 B1 T T A1 T."""
    locations = ["T", "A1", "T", "B1", "B1", "T", "T", "A1", "T"]
    return pl.DataFrame(
        {
            "event": [f"v{i}" for i in range(1, len(locations) + 1)],
            "hu": "v1",
            "object_type": "sheet",
            "time": [datetime(2026, 1, 1, i) for i in range(1, len(locations) + 1)],
            "activity": "move",
            "is_movement": True,
            "is_transformation": False,
            "loc": locations,
            "ploc": [None, *locations[:-1]],
        },
        schema=MAPPING_SCHEMA,
    )


def test_s4_vehicle_visits_never_absorb():
    """S4 (Nina, 2026-11-29): a vehicle-only visit absorbs no excursion; the base strategy decides the rest.

    v1 = T A1 T B1 B1 T T A1 T (κ = 3, T ∈ V): S1 lets the T visit absorb A1 and B1 B1; S4 (base S1) cuts T before
    every excursion, so A1 and B1 become visits of their own.
    """
    options = {**OPTIONS, "processing": []}
    s1 = sequences(derive_mapping_set(vehicle_trace(), **options, strategy="S1").mapping)["v1"]
    s4 = sequences(derive_mapping_set(vehicle_trace(), **options, strategy="S4").mapping)["v1"]
    s4_s5 = sequences(derive_mapping_set(vehicle_trace(), **options, strategy=no_vehicle_absorption(cost_optimal(0.75))).mapping)["v1"]
    assert s1 == "(T v1-v9)"
    assert s4 == "(T v1-v1) (A v2-v2) (T v3-v3) (B v4-v5) (T v6-v7) (A v8-v8) (T v9-v9)"
    assert s4_s5 == s4  # no other choice is left: every visit of v1 but A and B is a vehicle visit
    # On the mapping example no vehicle visit absorbs anything under S1, so S4 (base S1) is S1 there.
    assert sequences(derive_mapping_set(RELATIONS, **OPTIONS, strategy="S4").mapping) == sequences(
        derive_mapping_set(RELATIONS, **OPTIONS, strategy="S1").mapping
    )


def test_former_s4_later_wins_is_still_a_rule():
    result = sequences(derive_mapping_set(RELATIONS, **OPTIONS, strategy=later_wins).mapping)
    assert result["b1"] == "(A e3-e5) (B e7-e7) (T e8-e14)"
    assert result["b8"] == "(A e35-e35) (B e36-e41)"
    assert result["b7"] == B7_OPTION_2
    assert {hu for hu in TARGETS if result[hu] != TARGETS[hu]} == {"b1", "b7", "b8"}


def test_s3_hits_only_b2_and_s2_none(analyses):
    s3 = sequences(by_key(analyses, "S3").mapping)
    s2 = sequences(by_key(analyses, "S2").mapping)
    changed = {
        "b1",
        "b2",
        "b4",
        "s2",
        "b6",
        "b7",
        "b8",
    }  # the hus with non-disjoint maximal visits
    assert {hu for hu in changed if s3[hu] == TARGETS[hu]} == {"b2"}
    assert {hu for hu in changed if s2[hu] == TARGETS[hu]} == set()
    assert s2["b8"].count("(") == 7


def test_s2_gives_the_uninterrupted_runs(analyses):
    s2 = by_key(analyses, "S2").mapping
    assert not s2["interrupted"].any()
    kappa0 = derive_mapping_set(
        RELATIONS, **{**OPTIONS, "kappa": 0}, strategy="S1"
    ).mapping
    assert sequences(s2) == sequences(kappa0)


@pytest.mark.parametrize(
    ("lam", "misses"),
    [(0.9, {"b8"}), (1.0, {"b8"}), (1.1, {"b6"}), (1.25, {"b6"}), (1.4, {"b6"})],
)
def test_s5_trade_off(lam, misses):
    result = sequences(
        derive_mapping_set(RELATIONS, **OPTIONS, strategy=cost_optimal(lam)).mapping
    )
    assert {
        hu for hu in TARGETS if result[hu] not in (TARGETS[hu], B7_OPTION_2)
    } == misses
    if lam > 1:
        assert result["b6"] == "(A e26-e26) (T e27-e29) (A e30-e30)"


def test_every_result_is_disjoint_and_covering(analyses):
    positions = RELATIONS.group_by("hu").len()
    for analysis in analyses.values():
        mapping = analysis.mapping.sort("hu", "first_position")
        for _, part in mapping.group_by("hu"):
            firsts, lasts = (
                part["first_position"].to_list(),
                part["last_position"].to_list(),
            )
            assert firsts[0] == 1
            assert all(
                last + 1 == first
                for last, first in zip(lasts, firsts[1:], strict=False)
            )
            assert all(
                a != b for a, b in pairwise(part["high_level"].fill_null("⊥").to_list())
            )
        ends = (
            mapping.group_by("hu")
            .agg(pl.col("last_position").max())
            .join(positions, on="hu")
        )
        assert (ends["last_position"] == ends["len"]).all()


def all_segmentations(trace, p=0):
    """Brute force: every segmentation of a trace into valid segments, as lists of (first, last)."""
    if p == len(trace):
        yield []
        return
    for q in valid_ends(trace, p):
        for rest in all_segmentations(trace, q + 1):
            yield [(p, q), *rest]


@pytest.mark.parametrize(
    "strategy",
    [
        cost_optimal(),
        cost_optimal(1.25),
    ],
)
@pytest.mark.parametrize("relations", [RELATIONS, EXTRA], ids=["running", "extra"])
def test_dynamic_programme_finds_the_brute_force_optimum(strategy, relations):
    analysis = derive_mapping_set(relations, **OPTIONS, strategy="S1")
    for trace in split_traces(
        analysis.relations, analysis.maximal_visits, storage_high_levels={"B"}
    ):
        costs = []
        for segmentation in all_segmentations(trace):
            parts = [
                segment_cost(segment_stats(trace, p, q), strategy)
                for p, q in segmentation
            ]
            if all(part is not None for part in parts):
                costs.append(tuple(round(sum(x), 9) for x in zip(*parts, strict=True)))
        _, cost = optimal_segmentation(trace, strategy)
        assert tuple(round(x, 9) for x in cost) == min(costs)


def test_custom_strategy_equals_s5():
    s5 = sequences(derive_mapping_set(RELATIONS, **OPTIONS, strategy="S5").mapping)
    custom = weighted({"n_visits": 1, "n_nonconforming": 0.5})
    assert (
        sequences(derive_mapping_set(RELATIONS, **OPTIONS, strategy=custom).mapping)
        == s5
    )


def test_custom_order_and_direction_change_the_result():
    # without the hard rule and with fewest visits first, b8 is absorbed as in S1
    fewest = lexicographic(["n_visits", "n_nonconforming"])
    result = sequences(
        derive_mapping_set(RELATIONS, **OPTIONS, strategy=fewest).mapping
    )
    assert result["b8"] == "(A e35-e40) (B e41-e41)"
    # preferring short visits (duration_sq minimised) on its own gives the uninterrupted runs
    short = lexicographic([("duration_sq", "min")])
    s2 = sequences(derive_mapping_set(RELATIONS, **OPTIONS, strategy="S2").mapping)
    assert (
        sequences(derive_mapping_set(RELATIONS, **OPTIONS, strategy=short).mapping)
        == s2
    )


def test_custom_local_rule():
    def never_into_vehicles(step):
        """Absorb unless the current visit is at the truck."""
        return step.current.high_level != "T"

    result = sequences(
        derive_mapping_set(RELATIONS, **OPTIONS, strategy=never_into_vehicles).mapping
    )
    assert result["b1"] == TARGETS["b1"]


def test_unknown_strategy_and_criterion():
    with pytest.raises(ValueError, match="Unknown strategy"):
        derive_mapping_set(RELATIONS, **OPTIONS, strategy="S8")
    with pytest.raises(ValueError, match="Unknown strategy"):
        derive_mapping_set(RELATIONS, **OPTIONS, strategy="S6")  # archived
    with pytest.raises(ValueError, match="Unknown criterion"):
        derive_mapping_set(RELATIONS, **OPTIONS, strategy=lexicographic(["n_loops"]))


def test_lazy_input_gives_the_same_mapping():
    eager = derive_mapping_set(RELATIONS, **OPTIONS, strategy="S5")
    lazy = derive_mapping_set(RELATIONS.lazy(), **OPTIONS, strategy="S5")
    assert lazy.mapping.equals(eager.mapping)


def test_mapping_visits_have_the_maximal_visit_columns():
    analysis = derive_mapping_set(RELATIONS, **OPTIONS, strategy="S1")
    assert set(analysis.maximal_visits.columns) - {"kappa"} <= set(
        analysis.mapping.columns
    )
    b1 = analysis.mapping.filter(pl.col("hu") == "b1").row(0, named=True)  # (A e3-e11)
    assert (b1["first_event"], b1["last_event"], b1["exit_event"], b1["interrupted"]) == ("e3", "e11", "e13", True)


def test_save_and_load_mapping(tmp_path):
    from ocelescope_module_location_based_ocpm.visit_mapping.mapping_files import (
        load_mapping,
        save_mapping,
    )

    mapping = derive_mapping_set(RELATIONS, **OPTIONS, strategy="S1").mapping
    path = save_mapping(mapping, tmp_path, 3, KAPPA, "S1")
    assert path.name == "visit_mapping_level_3_kappa_3_S1.csv"
    loaded = load_mapping(tmp_path, 3, KAPPA, "S1")
    assert loaded.select(mapping.columns).equals(
        mapping.select(loaded.columns).select(mapping.columns)
    )


def test_visit_mapping_is_the_hl_of_the_containing_visit(analyses):
    analysis = by_key(analyses, "S1")
    located = visit_location(analysis.relations, analysis.mapping)
    assert located.height == analysis.relations.height
    differs = located.filter(pl.col("vl").ne_missing(pl.col("high_level")))
    # (e8, b1) is on T, inside b1's visit to A
    assert ("b1", "e8", "T", "A") in differs[["hu", "event", "high_level", "vl"]].rows()
    # ⊥ visit: b5 stays at ⊥
    assert located.filter(pl.col("hu") == "b5")["vl"].null_count() == 2


def test_visit_mapping_refuses_non_disjoint_or_non_covering_sets(analyses):
    analysis = by_key(analyses, "S1")
    with pytest.raises(ValueError, match="disjoint"):
        visit_location(analysis.relations, analysis.maximal_visits)
    with pytest.raises(ValueError, match="covering"):
        visit_location(
            analysis.relations, analysis.mapping.filter(pl.col("hu") != "b1")
        )


def test_excursion_duration_splits_two_visits_of_the_running_example():
    """Concept (Deriving Visits, κ = 3, Δ_max = 2 h): m16 (c6 at A, e26-e30) splits into e26 and e30, m4
    (c1 on T, e8-e14) into e8 and e13-e14; all other maximal visits stay (the mapping example still names c1 and c6 b1 and b6)."""
    from datetime import datetime, timedelta

    def visits(**kwargs) -> set[tuple]:
        """The maximal visits as (hu, high-level location, first event, last event); ⊥ as "⊥"."""
        _, table = derive_maximal_visits(
            RELATIONS, agg=CONTEXT.agg, kappa=KAPPA, vehicles=CONTEXT.vehicles, processing=P, **kwargs
        )
        return set(
            table.select("hu", pl.col("high_level").fill_null("⊥"), "first_event", "last_event").rows()
        )

    plain, limited = visits(), visits(max_excursion_duration=timedelta(hours=2))
    assert plain - limited == {("b6", "A", "e26", "e30"), ("b1", "T", "e8", "e14")}
    assert limited - plain == {
        ("b6", "A", "e26", "e26"),
        ("b6", "A", "e30", "e30"),
        ("b1", "T", "e8", "e8"),
        ("b1", "T", "e13", "e14"),
    }
