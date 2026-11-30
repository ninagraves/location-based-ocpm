"""Location graph (`location_graph/`, `location_graph_routes.py`) and the location DFG of the DFG page
(`dfg/location_runs.py`), on the running example with its configuration file and the default visit settings
(ℓ = loc, provided agg, κ_max = 2, S1).

V_map: c1 ⟨A (e3–e11, excursion ⟨e7, e8⟩), T⟩; c2 ⟨A (excursion ⟨e8⟩), B⟩; c3 ⟨T, B⟩; c4 ⟨B⟩; c5 ⟨⊥⟩; s1 ⟨A⟩.
"""

import polars as pl
import pytest
from test_global_settings import context_config, session, state

from ocelescope_module_location_based_ocpm import configuration_routes as routes
from ocelescope_module_location_based_ocpm import dfg_routes, visit_jobs
from ocelescope_module_location_based_ocpm import location_graph_routes as lg
from ocelescope_module_location_based_ocpm.dfg.graph import (
    DfgRequest,
    directly_follows_graph,
)
from ocelescope_module_location_based_ocpm.dfg.location_runs import (
    location_frames,
    location_runs,
)
from ocelescope_module_location_based_ocpm.global_settings import SettingsUpdate
from ocelescope_module_location_based_ocpm.location_graph.profile import (
    entries_and_exits,
    excursion_targets,
    excursion_times,
    location_profile,
    occupancy,
    top_variants,
    trace_lengths,
    visits_at,
)
from ocelescope_module_location_based_ocpm.location_graph.sequences import (
    location_graph_frames,
    visit_location_sequences,
)
from ocelescope_module_location_based_ocpm.location_graph.visit_dfg import (
    visit_relations_at,
)
from ocelescope_module_location_based_ocpm.settings_routes import update_settings


@pytest.fixture
def applied(ocel, session, state, context_config, tmp_path, monkeypatch):
    """The running example with its configuration applied and the visits computed."""
    monkeypatch.setattr(visit_jobs, "STORE_DIR", tmp_path)
    routes.apply_config("log", context_config, ocel, session, state)
    derivation = routes.current_derivation("log", ocel, session, state)
    return derivation, visit_jobs.current_visits(state, "log")


def sequence(steps: pl.DataFrame, hu: str) -> list[str]:
    """The visit-location sequence of one handling unit."""
    return steps.filter(pl.col("hu") == hu)["node"].to_list()


def test_visit_location_sequences(applied):
    _, results = applied
    visits, relations = results.resolved.visits, results.mapping.relations
    drop = visit_location_sequences(visits, relations, "drop")
    assert sequence(drop.steps, "c1") == ["A", "T"] and sequence(drop.steps, "c2") == ["A", "B"]
    assert "c5" in drop.dropped and sequence(drop.steps, "c5") == []
    assert sequence(visit_location_sequences(visits, relations, "bottom").steps, "c5") == ["⊥"]
    project = visit_location_sequences(visits, relations, "project")
    assert sequence(project.steps, "c5") == [] and project.dropped == ["c5"]


def test_location_graph_arcs(applied):
    _, results = applied
    frames = location_graph_frames(visit_location_sequences(results.resolved.visits, results.mapping.relations))
    graph = directly_follows_graph(frames, None, activities=None, stay=False)
    arcs = {(a.object_type, a.source, a.target) for a in graph.arcs}
    assert ("coil", "A", "T") in arcs and ("coil", None, "A") in arcs


def test_visit_dfg_removes_excursions_and_the_return(applied):
    _, results = applied
    without = visit_relations_at(results.resolved, "A", include_excursions=False)
    with_ = visit_relations_at(results.resolved, "A", include_excursions=True)
    c1 = lambda rows: rows.filter(pl.col("hu") == "c1")["event"].to_list()
    assert c1(with_) == ["e3", "e4", "e5", "e7", "e8", "e9", "e11"]
    assert c1(without) == ["e3", "e4", "e5", "e11"]  # e7, e8 excursion; e9 moved it back
    assert set(without["visit_object"]) == {"c1 · v1", "c2 · v1", "s1 · v1"}


