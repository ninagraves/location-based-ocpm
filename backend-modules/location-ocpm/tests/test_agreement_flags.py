"""Agreement, locatedness and flags against the concept's running example."""

import polars as pl

from conftest import example_config, expected
from ocelescope_module_location_based_ocpm.derivation.locatedness import hu_locatedness
from ocelescope_module_location_based_ocpm.derivation.pipeline import derive


def test_agreement_examples(derivation):
    for row in expected("agreement").iter_rows(named=True):
        actual = derivation.event_locations[int(row["level"])].filter(pl.col("event") == row["event"]).row(0, named=True)
        assert actual["located"] == row["located"], row
        assert actual["agreeing"] == (row["agreement"] == "agreeing"), row
        assert actual["eloc"] == row["eloc"], row


def test_events_without_handling_units_are_unlocated(derivation):
    assert derivation.event_locations[3].height == 17


def test_hu_locatedness_level_3(derivation):
    located = dict(hu_locatedness(derivation.relations, "loc^3").select("hu", "located").iter_rows())
    assert located == {
        "s1": "fully located", "c1": "fully located", "c2": "fully located",
        "c3": "fully located", "c4": "fully located", "c5": "unlocated",
    }


def test_flags_level_3(derivation):
    """F1-F4 and F5a, F5b (G-AS3) of the running example at Level 3."""
    flags = derivation.flags
    want = expected("flags")
    ids = lambda flag: want.filter(pl.col("flag") == flag)["id"].to_list()
    assert flags.f1.to_list() == ids("F1")
    assert flags.f2.to_list() == ids("F2")
    assert flags.f3.to_list() == ids("F3")
    assert flags.f4.to_list() == ids("F4")
    relations = [f"({event}, {hu})" for hu, event in flags.f5a.select("hu", "event").iter_rows()]
    assert relations == ids("F5a")
    assert flags.f5a.row(0, named=True) == {"hu": "c1", "event": "e7", "previous": "A2", "location": "B1"}
    assert flags.f5b.to_list() == ids("F5b")


def test_flags_use_the_selected_level(ocel):
    """The flags use the columns of the selected level; on the running example, Level 0 gives the same F5a
    and F5b, since e7 (c1, A2 -> B1) and e11 only use provided locations, and Level 1 the same F1."""
    level_0 = derive(ocel, example_config(level=0))
    assert (level_0.loc, level_0.ploc) == ("loc^0", "ploc^0")
    assert level_0.flags.f5a.select("hu", "event").rows() == [("c1", "e7")]
    assert level_0.flags.f5b.to_list() == ["e11"]
    level_1 = derive(ocel, example_config(level=1))
    assert (level_1.loc, level_1.ploc) == ("loc^1", "ploc^1")
    assert level_1.flags.f1.to_list() == ["e11", "e12"]


def test_location_change_without_movement_per_relation():
    """F5a counts relations, at any non-movement event (with or without a provided location), and leaves
    out ⊥ on either side."""
    from ocelescope_module_location_based_ocpm.derivation.flags import f5a_location_change_without_movement

    relations = pl.DataFrame(
        {
            "hu": ["h1", "h2", "h3", "h4"],
            "event": ["e1", "e1", "e2", "e3"],
            "is_movement": [False, False, False, True],
            "loc^1": ["B", "A", "B", "B"],
            "ploc^1": ["A", "A", None, "A"],
        }
    )
    flagged = f5a_location_change_without_movement(relations, 1)
    assert flagged.rows() == [("h1", "e1", "A", "B")]


def test_relation_locatedness_level_3(derivation):
    from ocelescope_module_location_based_ocpm.derivation.locatedness import relation_locatedness

    located = relation_locatedness(derivation.relations, "loc^3")
    assert located["located"].sum() == 26
    assert located.filter(~pl.col("located"))["hu"].unique().to_list() == ["c5"]


def test_event_agreement_level_1(derivation):
    from ocelescope_module_location_based_ocpm.derivation.agreement import event_agreement

    agreement = event_agreement(derivation.relations, derivation.events, "loc^1")
    e14 = agreement.filter(pl.col("event") == "e14").row(0, named=True)
    assert e14 == {"event": "e14", "n_locations": 2, "agreeing": False, "eloc": None}
