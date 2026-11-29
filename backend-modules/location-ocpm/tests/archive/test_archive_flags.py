"""The archived former F5 (`archive/flags.py`) on the running example, as before it was replaced by F5a and F5b."""

from ocelescope_module_location_based_ocpm.archive.flags import f5_movement_disagreement


def test_movement_disagreement_level_3(derivation):
    """Old F5 at Level 3: (a) e7 (c1 changes location at a quality check), (b) e11 (nobody moves)."""
    assert dict(f5_movement_disagreement(derivation.relations, 3).iter_rows()) == {"e7": "a", "e11": "b"}
