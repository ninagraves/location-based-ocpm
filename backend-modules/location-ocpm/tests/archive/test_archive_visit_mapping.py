"""Archived parts of the visit mapping (`archive/visit_mapping/`, `archive/visits/visit_agreement.py`): S6
(integrating domain knowledge), the evaluation metrics of mapping sets, the comparison of strategies and the
agreement under vl_V, on the extended running example and the extra traces in data/mapping_example/
(κ_max = 3, V = {T}, W = {B1}); values of the working note `claude_notes/visit-mapping-sets.md` (sections 6.6,
6.8, 7.3) and Nina's target resolutions (4.1)."""

from datetime import timedelta
from pathlib import Path

import polars as pl
import pytest

from ocelescope_module_location_based_ocpm.archive.visit_mapping.metrics import (
    DIRECTION_TEXT,
    METRIC_DIRECTIONS,
    METRIC_LABELS,
    mapping_metrics,
    metric_lines,
)
from ocelescope_module_location_based_ocpm.archive.visit_mapping.pipeline import (
    compare_strategies,
    mapping_set_metrics,
)
from ocelescope_module_location_based_ocpm.archive.visit_mapping.strategies import domain_knowledge
from ocelescope_module_location_based_ocpm.archive.visits.visit_agreement import (
    AGREEING_HIGH_LEVEL,
    GAINED,
    LOST,
    changed_events,
)
from ocelescope_module_location_based_ocpm.derivation.level_files import MAPPING_SCHEMA
from ocelescope_module_location_based_ocpm.visit_mapping.optimal import (
    lexicographic,
    optimal_segmentation,
    segment_cost,
    segment_stats,
    valid_ends,
)
from ocelescope_module_location_based_ocpm.visit_mapping.pipeline import derive_mapping_set
from ocelescope_module_location_based_ocpm.visit_mapping.strategies import STRATEGIES, LocalStrategy
from ocelescope_module_location_based_ocpm.visit_mapping.sweep import later_wins
from ocelescope_module_location_based_ocpm.visit_mapping.traces import split_traces
from ocelescope_module_location_based_ocpm.visits.context import location_context
from ocelescope_module_location_based_ocpm.visits.visit_location import visit_location


DATA = Path(__file__).parents[4] / "data" / "mapping_example"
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
    """S1 to S5 and the archived S6 on the running example, by strategy name."""
    return compare_strategies(RELATIONS, **OPTIONS)[1]


#: S4 as archived ("later wins"); the key S4 means "no vehicle absorption" since 2026-11-29.
ARCHIVED_S4 = LocalStrategy(later_wins, "S4 later wins")


def archived(key: str):
    """The strategy a key meant when the metrics were archived."""
    return ARCHIVED_S4 if key == "S4" else key


def by_key(analyses, key: str):
    """The analysis of a strategy key ("S1", ..., "S6")."""
    name = domain_knowledge().name if key == "S6" else ARCHIVED_S4.name if key == "S4" else STRATEGIES[key]().name
    return analyses[name]


def metrics_of(analysis, trivial_excludes_connecting: bool = True):
    """The archived metrics of a mapping set of the running example."""
    return mapping_set_metrics(analysis, CONTEXT.vehicles, P, trivial_excludes_connecting=trivial_excludes_connecting)


def test_s6_hits_all_targets(analyses):
    # the storage tie-break (default) takes option 2 of b7: the stay at B, which has the storage unit B1
    assert sequences(by_key(analyses, "S6").mapping) == {**TARGETS, "b7": B7_OPTION_2}


def test_s6_without_storage_tie_break_takes_the_longer_visit():
    result = derive_mapping_set(
        RELATIONS, **OPTIONS, strategy=domain_knowledge(storage_tie_break=False)
    )
    assert sequences(result.mapping) == TARGETS
    extra = derive_mapping_set(
        EXTRA, **OPTIONS, strategy=domain_knowledge(storage_tie_break=False)
    )
    assert letters(extra)["x2"] == "AAAAAB"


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
        domain_knowledge(),
        domain_knowledge(storage_tie_break=False),
    ],
)
@pytest.mark.parametrize("relations", [RELATIONS, EXTRA], ids=["running", "extra"])
def test_dynamic_programme_finds_the_brute_force_optimum_for_s6(strategy, relations):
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


