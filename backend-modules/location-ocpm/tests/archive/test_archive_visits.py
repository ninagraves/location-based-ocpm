"""Archived visit results (`archive/visits/`) on the running example (data/mapping_example/, κ_max = 3,
V = {T}, W = {B1}), as before they were archived."""

from datetime import timedelta
from pathlib import Path

import polars as pl
import pytest

from ocelescope_module_location_based_ocpm.archive.visit_mapping.strategies import domain_knowledge
from ocelescope_module_location_based_ocpm.archive.visits.pipeline import archived_visit_results
from ocelescope_module_location_based_ocpm.archive.visits.visit_agreement import agreement_changes, agreement_metrics
from ocelescope_module_location_based_ocpm.derivation.level_files import MAPPING_SCHEMA
from ocelescope_module_location_based_ocpm.visit_mapping.pipeline import analyse_mapping, derive_mapping_set
from ocelescope_module_location_based_ocpm.visits.context import location_context
from ocelescope_module_location_based_ocpm.visits.pipeline import VisitAnalysis, analyse_visits

DATA = Path(__file__).parents[4] / "data" / "mapping_example"
RELATIONS = pl.read_csv(DATA / "relations.csv", schema=MAPPING_SCHEMA)
CONTEXT = location_context(pl.read_csv(DATA / "locations.csv"))
P = pl.read_csv(DATA / "processing_events.csv")["event"].to_list()


@pytest.fixture(scope="module")
def vmax() -> VisitAnalysis:
    """V_max of the running example, κ_max = 3."""
    return analyse_visits(
        RELATIONS, "loc", CONTEXT.agg, CONTEXT.vehicles, 3, P, storage_units=CONTEXT.storage_units
    )


@pytest.fixture(scope="module")
def archived(vmax):
    """The archived results of V_max."""
    return archived_visit_results(vmax)


def visit_id(analysis: VisitAnalysis, hu: str, high_level: str | None, first: str, last: str) -> int:
    """The id of the visit (hu, high_level, first..last)."""
    row = analysis.visits.filter(
        (pl.col("hu") == hu)
        & (pl.col("high_level") == high_level)
        & (pl.col("first_event") == first)
        & (pl.col("last_event") == last)
    )
    return row["visit_id"].item()


def test_set_metrics_of_vmax(archived):
    m = archived.set_metrics.row(0, named=True)
    assert (m["n_visits"], m["n_relations"], m["p_cov"]) == (24, 54, 1.0)
    assert (m["n_interrupted"], m["p_int"]) == (12, 0.5)
    assert (m["n_contained"], m["n_overlapping"]) == (9, 6)
    assert (m["n_disjoint_hus"], m["n_hus"], m["p_dis"]) == (3, 10, 0.3)
    assert m["n_in_several_visits"] == m["n_nonconforming"] == 21
    assert m["n_overlapping_relations"] == 11
    assert m["p_overlap"] == pytest.approx(11 / 54)


def test_time_inside_and_outside_add_up(archived):
    inside = archived.overview.select("time_inside", "time_outside", "duration")
    assert (inside["time_inside"] + inside["time_outside"] == inside["duration"]).all()


def test_time_outside_and_transfer_targets(vmax, archived):
    m16 = visit_id(vmax, "b6", "A", "e26", "e30")
    row = archived.overview.filter(pl.col("visit_id") == m16).row(0, named=True)
    # external shift via ⟨e27, e28, e29⟩: time(e30) - time(e27) = 3 h outside A
    assert row["time_outside"] == timedelta(hours=3)
    assert row["external_shift_n_transfers"] == 1
    assert row["external_shift_duration_total"] == timedelta(hours=3)
    targets = archived.transfer_targets.filter(pl.col("visit_id") == m16)
    assert dict(targets.select("target", "relations_total").rows()) == {"B": 1, "T": 2}
    m5 = visit_id(vmax, "b2", "A", "e3", "e11")
    t = archived.transfer_targets.filter(pl.col("visit_id") == m5).row(0, named=True)
    assert (t["category"], t["target"], t["time_total"]) == ("vehicle shift", "T", timedelta(hours=1))


def test_four_categories(vmax, archived):
    """The old categories of m5 = (b2, A, e3-e11): stay, direct, vehicle shift via T, stay; with DD-S1 the
    trip on T (outside A) is external."""
    m5 = visit_id(vmax, "b2", "A", "e3", "e11")
    old = archived.transfers.filter(pl.col("visit_id") == m5)["category"].to_list()
    assert old == ["stay", "direct shift", "vehicle shift", "stay"]
    dd_s1 = archived_visit_results(vmax, vehicles_outside_external=True).transfers
    assert dd_s1.filter(pl.col("visit_id") == m5)["category"].to_list() == [
        "stay", "direct shift", "external shift", "stay"
    ]


def test_processing_statistics(vmax, archived):
    stats = archived.processing_statistics
    waits = vmax.waiting.waiting_times
    assert stats["n_operations"].sum() == waits.height
    assert stats["waiting_total"].sum() == waits["piece_duration"].sum()


def test_set_metrics_of_a_mapping_set():
    mapping = derive_mapping_set(
        RELATIONS, "loc", CONTEXT.agg, CONTEXT.vehicles, 3, P, domain_knowledge(), CONTEXT.storage_units
    )
    analysis = analyse_mapping(mapping, "loc", CONTEXT.vehicles, P, CONTEXT.storage_units)
    archived = archived_visit_results(analysis)
    m = archived.set_metrics.row(0, named=True)
    assert (m["n_visits"], m["p_cov"], m["p_dis"], m["n_in_several_visits"]) == (16, 1.0, 1.0, 0)
    assert archived.overview.height == 16
    # the agreement under the visit mapping vl_V (only defined for disjoint and covering sets)
    agreement = agreement_metrics(agreement_changes(analysis.relations, analysis.visits)).row(0, named=True)
    assert (agreement["n_events"], agreement["n_agreeing"], agreement["n_agr_lost"]) == (41, 39, 1)
    with pytest.raises(ValueError, match="disjoint"):
        agreement_changes(analysis.relations, analysis.visits.vstack(analysis.visits.head(1)))