def test_location_profile_data(applied):
    _, results = applied
    assert visits_at(results.resolved, "A").height == 3
    targets = excursion_targets(results.resolved, "A", vehicles={"T"})
    everything = dict(targets.filter(pl.col("variant") == "all").select("target", "excursions").iter_rows())
    assert everything == {"T": 2, "B": 1}
    assert targets.filter(pl.col("variant") == "without vehicles")["target"].to_list() == ["B"]
    flows = entries_and_exits(results.resolved, "A")
    assert dict(flows.filter(pl.col("direction") == "to").select("location", "visits").iter_rows()) == {"T": 1, "B": 1, "■ end of trace": 1}
    times = excursion_times(results.resolved, results.mapping.relations, "A")
    assert times.filter(pl.col("hu") == "c1")["seconds"].to_list() == [2 * 3600.0]  # e7 at 7:00, back with e9 at 9:00
    assert occupancy(visits_at(results.resolved, "A"))["present"].max() >= 1
    numbers, charts = location_profile(results.resolved, results.mapping.relations, "A", {"T"})
    assert numbers["n_visits"] == 3 and numbers["n_excursions"] == 2 and len(charts) == 12
    variants = top_variants(results.resolved, results.mapping.relations, "A")
    assert sorted(variants["variant"].to_list()) == ["A", "A → B", "A → T"] and variants["handling_units"].sum() == 3
    lengths = trace_lengths(results.resolved, results.mapping.relations, "A")
    assert lengths["hu"].to_list() == ["c1", "c2", "s1"] and lengths["n_visits_here"].to_list() == [1, 1, 1]
    durations = dict((i, f) for i, _, _, f in charts)["durations"]
    menu = durations.layout.updatemenus[0]
    assert [b.label.removeprefix("colour by: ") for b in menu.buttons] == ["nothing", "object type", "excursions", "vehicle-only", "processing"]
    assert sum(durations.data[i].visible for i in range(len(durations.data))) == 1  # only "nothing" visible at first


def test_routes(applied, ocel, state):
    derivation, _ = applied
    graph = lg.get_location_graph("log", derivation, state, lg.LocationGraphRequest())
    assert {a.activity for a in graph.activities} <= {"A", "B", "T"} and graph.dropped_handling_units == 1
    bottom = lg.get_location_graph("log", derivation, state, lg.LocationGraphRequest(unlocated="bottom", variant_threshold=100, activities={"coil": ["A", "B", "T", "⊥"]}))
    assert "⊥" in {a.activity for a in bottom.activities}
    visits = lg.get_visit_dfg("log", ocel, derivation, state, lg.VisitDfgRequest(high_level="A", variant_threshold=100, excluded_categories=[]))
    assert visits.visits == 3 and visits.activities
    profile = lg.get_location_profile("log", derivation, state, lg.LocationProfileRequest(high_level="A"))
    assert profile.key_numbers.n_visits == 3 and all(chart.figure["data"] for chart in profile.charts)


def test_location_runs_dfg(applied, ocel, session, state):
    derivation, _ = applied
    runs = location_runs(derivation.relations, derivation.loc)
    assert runs.filter(pl.col("hu") == "c1")["location"].to_list() == ["A1", "A2", "B1", "T", "A2", "T"]
    request = DfgRequest(nodes="locations", variant_threshold=100)
    graph = dfg_routes.get_directly_follows_graph("log", ocel, derivation, state, request)
    assert {a.activity for a in graph.activities} <= {"A1", "A2", "B1", "T", "⊥"}
    assert {a.object_type for a in graph.object_types if a.selected} == {"coil", "slab"}
    high_runs = location_runs(derivation.relations, dfg_routes.node_location(derivation, "high_level_locations"))
    assert high_runs.filter(pl.col("hu") == "c1")["location"].to_list() == ["A", "B", "T", "A", "T"]
    high_request = request.model_copy(update={"nodes": "high_level_locations"})
    high = dfg_routes.get_directly_follows_graph("log", ocel, derivation, state, high_request)
    assert {a.activity for a in high.activities} <= {"A", "B", "T", "⊥"}
    # The settings bar's Locations switch does not change the location DFG (the page chooses ℓ).
    update_settings("log", SettingsUpdate(location_mode="high"), ocel, session, state)
    derivation = routes.current_derivation("log", ocel, session, state)
    low = dfg_routes.get_directly_follows_graph("log", ocel, derivation, state, request)
    assert {a.activity for a in low.activities} <= {"A1", "A2", "B1", "T", "⊥"}
    assert dfg_routes.node_location(derivation, "activities") == derivation.loc
    frames = location_frames(runs, derivation.relations.select(pl.col("hu").alias("object"), "object_type").unique())
    assert frames.categories is None and frames.events.height == runs.height