def test_s6_on_the_extra_traces():
    result = letters(derive_mapping_set(EXTRA, **OPTIONS, strategy=domain_knowledge()))
    assert (
        result
        == {
            "x1": "ATBTA",
            "x2": "ABBBBB",  # a tie up to criterion 4; the storage tie-break gives Nina's lean (working note 6.6)
            "x3": "AAATBB",
            "x4": "AAABB",
            "x5": "AAAATB",
            "y1": "AAABB",
            "y2": "ABBB",
            "y3": "AAAAAB",
            "y4": "ABBBBB",
            "y5": "AAAAATB",  # (A g22-g26) (T g27) (B g28), working note 6.8
        }
    )


def test_custom_strategy_equals_s6():
    s6 = sequences(derive_mapping_set(RELATIONS, **OPTIONS, strategy=domain_knowledge()).mapping)
    custom = lexicographic(
        [
            "n_conforming_processing",
            "n_stays",
            "n_nonconforming",
            "n_vehicle_visits",
            "n_storage_stay_relations",
            "duration_sq",
        ],
        no_sacrifice_to_vehicles=True,
    )
    assert (
        sequences(derive_mapping_set(RELATIONS, **OPTIONS, strategy=custom).mapping)
        == s6
    )


#: Pooled metrics of the working note 7.3 and Nina's concept note, "Evaluating mapping sets" (S6 without the storage tie-break; trivial =
#: one relation without processing, connecting visits included).
METRICS = {
    "S1": (15, 13, 0, 3, 2, 0, 0, 2, 3.6, 3, 4, 4, 39),
    "S6": (16, 13, 0, 3, 3, 0, 1, 3, 3.375, 3, 3.75, 3, 40),
    "S2": (39, 13, 12, 24, 9, 0, 6, 9, 54 / 39, 1, 60 / 39, 1, 54),
}


@pytest.mark.parametrize("key", list(METRICS))
def test_pooled_metrics(key):
    strategy = domain_knowledge(storage_tie_break=False) if key == "S6" else key
    analysis = derive_mapping_set(RELATIONS, **OPTIONS, strategy=strategy)
    m = metrics_of(analysis, trivial_excludes_connecting=False).pooled.row(0, named=True)
    (
        n_vis,
        n_proc,
        loops,
        trivial,
        veh,
        trans,
        conn,
        veh_like,
        mean_rel,
        med_rel,
        mean_d,
        med_d,
        conf,
    ) = METRICS[key]
    assert (m["n_visits"], m["n_conforming_processing"], m["n_located_processing"]) == (
        n_vis,
        n_proc,
        13,
    )
    assert (
        m["n_loops"],
        m["n_trivial_without_processing"],
        m["n_vehicle_visits"],
        m["n_transferring_visits"],
    ) == (loops, trivial, veh, trans)
    assert m["n_connecting"] == conn
    assert m["p_conn"] == pytest.approx(conn / veh_like)
    assert m["mean_relations"] == pytest.approx(mean_rel)
    assert m["median_relations"] == med_rel
    assert m["mean_duration"].total_seconds() / 3600 == pytest.approx(mean_d)
    assert m["median_duration"] == timedelta(hours=med_d)
    assert (m["n_conforming"], m["n_relations"]) == (conf, 54)
    assert m["p_proc"] == 1.0


