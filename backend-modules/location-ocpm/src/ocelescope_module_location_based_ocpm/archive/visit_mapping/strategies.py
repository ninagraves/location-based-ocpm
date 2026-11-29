"""ARCHIVED (2026-11-29): strategy S6, integrating domain knowledge (working note 6.2, there called S7).

Archived because Nina is redoing S6; the strategies in use are S1 to S5 (`visit_mapping.strategies`).
`domain_knowledge()` returns a `GlobalStrategy`, which every function of `visit_mapping` accepts as
`strategy`, e.g. `derive_mapping_set(relations, ..., strategy=domain_knowledge(), storage_units=W)` (the
storage units are only needed for its storage tie-break).
"""

from ...visit_mapping.optimal import GlobalStrategy, lexicographic

#: The criteria of S6 in order (working note 6.2, there called S7), with the hard rule R1. The storage
#: tie-break (Nina, 2026-11-02) comes before the durations and can be switched off (`domain_knowledge`).
S6_CRITERIA = (
    "n_conforming_processing",
    "n_stays",
    "n_nonconforming",
    "n_vehicle_visits",
    "n_storage_stay_relations",
    "duration_sq",
)


def domain_knowledge(storage_tie_break: bool = True) -> GlobalStrategy:
    """S6 integrating domain knowledge: hard rule R1, then lexicographically max conforming processing,
    min stays, min non-conforming relations, min vehicle visits, (storage tie-break) max relations in stays
    at high-level locations with a storage unit, max Σ d².

    Args:
        storage_tie_break: Use the storage tie-break (Nina, 2026-11-02; default True). It decides ties such
            as b7 (then (A e26) (B e31–e34)) and x2 (then A B B B B B) in favour of the stay at the high-level
            location with storage units; without it, the longer visit wins.

    Returns:
        GlobalStrategy: The lexicographic strategy.
    """
    criteria = (
        S6_CRITERIA
        if storage_tie_break
        else tuple(k for k in S6_CRITERIA if k != "n_storage_stay_relations")
    )
    name = (
        "S6 domain knowledge"
        if storage_tie_break
        else "S6 domain knowledge (no storage tie-break)"
    )
    return lexicographic(criteria, no_sacrifice_to_vehicles=True, name=name)