def test_location_nodes_have_kinds_defaults_and_statistics(applied, ocel, state):
    """Nina, 2026-11-29: the location list shows vehicle-only / processing / transforming badges, the default
    selection leaves vehicle-only locations out and prefers processing and transforming ones, and every location node
    has statistics (median duration, events, shifts)."""
    derivation, _ = applied
    runs = dfg_routes.get_directly_follows_graph("log", ocel, derivation, state, DfgRequest(nodes="locations"))
    badges = {o.activity: o.categories for o in runs.activity_options}
    assert badges["T"].get("vehicle_only") and not badges["A1"].get("vehicle_only")
    assert badges["A1"].get("processing") and badges["A1"].get("transformation")
    assert "T" not in {a.activity for a in runs.activities}  # vehicle-only: not preselected
    stats = {s.activity: s for s in runs.node_stats}
    assert stats["T"].vehicle_share == 1 and stats["A1"].median_events == 2 and stats["A1"].median_internal_shifts is None
    visits = lg.get_location_graph("log", derivation, state, lg.LocationGraphRequest(variant_threshold=100))
    by_node = {s.activity: s for s in visits.node_stats}
    assert by_node["A"].occurrences == 3 and by_node["A"].median_internal_shifts is not None
    assert by_node["T"].vehicle_share == 1
    assert "T" not in {a.activity for a in visits.activities}


def test_visit_dfg_switch_circles_and_external_shares(applied, ocel, state):
    """Nina, 2026-11-29: the DFG of the visits to A can show low-level locations instead of activities, other object
    types appear as circles, and with excursions every node has its share of relations outside A."""
    derivation, _ = applied
    request = lg.VisitDfgRequest(high_level="A", variant_threshold=100, excluded_categories=[], include_excursions=True)
    activities = lg.get_visit_dfg("log", ocel, derivation, state, request)
    shares = {s.activity: s.external_share for s in activities.node_stats}
    assert shares["roll"] == 0 and max(shares.values()) > 0  # e7 / e8 (to B, onto T) lie outside A
    locations = lg.get_visit_dfg("log", ocel, derivation, state, request.model_copy(update={"nodes": "locations"}))
    nodes = {s.activity: s.external_share for s in locations.node_stats}
    assert nodes["A1"] == 0 and nodes["B1"] == 1 and nodes["T"] == 1
    assert {a.activity for a in locations.activity_options} <= {"A1", "A2", "B1", "T", "⊥"}


def test_example_visits(applied, ocel, state):
    """A: 3 visits, 3 variants (c1, c2, s1 differ); locations view without visit bars; activities view without the
    row's own handling unit among the other objects; all locations: the variants of every location add up to all visits."""
    derivation, _ = applied
    located = lg.get_example_visits("log", ocel, derivation, state, lg.ExampleVisitsRequest(high_level="A"))
    assert located.n_visits == 3 and located.n_variants == 3 and len(located.variants) == 3
    assert {r.visit_object for r in located.variants} == {"c1 · v1", "c2 · v1", "s1 · v1"}
    assert located.variants[0].label.startswith("#1 · 1 visit (33 %)")
    hovers = " ".join(str(tr.get("hovertext") or tr.get("customdata") or "") for tr in located.figure["data"])
    assert "e7" in hovers and "e13" not in hovers  # the excursion is in the visit trace, the later visit to T not
    assert not any((tr.get("name") or "").startswith("resolved") for tr in located.figure["data"])  # no visit bars
    chevrons = lg.get_example_visits(
        "log", ocel, derivation, state, lg.ExampleVisitsRequest(high_level="A", view="activities", variants=1)
    )
    assert chevrons.figure is None and len(chevrons.traces) == 1
    row = chevrons.traces[0]
    own = {"c1 · v1": "c1", "c2 · v1": "c2", "s1 · v1": "s1"}[row.subtitle]
    assert all(o.object != own for e in row.events for o in e.objects)
    roll = next(e for e in row.events if e.activity == "roll")
    assert {o.object for o in roll.objects} >= ({"s1", "c1", "c2"} - {own})
    everywhere = lg.get_example_visits("log", ocel, derivation, state, lg.ExampleVisitsRequest(all_locations=True, variants=20))
    assert everywhere.n_visits == sum(r.count for r in everywhere.variants)
    assert {r.high_level for r in everywhere.variants} >= {"A", "B", "T"}


def test_visit_overview(applied, state):
    from ocelescope_module_location_based_ocpm import visit_routes

    derivation, _ = applied
    overview = visit_routes.get_visit_overview("log", derivation, state)
    rows = {r.location: r for r in overview.locations}
    assert rows["A"].visits == 3 and rows["⊥"].visits == 1
    assert overview.key_numbers.n_visits == sum(r.visits for r in overview.locations)
    assert overview.key_numbers.n_unlocated == 1 and overview.key_numbers.n_maximal >= overview.key_numbers.n_visits - 1
    assert [ch.id for ch in overview.charts] == ["locations", "durations", "events", "per_hu", "maximal"]