def test_trivial_options():
    analysis = derive_mapping_set(
        RELATIONS, **OPTIONS, strategy=domain_knowledge(storage_tie_break=False)
    )
    # default: |σ| = 1 (concept note, "Properties"), connecting visits excluded: (T e8) of b3 and (B e34) of b7, not the
    # connecting (T e38) of b8
    trivial = metrics_of(analysis).visits.filter("is_trivial")
    assert sorted(trivial["hu"].to_list()) == ["b3", "b7"]
    with_connecting = mapping_metrics(
        analysis.relations,
        analysis.mapping,
        CONTEXT.vehicles,
        P,
        trivial_excludes_connecting=False,
    )
    assert with_connecting.pooled["n_trivial"].item() == 3
    # S2: 28 with |σ| = 1, 24 of them without processing at their hl (both with connecting visits)
    s2 = derive_mapping_set(RELATIONS, **OPTIONS, strategy="S2")
    pooled = mapping_metrics(
        s2.relations, s2.mapping, CONTEXT.vehicles, P, trivial_excludes_connecting=False
    ).pooled
    assert (
        pooled["n_trivial"].item(),
        pooled["n_trivial_without_processing"].item(),
    ) == (28, 24)


def test_trivial_counts_with_sigma_one():
    # values of the concept thread (|σ| = 1, connecting included): S1 3, S2 28, S3 27, S4 4, S5 (λ = 0.5) 3
    expected = {"S1": 3, "S2": 28, "S3": 27, "S4": 4, "S5": 3}
    for key, n in expected.items():
        analysis = derive_mapping_set(RELATIONS, **OPTIONS, strategy=archived(key))
        assert metrics_of(analysis, False).pooled["n_trivial"].item() == n, key


def test_both_trivial_metrics_with_defaults():
    """Nina's note (2026-11-02): N^ν_triv and N^ν_{triv,np}, connecting visits excluded, S6 with the storage tie-break."""
    expected = {
        "S1": (3, 3),
        "S2": (22, 18),
        "S3": (21, 17),
        "S4": (4, 2),
        "S5": (3, 3),
        "S6": (2, 1),
    }
    table, _ = compare_strategies(RELATIONS, **OPTIONS)
    got = {
        row["strategy"].split()[0]: (
            row["n_trivial"],
            row["n_trivial_without_processing"],
        )
        for row in table.iter_rows(named=True)
    }
    assert got == expected


def test_metrics_for_one_handling_unit_from_events():
    analysis = derive_mapping_set(RELATIONS, **OPTIONS, strategy=domain_knowledge())
    hand = pl.DataFrame(
        {
            "hu": ["b8"] * 3,
            "high_level": ["A", "T", "B"],
            "first_event": ["e35", "e38", "e39"],
            "last_event": ["e37", "e38", "e41"],
        }
    )
    m = mapping_metrics(analysis.relations, hand, CONTEXT.vehicles, P)
    assert m.per_hu["hu"].to_list() == ["b8"]
    row = m.pooled.row(0, named=True)
    assert (
        row["n_visits"],
        row["n_connecting"],
        row["n_vehicle_visits"],
        row["n_conforming"],
    ) == (3, 1, 1, 5)
    assert m.visits["kind"].to_list() == ["stay", "vehicle visit", "stay"]
    several = mapping_metrics(
        analysis.relations,
        analysis.mapping,
        CONTEXT.vehicles,
        P,
        handling_units=["b1", "b8"],
    )
    assert several.per_hu["hu"].to_list() == ["b1", "b8"]
    assert several.pooled["n_visits"].item() == 5


def test_lazy_input_gives_the_same_metrics():
    eager = derive_mapping_set(RELATIONS, **OPTIONS, strategy=domain_knowledge())
    lazy = derive_mapping_set(RELATIONS.lazy(), **OPTIONS, strategy=domain_knowledge())
    assert lazy.mapping.equals(eager.mapping)
    assert metrics_of(lazy).pooled.equals(metrics_of(eager).pooled)


def test_share_of_vehicle_relations_on_the_way():
    # Nina 2026-11-02: relations at vehicles in vehicle or transferring visits / all relations at vehicles
    expected = {"S1": 3, "S2": 10, "S3": 9, "S4": 4, "S5": 3}
    for key, n in expected.items():
        pooled = metrics_of(derive_mapping_set(
            RELATIONS, **OPTIONS, strategy=archived(key)
        )).pooled.row(0, named=True)
        assert (
            pooled["n_vehicle_relations_on_the_way"],
            pooled["n_vehicle_relations"],
        ) == (n, 10), key
        assert pooled["p_vehicle_relations"] == pytest.approx(n / 10)
    for strategy in (domain_knowledge(), domain_knowledge(storage_tie_break=False)):
        pooled = metrics_of(derive_mapping_set(
            RELATIONS, **OPTIONS, strategy=strategy
        )).pooled
        assert pooled["n_vehicle_relations_on_the_way"].item() == 4


def test_metric_labels_follow_the_notation():
    """N for counts, p for shares, entity as superscript, description as subscript (Nina, 2026-11-02)."""
    from ocelescope_module_location_based_ocpm.archive.visit_mapping.metrics import (
        metric_lines,
        trace_metric_lines,
    )

    analysis = derive_mapping_set(RELATIONS, **OPTIONS, strategy=domain_knowledge())
    texts = [text for text, _ in metric_lines(metrics_of(analysis).pooled)]
    assert texts[0] == "N<sup>ν</sup> = 16"
    assert any(t.startswith("p<sup>r</sup><sub>veh</sub> = ") for t in texts)
    keys = ["n_trivial_without_processing"]
    lines = trace_metric_lines(metrics_of(analysis).per_hu, keys=keys)
    assert lines["b8"][0][0].startswith("N<sup>ν</sup><sub>triv,np</sub> = ")


#: Agreement under vl_V per strategy (Nina, 2026-11-02): (n_agreeing, lost events, gained events); |E| = 41,
#: under the high-level locations 40 events agree (only e14 does not).
AGREEMENT = {
    "S1": (39, {"e8"}, set()),
    "S2": (40, set(), set()),
    "S3": (39, {"e8"}, set()),
    "S4": (37, {"e8", "e9", "e11"}, set()),
    "S5": (39, {"e8"}, set()),
    "S6": (39, {"e8"}, set()),
}


@pytest.mark.parametrize("key", AGREEMENT)
def test_agreement_under_the_visit_mapping(analyses, key):
    n_agreeing, lost, gained = AGREEMENT[key]
    metrics = metrics_of(by_key(analyses, key))
    row = metrics.pooled.row(0, named=True)
    assert (row["n_events"], row["n_agreeing"]) == (41, n_agreeing)
    assert row["p_agr"] == pytest.approx(n_agreeing / 41)
    assert (row["n_agr_lost"], row["n_agr_gain"]) == (len(lost), len(gained))
    assert set(changed_events(metrics.events, LOST)) == lost
    assert set(changed_events(metrics.events, GAINED)) == gained
    assert metrics.events.filter(~pl.col(AGREEING_HIGH_LEVEL))["event"].to_list() == [
        "e14"
    ]


def test_visit_mapping_differs_exactly_at_the_non_conforming_relations(analyses):
    analysis = by_key(analyses, "S6")
    located = visit_location(analysis.relations, analysis.mapping)
    differs = located.filter(pl.col("vl").ne_missing(pl.col("high_level")))
    row = metrics_of(analysis).pooled.row(0, named=True)
    assert differs.height == row["n_relations"] - row["n_conforming"]


def test_metrics_are_null_for_non_covering_sets(analyses):
    analysis = by_key(analyses, "S6")
    partial = mapping_metrics(
        analysis.relations,
        analysis.mapping.filter(pl.col("hu") != "b1"),
        handling_units=["b1", "b2"],
    )
    assert partial.events is None and partial.pooled["p_agr"].item() is None


def test_every_metric_has_a_direction_in_its_hover(analyses):
    lines = metric_lines(metrics_of(by_key(analyses, "S6")).pooled, tuple(METRIC_LABELS))
    assert set(METRIC_DIRECTIONS) == set(METRIC_LABELS)
    assert all(
        DIRECTION_TEXT[METRIC_DIRECTIONS[k]] in hover
        for k, (_, hover) in zip(METRIC_LABELS, lines)
    )
    assert dict(lines)["p<sup>e</sup><sub>agr</sub> = 39/41"].endswith(
        "better: ↑ (higher)"
    )
